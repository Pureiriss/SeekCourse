from __future__ import annotations

from datetime import datetime
from typing import Any, TypedDict

import pymysql

from ..core.db import utcnow
from ..core.errors import AppError
from ..services.types import CourseFilters


class CourseRow(TypedDict):
    id: int
    teacher_id: int
    title: str
    description: str
    capacity: int
    enrolled_count: int
    revision: int
    created_at: datetime
    updated_at: datetime

_COURSE_SELECT = """
SELECT c.id, c.teacher_id, c.title, c.description, c.capacity, c.enrolled_count,
       c.revision, c.created_at, c.updated_at,
       u.display_name AS teacher_display_name,
       CASE WHEN e.id IS NULL THEN 0 ELSE 1 END AS is_enrolled
FROM courses AS c
JOIN users AS u ON u.id = c.teacher_id
LEFT JOIN enrollments AS e ON e.course_id = c.id AND e.student_id = %s
"""


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _filters(filters: CourseFilters) -> tuple[str, list[Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if filters.q is not None:
        clauses.append("c.title LIKE %s ESCAPE %s")
        params.extend((f"%{_escape_like(filters.q)}%", "\\"))
    if filters.teacher_id is not None:
        clauses.append("c.teacher_id = %s")
        params.append(filters.teacher_id)
    if not clauses:
        return "", params
    return " WHERE " + " AND ".join(clauses), params


def lock_course(conn: Any, course_id: int) -> CourseRow:
    with conn.cursor() as cursor:
        cursor.execute(
            """
            SELECT id, teacher_id, title, description, capacity, enrolled_count,
                   revision, created_at, updated_at
            FROM courses
            WHERE id = %s
            FOR UPDATE
            """,
            (course_id,),
        )
        row = cursor.fetchone()
    if row is None:
        raise AppError(404, "COURSE_NOT_FOUND", "课程不存在。")
    return row


def find_course_owner(conn: Any, course_id: int) -> dict[str, Any] | None:
    with conn.cursor() as cursor:
        cursor.execute(
            "SELECT id, teacher_id FROM courses WHERE id = %s",
            (course_id,),
        )
        return cursor.fetchone()


def find_by_teacher_title(
    conn: Any, teacher_id: int, title: str
) -> dict[str, Any] | None:
    with conn.cursor() as cursor:
        cursor.execute(
            """
            SELECT id, teacher_id, title, description, capacity, enrolled_count,
                   revision, created_at, updated_at
            FROM courses
            WHERE teacher_id = %s AND title = %s
            """,
            (teacher_id, title),
        )
        return cursor.fetchone()


def get_course(conn: Any, course_id: int, student_id: int) -> dict[str, Any] | None:
    with conn.cursor() as cursor:
        cursor.execute(
            _COURSE_SELECT + " WHERE c.id = %s",
            (student_id, course_id),
        )
        return cursor.fetchone()


def list_courses(
    conn: Any,
    *,
    filters: CourseFilters,
    student_id: int,
    limit: int,
    offset: int,
) -> list[dict[str, Any]]:
    where, params = _filters(filters)
    with conn.cursor() as cursor:
        cursor.execute(
            _COURSE_SELECT + where + " ORDER BY c.id DESC LIMIT %s OFFSET %s",
            [student_id, *params, limit, offset],
        )
        return list(cursor.fetchall())


def count_courses(conn: Any, filters: CourseFilters) -> int:
    where, params = _filters(filters)
    with conn.cursor() as cursor:
        cursor.execute(
            "SELECT COUNT(*) AS total FROM courses AS c" + where,
            params,
        )
        row = cursor.fetchone()
    return int(row["total"]) if row else 0


def insert_course(
    conn: Any,
    *,
    teacher_id: int,
    title: str,
    description: str,
    capacity: int,
) -> int:
    now = utcnow()
    with conn.cursor() as cursor:
        cursor.execute(
            """
            INSERT INTO courses
                (teacher_id, title, description, capacity, enrolled_count,
                 revision, created_at, updated_at)
            VALUES (%s, %s, %s, %s, 0, 1, %s, %s)
            """,
            (teacher_id, title, description, capacity, now, now),
        )
        return int(cursor.lastrowid)


def update_course(
    conn: Any,
    course_id: int,
    changes: dict[str, Any],
    expected_revision: int,
) -> None:
    assignments: list[str] = []
    params: list[Any] = []
    for field in ("title", "description", "capacity"):
        if field in changes:
            assignments.append(f"{field} = %s")
            params.append(changes[field])
    assignments.extend(("revision = revision + 1", "updated_at = %s"))
    params.append(utcnow())
    params.extend((course_id, expected_revision))
    with conn.cursor() as cursor:
        cursor.execute(
            f"UPDATE courses SET {', '.join(assignments)} WHERE id = %s AND revision = %s",
            params,
        )
        if cursor.rowcount != 1:
            raise AppError(412, "STALE_REVISION", "课程版本已变化，请刷新后重试。")


def delete_course(conn: Any, course_id: int) -> None:
    try:
        with conn.cursor() as cursor:
            cursor.execute("DELETE FROM courses WHERE id = %s", (course_id,))
    except pymysql.err.IntegrityError as exc:
        if exc.args and exc.args[0] == 1451:
            raise AppError(
                409, "COURSE_HAS_DEPENDENCIES", "课程仍有关联的选课记录或资料。"
            ) from exc
        raise


def count_enrollment_records(conn: Any, course_id: int) -> int:
    with conn.cursor() as cursor:
        cursor.execute(
            "SELECT COUNT(*) AS total FROM enrollments WHERE course_id = %s",
            (course_id,),
        )
        row = cursor.fetchone()
    return int(row["total"]) if row else 0


def materials_table_exists(conn: Any) -> bool:
    with conn.cursor() as cursor:
        cursor.execute(
            """
            SELECT COUNT(*) AS total
            FROM information_schema.tables
            WHERE table_schema = DATABASE() AND table_name = 'materials'
            """
        )
        row = cursor.fetchone()
    return bool(row and row["total"])


def count_public_materials(conn: Any, course_id: int) -> int:
    if not materials_table_exists(conn):
        return 0
    with conn.cursor() as cursor:
        cursor.execute(
            """
            SELECT COUNT(*) AS total
            FROM materials
            WHERE course_id = %s AND visibility = 'public'
            """,
            (course_id,),
        )
        row = cursor.fetchone()
    return int(row["total"]) if row else 0


def course_has_materials(conn: Any, course_id: int) -> bool:
    if not materials_table_exists(conn):
        return False
    with conn.cursor() as cursor:
        cursor.execute(
            "SELECT COUNT(*) AS total FROM materials WHERE course_id = %s",
            (course_id,),
        )
        row = cursor.fetchone()
    return bool(row and row["total"])
