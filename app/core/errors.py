from dataclasses import dataclass
from fastapi import Request
from fastapi.responses import JSONResponse

@dataclass
class AppError(Exception):
    status_code: int
    code: str
    message: str
    details: list[dict] | None = None

async def app_error_handler(_: Request, exc: AppError) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content={"error": {
        "code": exc.code, "message": exc.message, "details": exc.details or [],
    }})
