from __future__ import annotations

from typing import Any

from ..core.errors import AppError
from ..core.security import Actor
from ..repositories import courses, enrollments


def require_course_access(conn: Any, actor: Actor, course_id: int) -> int | None:
    student_id = actor.user_id if actor.role == "student" else 0
    row = courses.get_course(conn, course_id, student_id)
    if row is None:
        raise AppError(404, "COURSE_NOT_FOUND", "课程不存在。")
    if actor.role == "teacher":
        if row["teacher_id"] != actor.user_id:
            raise AppError(403, "FORBIDDEN", "无权访问该课程。")
        return None
    enrollment_id = enrollments.find_enrollment_id(conn, course_id, actor.user_id)
    if enrollment_id is None:
        raise AppError(403, "NOT_ENROLLED", "尚未选择该课程。")
    return enrollment_id
