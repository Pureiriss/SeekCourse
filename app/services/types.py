from __future__ import annotations

from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class PageQuery:
    page: int
    page_size: int

    @property
    def limit(self) -> int:
        return self.page_size

    @property
    def offset(self) -> int:
        return (self.page - 1) * self.page_size


@dataclass(frozen=True)
class CourseFilters:
    q: str | None = None
    teacher_id: int | None = None


@dataclass(frozen=True)
class MaterialFilters:
    q: str | None = None
    visibility: Literal["public", "private"] | None = None
