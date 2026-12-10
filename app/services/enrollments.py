from __future__ import annotations

from ..api.schemas import Enrollment, Page
from ..core.db import get_database
from ..core.errors import AppError
from ..core.security import Actor
from ..repositories import courses as course_repo
from ..repositories import enrollments as enrollment_repo
from .mappers import enrollment_from_row, page
from .types import PageQuery


def _require_student(actor: Actor) -> None:
    if actor.role != "student":
        raise AppError(403, "FORBIDDEN", "需要学生权限。")


def list_enrollments(actor: Actor, page_query: PageQuery) -> Page[Enrollment]:
    _require_student(actor)
    with get_database().transaction(consistent_read=True) as connection:
        total = enrollment_repo.count_enrollments(connection, actor.user_id)
        rows = enrollment_repo.list_enrollments(
            connection,
            student_id=actor.user_id,
            limit=page_query.limit,
            offset=page_query.offset,
        )
    return page(
        [enrollment_from_row(row) for row in rows],
        page_query.page,
        page_query.page_size,
        total,
    )


def get_enrollment(actor: Actor, course_id: int) -> Enrollment:
    _require_student(actor)
    with get_database().transaction(consistent_read=True) as connection:
        course = course_repo.get_course(connection, course_id, actor.user_id)
        if course is None:
            raise AppError(404, "COURSE_NOT_FOUND", "课程不存在。")
        row = enrollment_repo.find_enrollment_detail(
            connection, course_id, actor.user_id
        )
    if row is None:
        raise AppError(404, "ENROLLMENT_NOT_FOUND", "尚未选择该课程。")
    return enrollment_from_row(row)


def enroll(actor: Actor, course_id: int) -> Enrollment:
    _require_student(actor)
    with get_database().transaction() as connection:
        course = course_repo.lock_course(connection, course_id)
        if enrollment_repo.find_enrollment_id(connection, course_id, actor.user_id) is not None:
            raise AppError(409, "ALREADY_ENROLLED", "已选该课程。")
        if int(course["enrolled_count"]) >= int(course["capacity"]):
            raise AppError(409, "COURSE_FULL", "该课程名额已满。")
        enrollment_repo.insert_enrollment(
            connection, course_id=course_id, student_id=actor.user_id
        )
        enrollment_repo.increment_enrolled_count(connection, course_id)
        row = enrollment_repo.find_enrollment_detail(
            connection, course_id, actor.user_id
        )
    if row is None:
        raise RuntimeError("created enrollment is missing")
    return enrollment_from_row(row)


def withdraw(actor: Actor, course_id: int) -> None:
    _require_student(actor)
    with get_database().transaction() as connection:
        course_repo.lock_course(connection, course_id)
        enrollment = enrollment_repo.find_enrollment(
            connection, course_id, actor.user_id
        )
        if enrollment is None:
            raise AppError(404, "ENROLLMENT_NOT_FOUND", "尚未选择该课程。")
        deleted = enrollment_repo.delete_enrollment(
            connection,
            enrollment_id=int(enrollment["id"]),
            course_id=course_id,
            student_id=actor.user_id,
        )
        if deleted != 1:
            raise AppError(404, "ENROLLMENT_NOT_FOUND", "尚未选择该课程。")
        enrollment_repo.decrement_enrolled_count(connection, course_id)
