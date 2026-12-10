from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

WEB_DIR = Path(__file__).resolve().parent
PAGES_DIR = WEB_DIR / "pages"
STATIC_DIR = WEB_DIR / "static"

router = APIRouter(include_in_schema=False)


def _page(filename: str) -> FileResponse:
    return FileResponse(PAGES_DIR / filename, media_type="text/html")


@router.get("/")
def login_page() -> FileResponse:
    return _page("login.html")


@router.get("/courses")
def courses_page() -> FileResponse:
    return _page("courses.html")


@router.get("/my-courses")
def my_courses_page() -> FileResponse:
    return _page("my-courses.html")


@router.get("/courses/{course_id}")
def course_page(course_id: int) -> FileResponse:
    return _page("course.html")


@router.get("/courses/{course_id}/materials")
def materials_page(course_id: int) -> FileResponse:
    return _page("materials.html")


@router.get("/courses/{course_id}/questions")
def questions_page(course_id: int) -> FileResponse:
    return _page("questions.html")


def mount_static(app: FastAPI) -> None:
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
