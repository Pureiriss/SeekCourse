from __future__ import annotations

from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Header, Request, Response
from fastapi.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile

from ..core.errors import AppError
from ..core.ratelimit import upload_concurrency_limiter
from ..core.security import CurrentActor
from ..services import materials as material_service
from ..services.files import MAX_MULTIPART_BYTES
from ..services.types import FileInput
from .deps import (
    IDPath,
    MaterialFiltersDep,
    PageQueryDep,
    parse_expected_revision,
)
from .schemas import Material, Page

router = APIRouter(prefix="/courses/{course_id}/materials", tags=["materials"])


def _require_multipart_header(request: Request) -> None:
    media_type = (
        request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    )
    if media_type != "multipart/form-data":
        raise AppError(
            415,
            "UNSUPPORTED_MEDIA_TYPE",
            "不支持的 Content-Type，请使用 multipart/form-data。",
        )
    content_length = request.headers.get("content-length")
    if content_length is not None:
        try:
            if int(content_length) > MAX_MULTIPART_BYTES:
                raise AppError(413, "UPLOAD_TOO_LARGE", "上传请求大小超过 6 MiB 上限。")
        except ValueError:
            pass


async def _read_capped_multipart(
    request: Request,
    *,
    allowed_fields: set[str],
) -> tuple[dict[str, str], dict[str, FileInput]]:
    _require_multipart_header(request)
    chunks: list[bytes] = []
    total = 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > MAX_MULTIPART_BYTES:
            raise AppError(413, "UPLOAD_TOO_LARGE", "上传请求大小超过 6 MiB 上限。")
        chunks.append(chunk)
    request._body = b"".join(chunks)

    try:
        form = await request.form()
    except Exception as exc:
        raise AppError(422, "VALIDATION_ERROR", "multipart 表单格式无效。") from exc

    texts: dict[str, str] = {}
    files: dict[str, FileInput] = {}
    try:
        for key, value in form.multi_items():
            if key not in allowed_fields:
                raise AppError(
                    422,
                    "VALIDATION_ERROR",
                    "请求参数无效。",
                    details=[{"field": f"body.{key}", "message": "存在未知表单字段。"}],
                )
            if key in texts or key in files:
                raise AppError(
                    422,
                    "VALIDATION_ERROR",
                    "请求参数无效。",
                    details=[{"field": f"body.{key}", "message": "字段不能重复提交。"}],
                )
            if key == "file":
                if not isinstance(value, UploadFile):
                    raise AppError(
                        422,
                        "VALIDATION_ERROR",
                        "请求参数无效。",
                        details=[{"field": "body.file", "message": "必须上传文件。"}],
                    )
                content = await value.read()
                files[key] = FileInput(
                    filename=value.filename or "",
                    content=content,
                )
            else:
                if not isinstance(value, str):
                    raise AppError(
                        422,
                        "VALIDATION_ERROR",
                        "请求参数无效。",
                        details=[{"field": f"body.{key}", "message": "必须是文本字段。"}],
                    )
                texts[key] = value
    finally:
        await form.close()

    return texts, files


def _content_disposition_header(filename: str) -> str:
    ascii_fallback = (
        "".join(ch if 32 <= ord(ch) < 127 and ch not in {'"', "\\"} else "_" for ch in filename)
        or "download"
    )
    utf8_encoded = quote(filename, safe="")
    return f"attachment; filename=\"{ascii_fallback}\"; filename*=UTF-8''{utf8_encoded}"


@router.get("", response_model=Page[Material])
def list_materials(
    actor: CurrentActor,
    course_id: IDPath,
    filters: MaterialFiltersDep,
    page: PageQueryDep,
) -> Page[Material]:
    return material_service.list_materials(actor, course_id, filters, page)


@router.post("", response_model=Material, status_code=201)
async def create_material(
    actor: CurrentActor,
    course_id: IDPath,
    request: Request,
    response: Response,
) -> Material:
    pre_enrollment_id = await run_in_threadpool(
        material_service.precheck_material_create, actor, course_id
    )
    texts, files = await _read_capped_multipart(
        request, allowed_fields={"title", "file"}
    )
    details: list[dict[str, str]] = []
    if "title" not in texts:
        details.append({"field": "body.title", "message": "必填。"})
    if "file" not in files:
        details.append({"field": "body.file", "message": "必填。"})
    if details:
        raise AppError(422, "VALIDATION_ERROR", "请求参数无效。", details=details)

    material_service.normalize_material_title(texts["title"])

    def _run() -> Material:
        with upload_concurrency_limiter.acquire(actor.user_id):
            return material_service.create_material(
                actor,
                course_id,
                texts["title"],
                files["file"],
                expected_enrollment_id=pre_enrollment_id,
            )

    material = await run_in_threadpool(_run)
    response.headers["Location"] = (
        f"/api/v1/courses/{course_id}/materials/{material.id}"
    )
    return material


@router.get("/{material_id}", response_model=Material)
def get_material(
    actor: CurrentActor,
    course_id: IDPath,
    material_id: IDPath,
) -> Material:
    return material_service.get_material(actor, course_id, material_id)


@router.get("/{material_id}/download")
def download_material(
    actor: CurrentActor,
    course_id: IDPath,
    material_id: IDPath,
) -> Response:
    download = material_service.download_material(actor, course_id, material_id)
    return Response(
        content=download.content,
        media_type=download.media_type,
        headers={
            "Content-Length": str(len(download.content)),
            "Content-Disposition": _content_disposition_header(download.filename),
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.patch("/{material_id}", response_model=Material)
async def update_material(
    actor: CurrentActor,
    course_id: IDPath,
    material_id: IDPath,
    request: Request,
    x_expected_revision: Annotated[str | None, Header(alias="X-Expected-Revision")] = None,
) -> Material:
    pre_enrollment_id = await run_in_threadpool(
        material_service.precheck_material_edit, actor, course_id, material_id
    )
    expected_revision = parse_expected_revision(x_expected_revision)
    texts, files = await _read_capped_multipart(
        request, allowed_fields={"title", "file"}
    )
    title = texts.get("title")
    file = files.get("file")
    if title is None and file is None:
        raise AppError(
            422,
            "VALIDATION_ERROR",
            "请求参数无效。",
            details=[{"field": "body", "message": "至少提供一个可变字段。"}],
        )
    if title is not None:
        material_service.normalize_material_title(title)

    def _run() -> Material:
        if file is not None:
            with upload_concurrency_limiter.acquire(actor.user_id):
                return material_service.update_material(
                    actor,
                    course_id,
                    material_id,
                    expected_revision,
                    title=title,
                    file=file,
                    expected_enrollment_id=pre_enrollment_id,
                )
        return material_service.update_material(
            actor,
            course_id,
            material_id,
            expected_revision,
            title=title,
            file=None,
            expected_enrollment_id=pre_enrollment_id,
        )

    return await run_in_threadpool(_run)


@router.delete("/{material_id}", status_code=204)
def delete_material(
    actor: CurrentActor,
    course_id: IDPath,
    material_id: IDPath,
    x_expected_revision: Annotated[str | None, Header(alias="X-Expected-Revision")] = None,
) -> Response:
    material_service.precheck_material_edit(actor, course_id, material_id)
    expected_revision = parse_expected_revision(x_expected_revision)
    material_service.delete_material(actor, course_id, material_id, expected_revision)
    return Response(status_code=204)
