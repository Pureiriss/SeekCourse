from __future__ import annotations

import logging
import time
import uuid

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from .errors import error_payload

logger = logging.getLogger("seekcourse.http")


def install_request_context(app: FastAPI) -> None:
    @app.middleware("http")
    async def request_context(request: Request, call_next):
        request.state.request_id = uuid.uuid4().hex
        started = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception as exc:
            request.state.error_code = "INTERNAL_ERROR"
            logger.error(
                "unhandled error request_id=%s method=%s",
                request.state.request_id,
                request.method,
                exc_info=(type(exc), exc, exc.__traceback__),
            )
            response = JSONResponse(
                status_code=500,
                content=error_payload(
                    request, "INTERNAL_ERROR", "服务器内部错误。"
                ),
            )
        elapsed_ms = (time.perf_counter() - started) * 1000
        response.headers["X-Request-ID"] = request.state.request_id
        response.headers["Cache-Control"] = "no-store"
        route = request.scope.get("route")
        route_path = getattr(route, "path", request.url.path)
        logger.info(
            "request_id=%s method=%s route=%s status=%s duration_ms=%.1f error=%s",
            request.state.request_id,
            request.method,
            route_path,
            response.status_code,
            elapsed_ms,
            getattr(request.state, "error_code", "-"),
        )
        return response
