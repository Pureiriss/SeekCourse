from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

import jwt
from fastapi import Depends, Header, Request
from pwdlib import PasswordHash
from pwdlib.exceptions import HashVerificationError, UnknownHashError

from ..repositories.users import find_by_id
from .config import get_settings
from .db import get_database
from .errors import AppError

TOKEN_TTL_SECONDS = 3600
JWT_ISSUER = "seekcourse"
JWT_AUDIENCE = "seekcourse-web"

password_hash = PasswordHash.recommended()
_DUMMY_HASH = password_hash.hash("seekcourse-dummy-password")


@dataclass(frozen=True)
class Actor:
    user_id: int
    role: Literal["teacher", "student"]


def hash_password(value: str) -> str:
    return password_hash.hash(value)


def verify_password(value: str, encoded: str) -> bool:
    try:
        return password_hash.verify(value, encoded)
    except (HashVerificationError, UnknownHashError, ValueError):
        return False


def verify_password_or_dummy(value: str, encoded: str | None) -> bool:
    return verify_password(value, encoded or _DUMMY_HASH)


def issue_access_token(user_id: int) -> str:
    now = datetime.now(UTC)
    payload = {
        "sub": str(user_id),
        "iss": JWT_ISSUER,
        "aud": JWT_AUDIENCE,
        "iat": now,
        "exp": now + timedelta(seconds=TOKEN_TTL_SECONDS),
    }
    return jwt.encode(payload, get_settings().jwt_secret, algorithm="HS256")


def _decode_token(token: str) -> int:
    try:
        payload = jwt.decode(
            token,
            get_settings().jwt_secret,
            algorithms=["HS256"],
            issuer=JWT_ISSUER,
            audience=JWT_AUDIENCE,
            options={"require": ["sub", "iss", "aud", "iat", "exp"]},
        )
        return int(payload["sub"])
    except (jwt.InvalidTokenError, KeyError, TypeError, ValueError) as exc:
        raise AppError(401, "UNAUTHENTICATED", "登录状态无效。") from exc


def get_current_actor(
    request: Request,
    authorization: Annotated[str | None, Header()] = None,
) -> Actor:
    if not authorization or not authorization.startswith("Bearer "):
        raise AppError(401, "UNAUTHENTICATED", "需要登录。")
    user_id = _decode_token(authorization[7:])
    with get_database().connection() as connection:
        user = find_by_id(connection, user_id)
    if user is None:
        raise AppError(401, "UNAUTHENTICATED", "登录状态无效。")
    return Actor(user_id=user_id, role=user["role"])


def require_teacher(
    actor: Annotated[Actor, Depends(get_current_actor)],
) -> Actor:
    if actor.role != "teacher":
        raise AppError(403, "FORBIDDEN", "需要教师权限。")
    return actor


def require_student(
    actor: Annotated[Actor, Depends(get_current_actor)],
) -> Actor:
    if actor.role != "student":
        raise AppError(403, "FORBIDDEN", "需要学生权限。")
    return actor


CurrentActor = Annotated[Actor, Depends(get_current_actor)]
TeacherActor = Annotated[Actor, Depends(require_teacher)]
StudentActor = Annotated[Actor, Depends(require_student)]
