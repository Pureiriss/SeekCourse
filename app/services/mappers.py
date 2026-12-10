from __future__ import annotations

from typing import Any, TypeVar

from ..api.schemas import (
    Course,
    Enrollment,
    Page,
    TeacherSummary,
    User,
)

T = TypeVar("T")


def user_from_row(row: dict[str, Any]) -> User:
    return User(
        id=row["id"],
        username=row["username"],
        display_name=row["display_name"],
        role=row["role"],
        created_at=row["created_at"],
    )


def course_from_row(row: dict[str, Any]) -> Course:
    capacity = int(row["capacity"])
    enrolled_count = int(row["enrolled_count"])
    return Course(
        id=row["id"],
        title=row["title"],
        description=row["description"],
        teacher=TeacherSummary(
            id=row["teacher_id"],
            display_name=row["teacher_display_name"],
        ),
        capacity=capacity,
        enrolled_count=enrolled_count,
        remaining_capacity=capacity - enrolled_count,
        is_enrolled=bool(row["is_enrolled"]),
        revision=int(row["revision"]),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def enrollment_from_row(row: dict[str, Any]) -> Enrollment:
    return Enrollment(
        id=row["enrollment_id"],
        course=course_from_row(row),
        created_at=row["enrollment_created_at"],
    )


def page[T](items: list[T], page_number: int, page_size: int, total: int) -> Page[T]:
    return Page(items=items, page=page_number, page_size=page_size, total=total)
