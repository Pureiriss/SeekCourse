from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Any

from ..core.db import utcnow
from ..core.errors import AppError
from ..core.security import Actor
from ..repositories.enrollments import find_enrollment_id
from ..services.types import RetrievedChunk, SourceRef


def search_chunks(
    conn: Any,
    *,
    enrollment_id: int,
    student_id: int,
    course_id: int,
    embedding: Sequence[float],
    top_k: int,
) -> list[RetrievedChunk]:
    vector_literal = json.dumps([float(value) for value in embedding])
    with conn.cursor() as cursor:
        cursor.execute(
            """
            SELECT mc.id AS chunk_id, mc.text, mc.page_number,
                   m.id AS material_id, m.revision AS material_revision,
                   m.title, m.visibility, L2_DISTANCE(mc.embedding, %s) AS distance
            FROM enrollments AS e
            JOIN materials AS m ON m.course_id = e.course_id
            JOIN material_chunks AS mc ON mc.material_id = m.id
            WHERE e.id = %s AND e.student_id = %s AND e.course_id = %s
              AND (m.visibility = 'public'
                   OR (m.visibility = 'private' AND m.owner_id = %s))
            ORDER BY distance ASC, mc.id ASC
            LIMIT %s
            """,
            (vector_literal, enrollment_id, student_id, course_id, student_id, top_k),
        )
        rows = cursor.fetchall()

    return [
        RetrievedChunk(
            chunk_id=int(row["chunk_id"]),
            material_id=int(row["material_id"]),
            material_revision=int(row["material_revision"]),
            title=row["title"],
            visibility=row["visibility"],
            page_number=int(row["page_number"])
            if row["page_number"] is not None
            else None,
            text=row["text"],
            distance=float(row["distance"]),
        )
        for row in rows
    ]


def validate_context(
    conn: Any,
    *,
    actor: Actor,
    course_id: int,
    enrollment_id: int,
    sources: Sequence[SourceRef],
) -> dict[int, dict[str, Any]]:
    current_enrollment_id = find_enrollment_id(conn, course_id, actor.user_id)
    if current_enrollment_id != enrollment_id:
        raise AppError(
            409,
            "QA_CONTEXT_CHANGED",
            "选课状态已变化，请刷新后重新提问。",
        )

    if not sources:
        return {}

    chunk_ids = list({source.chunk_id for source in sources})
    placeholders = ", ".join(["%s"] * len(chunk_ids))
    with conn.cursor() as cursor:
        cursor.execute(
            f"""
            SELECT mc.id AS chunk_id, mc.material_id, mc.page_number,
                   m.revision AS material_revision, m.title, m.visibility
            FROM material_chunks AS mc
            JOIN materials AS m ON m.id = mc.material_id
            WHERE mc.id IN ({placeholders})
              AND m.course_id = %s
              AND (m.visibility = 'public'
                   OR (m.visibility = 'private' AND m.owner_id = %s))
            """,
            [*chunk_ids, course_id, actor.user_id],
        )
        rows = cursor.fetchall()

    by_chunk_id = {int(row["chunk_id"]): row for row in rows}
    for source in sources:
        row = by_chunk_id.get(source.chunk_id)
        if row is None:
            raise AppError(
                409,
                "QA_CONTEXT_CHANGED",
                "参考资料已被删除或无权访问。",
            )
        if (
            int(row["material_id"]) != source.material_id
            or int(row["material_revision"]) != source.material_revision
        ):
            raise AppError(
                409,
                "QA_CONTEXT_CHANGED",
                "参考资料已更新，请刷新后重新提问。",
            )
    return by_chunk_id


def insert_qa_log(
    conn: Any,
    *,
    enrollment_id: int,
    question: str,
    status: str,
    answer: str,
    model: str | None,
    citations: list[dict[str, Any]],
    context_sources: list[dict[str, Any]],
) -> dict[str, Any]:
    now = utcnow()
    with conn.cursor() as cursor:
        cursor.execute(
            """
            INSERT INTO qa_logs
                (enrollment_id, question, status, answer, model,
                 citations, context_sources, created_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                enrollment_id,
                question,
                status,
                answer,
                model,
                json.dumps(citations, ensure_ascii=False),
                json.dumps(context_sources, ensure_ascii=False),
                now,
            ),
        )
        qa_id = int(cursor.lastrowid)
    return {
        "id": qa_id,
        "enrollment_id": enrollment_id,
        "question": question,
        "status": status,
        "answer": answer,
        "model": model,
        "citations": citations,
        "context_sources": context_sources,
        "created_at": now,
    }


def list_qa_logs(
    conn: Any,
    *,
    enrollment_id: int,
    limit: int,
    offset: int,
) -> list[dict[str, Any]]:
    with conn.cursor() as cursor:
        cursor.execute(
            """
            SELECT id, enrollment_id, question, status, created_at
            FROM qa_logs
            WHERE enrollment_id = %s
            ORDER BY id DESC
            LIMIT %s OFFSET %s
            """,
            (enrollment_id, limit, offset),
        )
        return list(cursor.fetchall())


def count_qa_logs(conn: Any, *, enrollment_id: int) -> int:
    with conn.cursor() as cursor:
        cursor.execute(
            "SELECT COUNT(*) AS total FROM qa_logs WHERE enrollment_id = %s",
            (enrollment_id,),
        )
        row = cursor.fetchone()
    return int(row["total"]) if row else 0


def find_qa_log(
    conn: Any, *, qa_id: int, enrollment_id: int
) -> dict[str, Any] | None:
    with conn.cursor() as cursor:
        cursor.execute(
            """
            SELECT id, enrollment_id, question, status, answer, model,
                   citations, context_sources, created_at
            FROM qa_logs
            WHERE id = %s AND enrollment_id = %s
            """,
            (qa_id, enrollment_id),
        )
        return cursor.fetchone()
