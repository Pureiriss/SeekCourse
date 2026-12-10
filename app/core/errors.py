from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass, field
from typing import Any

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger("seekcourse.errors")

_LOCATION_PREFIX = {
    "body": "body",
    "query": "query",
    "path": "path",
    "header": "header",
}


@dataclass
class AppError(Exception):
    status_code: int
    code: str
    message: str
    details: list[dict[str, Any]] | None = None
    headers: dict[str, str] = field(default_factory=dict)


def _request_id(request: Request) -> str:
    return getattr(request.state, "request_id", uuid.uuid4().hex)


def error_payload(
    request: Request,
    code: str,
    message: str,
    details: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    return {
        "error": {
            "code": code,
            "message": message,
            "details": details or [],
            "request_id": _request_id(request),
        }
    }


async def app_error_handler(request: Request, exc: AppError) -> JSONResponse:
    request.state.error_code = exc.code
    headers = dict(exc.headers)
    if exc.status_code == 401:
        headers.setdefault("WWW-Authenticate", "Bearer")
    return JSONResponse(
        status_code=exc.status_code,
        content=error_payload(request, exc.code, exc.message, exc.details),
        headers=headers,
    )


async def validation_error_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    request.state.error_code = "VALIDATION_ERROR"
    details: list[dict[str, str]] = []
    for item in exc.errors():
        location = list(item.get("loc", ()))
        if location:
            first = str(location[0])
            location[0] = _LOCATION_PREFIX.get(first, first)
        field_name = ".".join(str(part) for part in location) or "body"
        details.append(
            {
                "field": field_name,
                "message": str(item.get("msg", "输入无效。")),
            }
        )
    return JSONResponse(
        status_code=422,
        content=error_payload(request, "VALIDATION_ERROR", "请求参数无效。", details),
    )


async def http_exception_handler(
    request: Request, exc: StarletteHTTPException
) -> JSONResponse:
    mapping = {
        401: ("UNAUTHENTICATED", "需要登录。"),
        404: ("NOT_FOUND", "资源不存在。"),
        405: ("METHOD_NOT_ALLOWED", "请求方法不允许。"),
    }
    code, message = mapping.get(
        exc.status_code, ("INTERNAL_ERROR", "请求处理失败。")
    )
    request.state.error_code = code
    headers = dict(exc.headers or {})
    return JSONResponse(
        status_code=exc.status_code,
        content=error_payload(request, code, message),
        headers=headers,
    )


async def unhandled_error_handler(request: Request, exc: Exception) -> JSONResponse:
    request.state.error_code = "INTERNAL_ERROR"
    logger.error(
        "unhandled error request_id=%s",
        _request_id(request),
        exc_info=(type(exc), exc, exc.__traceback__),
    )
    return JSONResponse(
        status_code=500,
        content=error_payload(request, "INTERNAL_ERROR", "服务器内部错误。"),
    )
