from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Any

from ..core.db import utcnow
from ..core.errors import AppError
from ..core.security import Actor
from ..services.types import EmbeddedChunk, MaterialFilters, PreparedFile

_MATERIAL_COLUMNS = """
m.id, m.course_id, m.owner_id, m.visibility, m.title, m.filename,
m.media_type, m.size_bytes, m.revision, m.created_at, m.updated_at
"""


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _visibility_clause(actor: Actor, visibility: str | None) -> tuple[str, list[Any]]:
    if actor.role == "teacher":
        if visibility == "private":
            return "1 = 0", []
        return "m.visibility = 'public'", []
    if visibility == "public":
        return "m.visibility = 'public'", []
    if visibility == "private":
        return "(m.visibility = 'private' AND m.owner_id = %s)", [actor.user_id]
    return "(m.visibility = 'public' OR (m.visibility = 'private' AND m.owner_id = %s))", [
        actor.user_id
    ]


def _list_filters(
    actor: Actor, course_id: int, filters: MaterialFilters
) -> tuple[str, list[Any]]:
    vis_sql, vis_params = _visibility_clause(actor, filters.visibility)
    clauses = ["m.course_id = %s", vis_sql]
    params: list[Any] = [course_id, *vis_params]
    if filters.q is not None:
        clauses.append("m.title LIKE %s ESCAPE %s")
        params.extend((f"%{_escape_like(filters.q)}%", "\\"))
    return " WHERE " + " AND ".join(clauses), params


def list_materials(
    conn: Any,
    *,
    actor: Actor,
    course_id: int,
    filters: MaterialFilters,
    limit: int,
    offset: int,
) -> list[dict[str, Any]]:
    where, params = _list_filters(actor, course_id, filters)
    with conn.cursor() as cursor:
        cursor.execute(
            f"SELECT {_MATERIAL_COLUMNS} FROM materials AS m"
            + where
            + " ORDER BY m.id DESC LIMIT %s OFFSET %s",
            [*params, limit, offset],
        )
        return list(cursor.fetchall())


def count_materials(
    conn: Any,
    *,
    actor: Actor,
    course_id: int,
    filters: MaterialFilters,
) -> int:
    where, params = _list_filters(actor, course_id, filters)
    with conn.cursor() as cursor:
        cursor.execute(
            "SELECT COUNT(*) AS total FROM materials AS m" + where,
            params,
        )
        row = cursor.fetchone()
    return int(row["total"]) if row else 0


def find_visible_material(
    conn: Any,
    *,
    actor: Actor,
    course_id: int,
    material_id: int,
) -> dict[str, Any] | None:
    vis_sql, vis_params = _visibility_clause(actor, None)
    with conn.cursor() as cursor:
        cursor.execute(
            f"""
            SELECT {_MATERIAL_COLUMNS}
            FROM materials AS m
            WHERE m.id = %s AND m.course_id = %s AND {vis_sql}
            """,
            [material_id, course_id, *vis_params],
        )
        return cursor.fetchone()


def find_visible_download(
    conn: Any,
    *,
    actor: Actor,
    course_id: int,
    material_id: int,
) -> dict[str, Any] | None:
    vis_sql, vis_params = _visibility_clause(actor, None)
    with conn.cursor() as cursor:
        cursor.execute(
            f"""
            SELECT m.filename, m.media_type, m.content
            FROM materials AS m
            WHERE m.id = %s AND m.course_id = %s AND {vis_sql}
            """,
            [material_id, course_id, *vis_params],
        )
        return cursor.fetchone()


def insert_material(
    conn: Any,
    *,
    course_id: int,
    owner_id: int,
    visibility: str,
    title: str,
    prepared: PreparedFile,
) -> int:
    now = utcnow()
    with conn.cursor() as cursor:
        cursor.execute(
            """
            INSERT INTO materials
                (course_id, owner_id, visibility, title, filename, media_type,
                 size_bytes, content, revision, created_at, updated_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 1, %s, %s)
            """,
            (
                course_id,
                owner_id,
                visibility,
                title,
                prepared.filename,
                prepared.media_type,
                len(prepared.content),
                prepared.content,
                now,
                now,
            ),
        )
        return int(cursor.lastrowid)


def insert_chunks(
    conn: Any,
    *,
    material_id: int,
    chunks: Sequence[EmbeddedChunk],
) -> None:
    if not chunks:
        return
    rows = [
        (
            material_id,
            chunk.ordinal,
            chunk.page_number,
            chunk.text,
            json.dumps(chunk.embedding),
        )
        for chunk in chunks
    ]
    with conn.cursor() as cursor:
        cursor.executemany(
            """
            INSERT INTO material_chunks
                (material_id, ordinal, page_number, text, embedding)
            VALUES (%s, %s, %s, %s, %s)
            """,
            rows,
        )


def delete_chunks(conn: Any, material_id: int) -> None:
    with conn.cursor() as cursor:
        cursor.execute(
            "DELETE FROM material_chunks WHERE material_id = %s",
            (material_id,),
        )


def update_material_title(
    conn: Any,
    *,
    material_id: int,
    course_id: int,
    title: str,
    expected_revision: int,
) -> None:
    with conn.cursor() as cursor:
        cursor.execute(
            """
            UPDATE materials
            SET title = %s, revision = revision + 1, updated_at = %s
            WHERE id = %s AND course_id = %s AND revision = %s
            """,
            (title, utcnow(), material_id, course_id, expected_revision),
        )
        if cursor.rowcount != 1:
            raise AppError(412, "STALE_REVISION", "资料版本已变化，请刷新后重试。")


def update_material_file(
    conn: Any,
    *,
    material_id: int,
    course_id: int,
    title: str | None,
    prepared: PreparedFile,
    expected_revision: int,
) -> None:
    assignments = [
        "filename = %s",
        "media_type = %s",
        "size_bytes = %s",
        "content = %s",
        "revision = revision + 1",
        "updated_at = %s",
    ]
    params: list[Any] = [
        prepared.filename,
        prepared.media_type,
        len(prepared.content),
        prepared.content,
        utcnow(),
    ]
    if title is not None:
        assignments.insert(0, "title = %s")
        params.insert(0, title)
    params.extend((material_id, course_id, expected_revision))
    with conn.cursor() as cursor:
        cursor.execute(
            f"UPDATE materials SET {', '.join(assignments)} "
            "WHERE id = %s AND course_id = %s AND revision = %s",
            params,
        )
        if cursor.rowcount != 1:
            raise AppError(412, "STALE_REVISION", "资料版本已变化，请刷新后重试。")


def delete_material(
    conn: Any,
    *,
    material_id: int,
    course_id: int,
    expected_revision: int,
) -> None:
    with conn.cursor() as cursor:
        cursor.execute(
            """
            DELETE FROM materials
            WHERE id = %s AND course_id = %s AND revision = %s
            """,
            (material_id, course_id, expected_revision),
        )
        if cursor.rowcount != 1:
            raise AppError(412, "STALE_REVISION", "资料版本已变化，请刷新后重试。")
