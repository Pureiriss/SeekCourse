from __future__ import annotations

import json
from typing import Any

from ..api.schemas import QA, AskIn, Citation, Page, QAListItem
from ..core.db import connection, transaction
from ..core.errors import AppError
from ..core.ratelimit import qa_concurrency_limiter
from ..core.security import Actor
from ..repositories import courses as course_repo
from ..repositories import knowledge as knowledge_repo
from .access import require_course_access
from .embeddings import embed_texts
from .generation import generate_answer
from .mappers import page, qa_from_row, qa_list_item_from_row
from .types import PageQuery, SourceRef

NO_CONTEXT_ANSWER = "当前课程暂无可用的学习资料。"
TOP_K = 8


def _require_student(actor: Actor) -> None:
    if actor.role != "student":
        raise AppError(403, "FORBIDDEN", "需要学生权限。")


def _decode_json_list(raw: Any) -> list[dict[str, Any]]:
    if isinstance(raw, list):
        return raw
    if isinstance(raw, (str, bytes)):
        parsed = json.loads(raw)
        if isinstance(parsed, list):
            return parsed
    return []


def _build_citations(
    course_id: int,
    citation_records: list[dict[str, Any]],
    chunk_meta: dict[int, dict[str, Any]],
) -> list[Citation]:
    items: list[Citation] = []
    for entry in sorted(citation_records, key=lambda item: int(item["n"])):
        chunk_id = int(entry["chunk_id"])
        meta = chunk_meta[chunk_id]
        items.append(
            Citation(
                n=int(entry["n"]),
                course_id=course_id,
                material_id=int(meta["material_id"]),
                chunk_id=chunk_id,
                title=meta["title"],
                visibility=meta["visibility"],
                page_number=int(meta["page_number"])
                if meta["page_number"] is not None
                else None,
            )
        )
    return items


def ask(actor: Actor, course_id: int, data: AskIn) -> QA:
    _require_student(actor)
    with connection() as conn:
        enrollment_id = require_course_access(conn, actor, course_id)
        assert enrollment_id is not None

    with qa_concurrency_limiter.acquire(actor.user_id):
        query_vector = embed_texts([data.question])[0]
        with transaction(consistent_read=True) as conn:
            current_enrollment_id = require_course_access(conn, actor, course_id)
            if current_enrollment_id != enrollment_id:
                raise AppError(
                    409, "QA_CONTEXT_CHANGED", "选课状态已变化，请重新提问。"
                )
            chunks = knowledge_repo.search_chunks(
                conn,
                enrollment_id=enrollment_id,
                student_id=actor.user_id,
                course_id=course_id,
                embedding=query_vector,
                top_k=TOP_K,
            )

        if not chunks:
            with transaction() as conn:
                course_repo.lock_course(conn, course_id)
                knowledge_repo.validate_context(
                    conn,
                    actor=actor,
                    course_id=course_id,
                    enrollment_id=enrollment_id,
                    sources=(),
                )
                row = knowledge_repo.insert_qa_log(
                    conn,
                    enrollment_id=enrollment_id,
                    question=data.question,
                    status="no_context",
                    answer=NO_CONTEXT_ANSWER,
                    model=None,
                    citations=[],
                    context_sources=[],
                )
            return qa_from_row(row, course_id, [])

        source_refs = [
            SourceRef(
                material_id=chunk.material_id,
                chunk_id=chunk.chunk_id,
                material_revision=chunk.material_revision,
            )
            for chunk in chunks
        ]
        # Verify enrollment & every candidate chunk before calling external LLM
        with transaction() as conn:
            course_repo.lock_course(conn, course_id)
            knowledge_repo.validate_context(
                conn,
                actor=actor,
                course_id=course_id,
                enrollment_id=enrollment_id,
                sources=source_refs,
            )

        generated = generate_answer(data.question, chunks)

        citation_records = [
            {
                "n": num,
                "material_id": chunks[num - 1].material_id,
                "chunk_id": chunks[num - 1].chunk_id,
                "material_revision": chunks[num - 1].material_revision,
            }
            for num in generated.cited_numbers
        ]
        context_source_records = [
            {
                "material_id": chunk.material_id,
                "chunk_id": chunk.chunk_id,
                "material_revision": chunk.material_revision,
            }
            for chunk in chunks
        ]

        with transaction() as conn:
            course_repo.lock_course(conn, course_id)
            chunk_meta = knowledge_repo.validate_context(
                conn,
                actor=actor,
                course_id=course_id,
                enrollment_id=enrollment_id,
                sources=source_refs,
            )
            row = knowledge_repo.insert_qa_log(
                conn,
                enrollment_id=enrollment_id,
                question=data.question,
                status="answered",
                answer=generated.answer,
                model=generated.model,
                citations=citation_records,
                context_sources=context_source_records,
            )

        citations = _build_citations(course_id, citation_records, chunk_meta)
        return qa_from_row(row, course_id, citations)


def list_questions(
    actor: Actor, course_id: int, page_query: PageQuery
) -> Page[QAListItem]:
    _require_student(actor)
    with transaction(consistent_read=True) as conn:
        enrollment_id = require_course_access(conn, actor, course_id)
        assert enrollment_id is not None
        total = knowledge_repo.count_qa_logs(conn, enrollment_id=enrollment_id)
        rows = knowledge_repo.list_qa_logs(
            conn,
            enrollment_id=enrollment_id,
            limit=page_query.limit,
            offset=page_query.offset,
        )
    return page(
        [qa_list_item_from_row(row, course_id) for row in rows],
        page_query.page,
        page_query.page_size,
        total,
    )


def get_question(actor: Actor, course_id: int, qa_id: int) -> QA:
    _require_student(actor)
    with transaction(consistent_read=True) as conn:
        enrollment_id = require_course_access(conn, actor, course_id)
        assert enrollment_id is not None
        row = knowledge_repo.find_qa_log(
            conn, qa_id=qa_id, enrollment_id=enrollment_id
        )
        if row is None:
            raise AppError(404, "QA_NOT_FOUND", "问答记录不存在。")

        if row["status"] == "no_context":
            return qa_from_row(row, course_id, [])

        raw_citations = _decode_json_list(row["citations"])
        raw_context_sources = _decode_json_list(row["context_sources"])
        source_refs = [
            SourceRef(
                material_id=int(item["material_id"]),
                chunk_id=int(item["chunk_id"]),
                material_revision=int(item["material_revision"]),
            )
            for item in raw_context_sources
        ]
        chunk_meta = knowledge_repo.validate_context(
            conn,
            actor=actor,
            course_id=course_id,
            enrollment_id=enrollment_id,
            sources=source_refs,
        )
        citations = _build_citations(course_id, raw_citations, chunk_meta)
        return qa_from_row(row, course_id, citations)
