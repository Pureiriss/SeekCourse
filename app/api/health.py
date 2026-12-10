from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from ..services import health as health_service
from .schemas import Health

router = APIRouter(prefix="/health", tags=["health"])


@router.get("/live", response_model=Health)
def live() -> Health:
    return health_service.liveness()


@router.get("/ready", response_model=Health)
def ready():
    health = health_service.readiness()
    if health.status != "ok":
        return JSONResponse(status_code=503, content=health.model_dump())
    return health
