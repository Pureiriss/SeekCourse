from __future__ import annotations

from typing import Annotated, Literal

from fastapi import Depends, Header, Path, Query, Request

from ..api.schemas import MAX_BIGINT, MAX_REVISION
from ..core.errors import AppError
from ..core.ratelimit import login_limiter
from ..services.types import CourseFilters, MaterialFilters, PageQuery

IDPath = Annotated[int, Path(gt=0, le=MAX_BIGINT)]


def page_query(
    page: Annotated[int, Query(ge=1, le=10000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> PageQuery:
    return PageQuery(page=page, page_size=page_size)


def course_filters(
    q: Annotated[str | None, Query(max_length=200)] = None,
    teacher_id: Annotated[int | None, Query(gt=0, le=MAX_BIGINT)] = None,
) -> CourseFilters:
    if q is not None:
        q = q.strip()
        if not 1 <= len(q) <= 100:
            raise AppError(
                422,
                "VALIDATION_ERROR",
                "请求参数无效。",
                details=[{"field": "query.q", "message": "查询关键字须为 1-100 个字符。"}],
            )
    return CourseFilters(q=q, teacher_id=teacher_id)


def material_filters(
    q: Annotated[str | None, Query(max_length=200)] = None,
    visibility: Literal["public", "private"] | None = None,
) -> MaterialFilters:
    if q is not None:
        q = q.strip()
        if not 1 <= len(q) <= 100:
            raise AppError(
                422,
                "VALIDATION_ERROR",
                "请求参数无效。",
                details=[{"field": "query.q", "message": "查询关键字须为 1-100 个字符。"}],
            )
    return MaterialFilters(q=q, visibility=visibility)


def parse_expected_revision(raw_value: str | None) -> int:
    if raw_value is None:
        raise AppError(428, "REVISION_REQUIRED", "缺少 X-Expected-Revision 请求头。")
    stripped = raw_value.strip()
    if not stripped.isascii() or not stripped.isdigit():
        raise AppError(
            422,
            "VALIDATION_ERROR",
            "请求参数无效。",
            details=[
                {
                    "field": "header.X-Expected-Revision",
                    "message": "版本号必须是正整数。",
                }
            ],
        )
    value = int(stripped)
    if not 1 <= value <= MAX_REVISION:
        raise AppError(
            422,
            "VALIDATION_ERROR",
            "请求参数无效。",
            details=[
                {
                    "field": "header.X-Expected-Revision",
                    "message": f"版本号范围须为 1..{MAX_REVISION}。",
                }
            ],
        )
    return value


def expected_revision(
    x_expected_revision: Annotated[
        int | None, Header(alias="X-Expected-Revision", ge=1, le=MAX_REVISION)
    ] = None,
) -> int:
    if x_expected_revision is None:
        raise AppError(428, "REVISION_REQUIRED", "缺少 X-Expected-Revision 请求头。")
    return x_expected_revision


def login_rate_limit(request: Request) -> None:
    client_host = request.client.host if request.client else "unknown"
    retry_after = login_limiter.check(client_host)
    if retry_after is not None:
        raise AppError(
            429,
            "RATE_LIMITED",
            "登录尝试过于频繁，请稍后再试。",
            headers={"Retry-After": str(max(1, int(retry_after + 0.999)))},
        )


PageQueryDep = Annotated[PageQuery, Depends(page_query)]
CourseFiltersDep = Annotated[CourseFilters, Depends(course_filters)]
MaterialFiltersDep = Annotated[MaterialFilters, Depends(material_filters)]
ExpectedRevision = Annotated[int, Depends(expected_revision)]
LoginRateLimit = Annotated[None, Depends(login_rate_limit)]
