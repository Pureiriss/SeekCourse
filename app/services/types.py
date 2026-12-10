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


@dataclass(frozen=True)
class FileInput:
    filename: str
    content: bytes


@dataclass(frozen=True)
class EmbeddedChunk:
    ordinal: int
    page_number: int | None
    text: str
    embedding: list[float]


@dataclass(frozen=True)
class PreparedFile:
    filename: str
    media_type: str
    content: bytes
    chunks: list[EmbeddedChunk]


@dataclass(frozen=True)
class Download:
    filename: str
    media_type: str
    content: bytes


@dataclass(frozen=True)
class RetrievedChunk:
    chunk_id: int
    material_id: int
    material_revision: int
    title: str
    visibility: str
    page_number: int | None
    text: str
    distance: float


@dataclass(frozen=True)
class SourceRef:
    material_id: int
    chunk_id: int
    material_revision: int


@dataclass(frozen=True)
class GeneratedAnswer:
    answer: str
    model: str
    cited_numbers: list[int]
