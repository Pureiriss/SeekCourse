from __future__ import annotations

from typing import Any

import pymysql

from ..core.db import utcnow
from ..core.errors import AppError

_ENROLLMENT_SELECT = """
SELECT e.id AS enrollment_id, e.created_at AS enrollment_created_at,
       c.id, c.teacher_id, c.title, c.description, c.capacity, c.enrolled_count,
       c.revision, c.created_at, c.updated_at,
       u.display_name AS teacher_display_name,
       1 AS is_enrolled
FROM enrollments AS e
JOIN courses AS c ON c.id = e.course_id
JOIN users AS u ON u.id = c.teacher_id
WHERE e.student_id = %s
"""


def find_enrollment_id(conn: Any, course_id: int, student_id: int) -> int | None:
    with conn.cursor() as cursor:
        cursor.execute(
            """
            SELECT id FROM enrollments
            WHERE course_id = %s AND student_id = %s
            """,
            (course_id, student_id),
        )
        row = cursor.fetchone()
    return int(row["id"]) if row else None


def find_enrollment(conn: Any, course_id: int, student_id: int) -> dict[str, Any] | None:
    with conn.cursor() as cursor:
        cursor.execute(
            """
            SELECT id, course_id, student_id, created_at
            FROM enrollments
            WHERE course_id = %s AND student_id = %s
            """,
            (course_id, student_id),
        )
        return cursor.fetchone()


def find_enrollment_detail(
    conn: Any, course_id: int, student_id: int
) -> dict[str, Any] | None:
    with conn.cursor() as cursor:
        cursor.execute(
            _ENROLLMENT_SELECT + " AND e.course_id = %s",
            (student_id, course_id),
        )
        return cursor.fetchone()


def list_enrollments(
    conn: Any, *, student_id: int, limit: int, offset: int
) -> list[dict[str, Any]]:
    with conn.cursor() as cursor:
        cursor.execute(
            _ENROLLMENT_SELECT + " ORDER BY e.id DESC LIMIT %s OFFSET %s",
            (student_id, limit, offset),
        )
        return list(cursor.fetchall())


def count_enrollments(conn: Any, student_id: int) -> int:
    with conn.cursor() as cursor:
        cursor.execute(
            "SELECT COUNT(*) AS total FROM enrollments WHERE student_id = %s",
            (student_id,),
        )
        row = cursor.fetchone()
    return int(row["total"]) if row else 0


def insert_enrollment(conn: Any, *, course_id: int, student_id: int) -> int:
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO enrollments (student_id, course_id, created_at)
                VALUES (%s, %s, %s)
                """,
                (student_id, course_id, utcnow()),
            )
            return int(cursor.lastrowid)
    except pymysql.err.IntegrityError as exc:
        if exc.args and exc.args[0] == 1062:
            raise AppError(409, "ALREADY_ENROLLED", "已选该课程。") from exc
        raise


def delete_enrollment(
    conn: Any, *, enrollment_id: int, course_id: int, student_id: int
) -> int:
    with conn.cursor() as cursor:
        cursor.execute(
            """
            DELETE FROM enrollments
            WHERE id = %s AND course_id = %s AND student_id = %s
            """,
            (enrollment_id, course_id, student_id),
        )
        return cursor.rowcount


def increment_enrolled_count(conn: Any, course_id: int) -> None:
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                "UPDATE courses SET enrolled_count = enrolled_count + 1 WHERE id = %s",
                (course_id,),
            )
            if cursor.rowcount != 1:
                raise AppError(404, "COURSE_NOT_FOUND", "课程不存在。")
    except pymysql.err.IntegrityError as exc:
        raise AppError(409, "COURSE_FULL", "该课程名额已满。") from exc


def decrement_enrolled_count(conn: Any, course_id: int) -> None:
    with conn.cursor() as cursor:
        cursor.execute(
            """
            UPDATE courses
            SET enrolled_count = enrolled_count - 1
            WHERE id = %s AND enrolled_count > 0
            """,
            (course_id,),
        )
        if cursor.rowcount != 1:
            raise RuntimeError("enrollment counter is inconsistent")


def count_by_course(conn: Any, course_id: int) -> int:
    with conn.cursor() as cursor:
        cursor.execute(
            "SELECT COUNT(*) AS total FROM enrollments WHERE course_id = %s",
            (course_id,),
        )
        row = cursor.fetchone()
    return int(row["total"]) if row else 0
