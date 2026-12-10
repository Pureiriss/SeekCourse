from __future__ import annotations

import hmac

from ..api.schemas import LoginIn, ProfilePatch, RegisterIn, Token, User
from ..core.config import get_settings
from ..core.db import get_database
from ..core.errors import AppError
from ..core.security import (
    TOKEN_TTL_SECONDS,
    Actor,
    hash_password,
    issue_access_token,
    verify_password_or_dummy,
)
from ..repositories.users import (
    find_by_id,
    find_by_username,
    insert_user,
    update_display_name,
)
from .mappers import user_from_row


def register(data: RegisterIn) -> User:
    settings = get_settings()
    if data.role == "teacher":
        provided = (data.teacher_invite_code or "").encode("utf-8")
        expected = settings.teacher_invite_code.encode("utf-8")
        if not data.teacher_invite_code or not hmac.compare_digest(provided, expected):
            raise AppError(403, "TEACHER_INVITE_INVALID", "教师邀请码无效。")

    password_digest = hash_password(data.password)
    with get_database().transaction() as connection:
        row = insert_user(
            connection,
            username=data.username,
            display_name=data.display_name,
            password_hash=password_digest,
            role=data.role,
        )
    return user_from_row(row)


def login(data: LoginIn) -> Token:
    with get_database().connection() as connection:
        row = find_by_username(connection, data.username)
    password_ok = verify_password_or_dummy(
        data.password, row["password_hash"] if row else None
    )
    if row is None or not password_ok:
        raise AppError(401, "INVALID_CREDENTIALS", "用户名或密码错误。")
    return Token(
        access_token=issue_access_token(row["id"]),
        expires_in=TOKEN_TTL_SECONDS,
        user=user_from_row(row),
    )


def get_profile(actor: Actor) -> User:
    with get_database().connection() as connection:
        row = find_by_id(connection, actor.user_id)
    if row is None:
        raise AppError(401, "UNAUTHENTICATED", "登录状态无效。")
    return user_from_row(row)


def update_profile(actor: Actor, data: ProfilePatch) -> User:
    with get_database().transaction() as connection:
        row = update_display_name(connection, actor.user_id, data.display_name)
    if row is None:
        raise AppError(401, "UNAUTHENTICATED", "登录状态无效。")
    return user_from_row(row)
