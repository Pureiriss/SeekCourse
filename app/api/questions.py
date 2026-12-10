from __future__ import annotations

from fastapi import APIRouter, Response

from ..core.security import StudentActor
from ..services import questions as question_service
from .deps import IDPath, PageQueryDep
from .schemas import QA, AskIn, Page, QAListItem

router = APIRouter(prefix="/courses/{course_id}/questions", tags=["questions"])


@router.post("", response_model=QA, status_code=201)
def ask_question(
    actor: StudentActor,
    course_id: IDPath,
    data: AskIn,
    response: Response,
) -> QA:
    qa = question_service.ask(actor, course_id, data)
    response.headers["Location"] = (
        f"/api/v1/courses/{course_id}/questions/{qa.id}"
    )
    return qa


@router.get("", response_model=Page[QAListItem])
def list_questions(
    actor: StudentActor,
    course_id: IDPath,
    page: PageQueryDep,
) -> Page[QAListItem]:
    return question_service.list_questions(actor, course_id, page)


@router.get("/{qa_id}", response_model=QA)
def get_question(
    actor: StudentActor,
    course_id: IDPath,
    qa_id: IDPath,
) -> QA:
    return question_service.get_question(actor, course_id, qa_id)
