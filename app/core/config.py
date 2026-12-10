from __future__ import annotations

import re
from functools import lru_cache

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_DATABASE_NAME = re.compile(r"^[A-Za-z0-9_]+$")


class Settings(BaseSettings):
    app_env: str = "development"
    app_name: str = "SeekCourse"
    seekdb_path: str = "./data/seekdb"
    seekdb_database: str = "seekcourse"
    jwt_secret: str
    teacher_invite_code: str
    embedding_model: str = "BAAI/bge-small-zh-v1.5"
    embedding_model_revision: str = "unverified"
    deepseek_api_key: str | None = None
    deepseek_base_url: str = "https://api.deepseek.com"
    deepseek_model: str = "deepseek-flash"
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    @field_validator("jwt_secret")
    @classmethod
    def validate_jwt_secret(cls, value: str) -> str:
        if len(value.encode("utf-8")) < 32:
            raise ValueError("JWT_SECRET must contain at least 32 bytes")
        return value

    @field_validator("teacher_invite_code")
    @classmethod
    def validate_teacher_invite_code(cls, value: str) -> str:
        if not value:
            raise ValueError("TEACHER_INVITE_CODE must not be empty")
        return value

    @field_validator("seekdb_database")
    @classmethod
    def validate_seekdb_database(cls, value: str) -> str:
        if not _DATABASE_NAME.fullmatch(value):
            raise ValueError("SEEKDB_DATABASE must match [A-Za-z0-9_]+")
        return value


@lru_cache
def _load_settings() -> Settings:
    return Settings()


_configured_settings: Settings | None = None


def set_settings(settings: Settings) -> None:
    global _configured_settings
    _configured_settings = settings


def get_settings() -> Settings:
    return _configured_settings or _load_settings()
