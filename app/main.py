from fastapi import FastAPI
from .api import auth, health
from .core.errors import AppError, app_error_handler
from .core.config import get_settings

settings = get_settings()
app = FastAPI(title=settings.app_name, version="0.1.0")
app.add_exception_handler(AppError, app_error_handler)
app.include_router(health.router, prefix="/api/v1")
app.include_router(auth.router, prefix="/api/v1")

@app.get("/", include_in_schema=False)
def index() -> dict:
    return {"service": settings.app_name, "docs": "/docs"}
