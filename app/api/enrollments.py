from __future__ import annotations

from fastapi import APIRouter, Response

from ..core.security import StudentActor
from ..services import enrollments as enrollment_service
from .deps import IDPath, PageQueryDep
from .schemas import Enrollment, Page

router = APIRouter(tags=["enrollments"])


@router.get("/users/me/enrollments", response_model=Page[Enrollment])
def list_my_enrollments(
    actor: StudentActor,
    page: PageQueryDep,
) -> Page[Enrollment]:
    return enrollment_service.list_enrollments(actor, page)


@router.get("/courses/{course_id}/enrollment", response_model=Enrollment)
def get_enrollment(actor: StudentActor, course_id: IDPath) -> Enrollment:
    return enrollment_service.get_enrollment(actor, course_id)


@router.post("/courses/{course_id}/enrollment", response_model=Enrollment, status_code=201)
def enroll(
    actor: StudentActor,
    course_id: IDPath,
    response: Response,
) -> Enrollment:
    enrollment = enrollment_service.enroll(actor, course_id)
    response.headers["Location"] = f"/api/v1/courses/{course_id}/enrollment"
    return enrollment


@router.delete("/courses/{course_id}/enrollment", status_code=204)
def withdraw(actor: StudentActor, course_id: IDPath) -> Response:
    enrollment_service.withdraw(actor, course_id)
    return Response(status_code=204)
