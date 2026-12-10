from __future__ import annotations

from typing import Any

from app.core.config import get_settings
from app.core.db import Database
from app.core.security import hash_password
from app.repositories import courses, enrollments, users

DEMO_PASSWORD = "demo-password"
DEMO_USERS = (
    ("demo_teacher", "演示教师", "teacher"),
    ("demo_student", "演示学生", "student"),
)
DEMO_COURSES = (
    ("数据库系统", "关系模型、SQL、事务与索引。", 30),
    ("操作系统", "进程、内存、文件系统与并发。", 30),
    ("数据结构", "线性表、树、图与排序。", 40),
)


def seed(connection: Any) -> None:
    accounts: dict[str, dict[str, Any]] = {}
    for username, display_name, role in DEMO_USERS:
        row = users.find_by_username(connection, username)
        if row is None:
            row = users.insert_user(
                connection,
                username=username,
                display_name=display_name,
                password_hash=hash_password(DEMO_PASSWORD),
                role=role,
            )
        accounts[username] = row

    teacher = accounts["demo_teacher"]
    student = accounts["demo_student"]
    course_ids: list[int] = []
    for title, description, capacity in DEMO_COURSES:
        row = courses.find_by_teacher_title(connection, int(teacher["id"]), title)
        if row is None:
            course_id = courses.insert_course(
                connection,
                teacher_id=int(teacher["id"]),
                title=title,
                description=description,
                capacity=capacity,
            )
        else:
            course_id = int(row["id"])
        course_ids.append(course_id)

    first_course_id = course_ids[0]
    student_id = int(student["id"])
    if enrollments.find_enrollment_id(connection, first_course_id, student_id) is None:
        enrollments.insert_enrollment(
            connection,
            course_id=first_course_id,
            student_id=student_id,
        )
        enrollments.increment_enrolled_count(connection, first_course_id)


def main() -> None:
    settings = get_settings()
    database = Database(settings.seekdb_path, settings.seekdb_database)
    database.open()
    try:
        with database.transaction() as connection:
            seed(connection)
        print("SeekCourse demo data is ready.")
    finally:
        database.close()


if __name__ == "__main__":
    main()
