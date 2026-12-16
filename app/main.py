from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException

from .api import auth, courses, enrollments, health, materials, questions
from .core.config import Settings, get_settings, set_settings
from .core.db import Database, DatabaseNotConfigured, clear_database, set_database
from .core.errors import (
    AppError,
    app_error_handler,
    database_not_configured_handler,
    http_exception_handler,
    unhandled_error_handler,
    validation_error_handler,
)
from .core.http import install_request_context
from .web.routes import mount_static
from .web.routes import router as web_router


def create_app(settings: Settings | None = None) -> FastAPI:
    app_settings = settings or get_settings()
    set_settings(app_settings)
    database = Database(app_settings.seekdb_path, app_settings.seekdb_database)

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        database.open()
        set_database(database)
        application.state.database = database
        try:
            yield
        finally:
            clear_database(database)
            database.close()

    application = FastAPI(
        title=app_settings.app_name,
        version="0.1.0",
        lifespan=lifespan,
    )
    application.state.settings = app_settings
    application.state.database = database

    install_request_context(application)
    application.add_exception_handler(AppError, app_error_handler)
    application.add_exception_handler(RequestValidationError, validation_error_handler)
    application.add_exception_handler(StarletteHTTPException, http_exception_handler)
    application.add_exception_handler(
        DatabaseNotConfigured, database_not_configured_handler
    )
    application.add_exception_handler(Exception, unhandled_error_handler)

    application.include_router(health.router, prefix="/api/v1")
    application.include_router(auth.router, prefix="/api/v1")
    application.include_router(courses.router, prefix="/api/v1")
    application.include_router(enrollments.router, prefix="/api/v1")
    application.include_router(materials.router, prefix="/api/v1")
    application.include_router(questions.router, prefix="/api/v1")
    application.include_router(web_router)
    mount_static(application)
    return application


def __getattr__(name: str):
    if name == "app":
        application = create_app()
        globals()["app"] = application
        return application
    raise AttributeError(name)
