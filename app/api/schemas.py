from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    PlainSerializer,
    field_validator,
    model_validator,
)

MAX_BIGINT = 2**63 - 1
MAX_REVISION = 2**31 - 1
_USERNAME = re.compile(r"^[a-z0-9_]{3,32}$")


def _serialize_id(value: int) -> str:
    return str(value)


def _serialize_time(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    value = value.astimezone(UTC)
    text = value.isoformat(timespec="microseconds")
    if text.endswith(".000000+00:00"):
        return text[: -len(".000000+00:00")] + "Z"
    if text.endswith("+00:00"):
        return text[: -len("+00:00")] + "Z"
    return text


ID = Annotated[
    int,
    Field(gt=0, le=MAX_BIGINT),
    PlainSerializer(_serialize_id, return_type=str),
]
Time = Annotated[datetime, PlainSerializer(_serialize_time, return_type=str)]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _normalize_username(value: str) -> str:
    normalized = value.strip().lower()
    if not _USERNAME.fullmatch(normalized):
        raise ValueError("用户名须为 3-32 位小写字母、数字或下划线。")
    return normalized


def _normalize_display_name(value: str) -> str:
    normalized = value.strip()
    if not 1 <= len(normalized) <= 50:
        raise ValueError("昵称长度须为 1-50 个字符。")
    return normalized


def _normalize_title(value: str) -> str:
    normalized = value.strip()
    if not 1 <= len(normalized) <= 100:
        raise ValueError("课程名称长度须为 1-100 个字符。")
    return normalized


def _normalize_description(value: str) -> str:
    normalized = value.strip()
    if len(normalized) > 2000:
        raise ValueError("课程描述长度不得超过 2000 个字符。")
    return normalized


class RegisterIn(StrictModel):
    username: str
    password: str = Field(min_length=8, max_length=128)
    display_name: str
    role: Literal["teacher", "student"]
    teacher_invite_code: str | None = Field(default=None, max_length=128)

    @field_validator("username")
    @classmethod
    def validate_username(cls, value: str) -> str:
        return _normalize_username(value)

    @field_validator("display_name")
    @classmethod
    def validate_display_name(cls, value: str) -> str:
        return _normalize_display_name(value)

    @model_validator(mode="after")
    def validate_invite_code(self) -> RegisterIn:
        if self.role == "student" and "teacher_invite_code" in self.model_fields_set:
            raise ValueError("学生注册不得提供邀请码。")
        return self


class LoginIn(StrictModel):
    username: str
    password: str = Field(min_length=8, max_length=128)

    @field_validator("username")
    @classmethod
    def validate_username(cls, value: str) -> str:
        return _normalize_username(value)


class ProfilePatch(StrictModel):
    display_name: str

    @field_validator("display_name")
    @classmethod
    def validate_display_name(cls, value: str) -> str:
        return _normalize_display_name(value)


class User(BaseModel):
    id: ID
    username: str
    display_name: str
    role: Literal["teacher", "student"]
    created_at: Time


class Token(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int
    user: User


class TeacherSummary(BaseModel):
    id: ID
    display_name: str


class Course(BaseModel):
    id: ID
    title: str
    description: str
    teacher: TeacherSummary
    capacity: int
    enrolled_count: int
    remaining_capacity: int
    is_enrolled: bool
    revision: int
    created_at: Time
    updated_at: Time


class CourseCreate(StrictModel):
    title: str
    description: str = ""
    capacity: int = Field(ge=1, le=500)

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str) -> str:
        return _normalize_title(value)

    @field_validator("description")
    @classmethod
    def validate_description(cls, value: str) -> str:
        return _normalize_description(value)


class CoursePatch(StrictModel):
    title: str | None = None
    description: str | None = None
    capacity: int | None = Field(default=None, ge=1, le=500)

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str | None) -> str | None:
        return _normalize_title(value) if value is not None else None

    @field_validator("description")
    @classmethod
    def validate_description(cls, value: str | None) -> str | None:
        return _normalize_description(value) if value is not None else None

    @model_validator(mode="after")
    def validate_patch(self) -> CoursePatch:
        if not self.model_fields_set:
            raise ValueError("至少提供一个可变字段。")
        for name in self.model_fields_set:
            if getattr(self, name) is None:
                raise ValueError(f"{name} 不能为 null。")
        return self


class Enrollment(BaseModel):
    id: ID
    course: Course
    created_at: Time


class CourseStats(BaseModel):
    course: Course
    enrollment_record_count: int
    public_material_count: int


class Material(BaseModel):
    id: ID
    course_id: ID
    owner_id: ID
    visibility: Literal["public", "private"]
    title: str
    filename: str
    media_type: str
    size_bytes: int
    revision: int
    created_at: Time
    updated_at: Time


class AskIn(StrictModel):
    question: str

    @field_validator("question")
    @classmethod
    def validate_question(cls, value: str) -> str:
        normalized = value.strip()
        if not 1 <= len(normalized) <= 1000:
            raise ValueError("问题长度须为 1-1000 个字符。")
        return normalized


class Citation(BaseModel):
    n: int
    course_id: ID
    material_id: ID
    chunk_id: ID
    title: str
    visibility: Literal["public", "private"]
    page_number: int | None


class QAListItem(BaseModel):
    id: ID
    course_id: ID
    question: str
    status: Literal["answered", "no_context"]
    created_at: Time


class QA(QAListItem):
    answer: str
    model: str | None
    citations: list[Citation]


class Health(BaseModel):
    status: Literal["ok", "unavailable"]


class Page[T](BaseModel):
    items: list[T]
    page: int
    page_size: int
    total: int
