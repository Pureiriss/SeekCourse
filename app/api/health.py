from fastapi import APIRouter
from pydantic import BaseModel

router = APIRouter(prefix="/health", tags=["health"])
class Health(BaseModel):
    status: str

@router.get("/live", response_model=Health)
def live() -> Health:
    return Health(status="ok")

@router.get("/ready", response_model=Health)
def ready() -> Health:
    return Health(status="ok")
