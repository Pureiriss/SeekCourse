from __future__ import annotations

from ..api.schemas import Course, CourseCreate, CoursePatch, CourseStats, Page
from ..core.db import get_database
from ..core.errors import AppError
from ..core.security import Actor
from ..repositories import courses as course_repo
from ..repositories import enrollments as enrollment_repo
from .mappers import course_from_row, page
from .types import CourseFilters, PageQuery


def _require_teacher(actor: Actor) -> None:
    if actor.role != "teacher":
        raise AppError(403, "FORBIDDEN", "需要教师权限。")


def list_courses(
    actor: Actor, filters: CourseFilters, page_query: PageQuery
) -> Page[Course]:
    student_id = actor.user_id if actor.role == "student" else 0
    with get_database().transaction(consistent_read=True) as connection:
        total = course_repo.count_courses(connection, filters)
        rows = course_repo.list_courses(
            connection,
            filters=filters,
            student_id=student_id,
            limit=page_query.limit,
            offset=page_query.offset,
        )
    return page(
        [course_from_row(row) for row in rows],
        page_query.page,
        page_query.page_size,
        total,
    )


def get_course(actor: Actor, course_id: int) -> Course:
    student_id = actor.user_id if actor.role == "student" else 0
    with get_database().connection() as connection:
        row = course_repo.get_course(connection, course_id, student_id)
    if row is None:
        raise AppError(404, "COURSE_NOT_FOUND", "课程不存在。")
    return course_from_row(row)


def create_course(actor: Actor, data: CourseCreate) -> Course:
    _require_teacher(actor)
    with get_database().transaction() as connection:
        course_id = course_repo.insert_course(
            connection,
            teacher_id=actor.user_id,
            title=data.title,
            description=data.description,
            capacity=data.capacity,
        )
        row = course_repo.get_course(connection, course_id, 0)
    if row is None:
        raise RuntimeError("created course is missing")
    return course_from_row(row)


def update_course(
    actor: Actor,
    course_id: int,
    expected_revision: int,
    data: CoursePatch,
) -> Course:
    _require_teacher(actor)
    changes = data.model_dump(exclude_unset=True)
    with get_database().transaction() as connection:
        row = course_repo.lock_course(connection, course_id)
        if row["teacher_id"] != actor.user_id:
            raise AppError(404, "COURSE_NOT_FOUND", "课程不存在。")
        if int(row["revision"]) != expected_revision:
            raise AppError(412, "STALE_REVISION", "课程版本已变化，请刷新后重试。")
        if "capacity" in changes and int(changes["capacity"]) < int(row["enrolled_count"]):
            raise AppError(409, "CAPACITY_BELOW_ENROLLED", "容量不能低于当前选课人数。")
        course_repo.update_course(connection, course_id, changes, expected_revision)
        updated = course_repo.get_course(connection, course_id, 0)
    if updated is None:
        raise RuntimeError("updated course is missing")
    return course_from_row(updated)


def delete_course(actor: Actor, course_id: int, expected_revision: int) -> None:
    _require_teacher(actor)
    with get_database().transaction() as connection:
        row = course_repo.lock_course(connection, course_id)
        if row["teacher_id"] != actor.user_id:
            raise AppError(404, "COURSE_NOT_FOUND", "课程不存在。")
        if int(row["revision"]) != expected_revision:
            raise AppError(412, "STALE_REVISION", "课程版本已变化，请刷新后重试。")
        if (
            course_repo.count_enrollment_records(connection, course_id) > 0
            or course_repo.course_has_materials(connection, course_id)
        ):
            raise AppError(
                409, "COURSE_HAS_DEPENDENCIES", "课程仍有关联的选课记录或资料。"
            )
        course_repo.delete_course(connection, course_id)


def get_course_stats(actor: Actor, course_id: int) -> CourseStats:
    _require_teacher(actor)
    with get_database().transaction(consistent_read=True) as connection:
        row = course_repo.get_course(connection, course_id, 0)
        if row is None:
            raise AppError(404, "COURSE_NOT_FOUND", "课程不存在。")
        if row["teacher_id"] != actor.user_id:
            raise AppError(404, "COURSE_NOT_FOUND", "课程不存在。")
        enrollment_count = enrollment_repo.count_by_course(connection, course_id)
        public_material_count = course_repo.count_public_materials(connection, course_id)
    return CourseStats(
        course=course_from_row(row),
        enrollment_record_count=enrollment_count,
        public_material_count=public_material_count,
    )
