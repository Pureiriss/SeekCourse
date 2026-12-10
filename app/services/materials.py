from __future__ import annotations

from ..api.schemas import Material, Page
from ..core.db import connection, transaction
from ..core.errors import AppError
from ..core.security import Actor
from ..repositories import courses as course_repo
from ..repositories import materials as material_repo
from .access import require_course_access
from .files import prepare_file
from .mappers import material_from_row, page
from .types import Download, FileInput, MaterialFilters, PageQuery


def normalize_material_title(title: str, *, field: str = "body.title") -> str:
    cleaned = title.strip()
    if not 1 <= len(cleaned) <= 120:
        raise AppError(
            422,
            "VALIDATION_ERROR",
            "请求参数无效。",
            details=[{"field": field, "message": "标题长度须为 1-120 个字符。"}],
        )
    return cleaned


def _require_editable_material(
    conn, actor: Actor, course_id: int, material_id: int
) -> dict:
    row = material_repo.find_visible_material(
        conn, actor=actor, course_id=course_id, material_id=material_id
    )
    if row is None:
        raise AppError(404, "MATERIAL_NOT_FOUND", "资料不存在。")
    if int(row["owner_id"]) != actor.user_id:
        raise AppError(403, "FORBIDDEN", "无权修改该资料。")
    return row


def precheck_material_create(actor: Actor, course_id: int) -> int | None:
    with connection() as conn:
        return require_course_access(conn, actor, course_id)


def precheck_material_edit(
    actor: Actor, course_id: int, material_id: int
) -> int | None:
    with connection() as conn:
        enrollment_id = require_course_access(conn, actor, course_id)
        _require_editable_material(conn, actor, course_id, material_id)
        return enrollment_id


def list_materials(
    actor: Actor,
    course_id: int,
    filters: MaterialFilters,
    page_query: PageQuery,
) -> Page[Material]:
    with transaction(consistent_read=True) as conn:
        require_course_access(conn, actor, course_id)
        if actor.role == "teacher" and filters.visibility == "private":
            return page([], page_query.page, page_query.page_size, 0)
        total = material_repo.count_materials(
            conn, actor=actor, course_id=course_id, filters=filters
        )
        rows = material_repo.list_materials(
            conn,
            actor=actor,
            course_id=course_id,
            filters=filters,
            limit=page_query.limit,
            offset=page_query.offset,
        )
    return page(
        [material_from_row(row) for row in rows],
        page_query.page,
        page_query.page_size,
        total,
    )


def get_material(actor: Actor, course_id: int, material_id: int) -> Material:
    with transaction(consistent_read=True) as conn:
        require_course_access(conn, actor, course_id)
        row = material_repo.find_visible_material(
            conn, actor=actor, course_id=course_id, material_id=material_id
        )
    if row is None:
        raise AppError(404, "MATERIAL_NOT_FOUND", "资料不存在。")
    return material_from_row(row)


def download_material(actor: Actor, course_id: int, material_id: int) -> Download:
    with transaction(consistent_read=True) as conn:
        require_course_access(conn, actor, course_id)
        row = material_repo.find_visible_download(
            conn, actor=actor, course_id=course_id, material_id=material_id
        )
    if row is None:
        raise AppError(404, "MATERIAL_NOT_FOUND", "资料不存在。")
    raw_content = row["content"]
    content = bytes(raw_content) if isinstance(raw_content, bytearray) else raw_content
    return Download(
        filename=row["filename"],
        media_type=row["media_type"],
        content=content,
    )


def create_material(
    actor: Actor,
    course_id: int,
    title: str,
    file: FileInput,
    *,
    expected_enrollment_id: int | None = None,
) -> Material:
    cleaned_title = normalize_material_title(title)
    pre_enrollment_id = (
        expected_enrollment_id
        if expected_enrollment_id is not None
        else precheck_material_create(actor, course_id)
    )
    prepared = prepare_file(file)
    visibility = "public" if actor.role == "teacher" else "private"

    with transaction() as conn:
        course_repo.lock_course(conn, course_id)
        current_enrollment_id = require_course_access(conn, actor, course_id)
        if actor.role == "student" and current_enrollment_id != pre_enrollment_id:
            raise AppError(409, "ENROLLMENT_CHANGED", "选课状态已变更，请重新上传。")
        material_id = material_repo.insert_material(
            conn,
            course_id=course_id,
            owner_id=actor.user_id,
            visibility=visibility,
            title=cleaned_title,
            prepared=prepared,
        )
        material_repo.insert_chunks(
            conn, material_id=material_id, chunks=prepared.chunks
        )
        row = material_repo.find_visible_material(
            conn, actor=actor, course_id=course_id, material_id=material_id
        )
    if row is None:
        raise RuntimeError("created material is missing")
    return material_from_row(row)


def update_material(
    actor: Actor,
    course_id: int,
    material_id: int,
    expected_revision: int,
    *,
    title: str | None,
    file: FileInput | None,
    expected_enrollment_id: int | None = None,
) -> Material:
    if title is None and file is None:
        raise AppError(
            422,
            "VALIDATION_ERROR",
            "请求参数无效。",
            details=[{"field": "body", "message": "至少提供一个可变字段。"}],
        )
    cleaned_title = (
        normalize_material_title(title) if title is not None else None
    )

    if file is not None:
        pre_enrollment_id = (
            expected_enrollment_id
            if expected_enrollment_id is not None
            else precheck_material_edit(actor, course_id, material_id)
        )
        prepared = prepare_file(file)
        with transaction() as conn:
            course_repo.lock_course(conn, course_id)
            current_enrollment_id = require_course_access(conn, actor, course_id)
            if actor.role == "student" and current_enrollment_id != pre_enrollment_id:
                raise AppError(
                    409, "ENROLLMENT_CHANGED", "选课状态已变更，请刷新后重试。"
                )
            existing = _require_editable_material(conn, actor, course_id, material_id)
            if int(existing["revision"]) != expected_revision:
                raise AppError(412, "STALE_REVISION", "资料版本已变化，请刷新后重试。")
            material_repo.update_material_file(
                conn,
                material_id=material_id,
                course_id=course_id,
                title=cleaned_title,
                prepared=prepared,
                expected_revision=expected_revision,
            )
            material_repo.delete_chunks(conn, material_id)
            material_repo.insert_chunks(
                conn, material_id=material_id, chunks=prepared.chunks
            )
            row = material_repo.find_visible_material(
                conn, actor=actor, course_id=course_id, material_id=material_id
            )
    else:
        with transaction() as conn:
            course_repo.lock_course(conn, course_id)
            require_course_access(conn, actor, course_id)
            existing = _require_editable_material(conn, actor, course_id, material_id)
            if int(existing["revision"]) != expected_revision:
                raise AppError(412, "STALE_REVISION", "资料版本已变化，请刷新后重试。")
            assert cleaned_title is not None
            material_repo.update_material_title(
                conn,
                material_id=material_id,
                course_id=course_id,
                title=cleaned_title,
                expected_revision=expected_revision,
            )
            row = material_repo.find_visible_material(
                conn, actor=actor, course_id=course_id, material_id=material_id
            )

    if row is None:
        raise RuntimeError("updated material is missing")
    return material_from_row(row)


def delete_material(
    actor: Actor,
    course_id: int,
    material_id: int,
    expected_revision: int,
) -> None:
    with transaction() as conn:
        course_repo.lock_course(conn, course_id)
        require_course_access(conn, actor, course_id)
        existing = _require_editable_material(conn, actor, course_id, material_id)
        if int(existing["revision"]) != expected_revision:
            raise AppError(412, "STALE_REVISION", "资料版本已变化，请刷新后重试。")
        material_repo.delete_material(
            conn,
            material_id=material_id,
            course_id=course_id,
            expected_revision=expected_revision,
        )
