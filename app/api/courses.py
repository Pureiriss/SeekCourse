from __future__ import annotations

from fastapi import APIRouter, Response

from ..core.security import CurrentActor, TeacherActor
from ..services import courses as course_service
from .deps import (
    CourseFiltersDep,
    ExpectedRevision,
    IDPath,
    PageQueryDep,
)
from .schemas import Course, CourseCreate, CoursePatch, CourseStats, Page

router = APIRouter(prefix="/courses", tags=["courses"])


@router.get("", response_model=Page[Course])
def list_courses(
    actor: CurrentActor,
    filters: CourseFiltersDep,
    page: PageQueryDep,
) -> Page[Course]:
    return course_service.list_courses(actor, filters, page)


@router.post("", response_model=Course, status_code=201)
def create_course(
    actor: TeacherActor,
    data: CourseCreate,
    response: Response,
) -> Course:
    course = course_service.create_course(actor, data)
    response.headers["Location"] = f"/api/v1/courses/{course.id}"
    return course


@router.get("/{course_id}", response_model=Course)
def get_course(actor: CurrentActor, course_id: IDPath) -> Course:
    return course_service.get_course(actor, course_id)


@router.patch("/{course_id}", response_model=Course)
def update_course(
    actor: TeacherActor,
    course_id: IDPath,
    expected_revision: ExpectedRevision,
    data: CoursePatch,
) -> Course:
    return course_service.update_course(actor, course_id, expected_revision, data)


@router.delete("/{course_id}", status_code=204)
def delete_course(
    actor: TeacherActor,
    course_id: IDPath,
    expected_revision: ExpectedRevision,
) -> Response:
    course_service.delete_course(actor, course_id, expected_revision)
    return Response(status_code=204)


@router.get("/{course_id}/stats", response_model=CourseStats)
def get_course_stats(actor: TeacherActor, course_id: IDPath) -> CourseStats:
    return course_service.get_course_stats(actor, course_id)
