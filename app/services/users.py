from __future__ import annotations

from ..api.schemas import ProfilePatch, User
from ..core.db import get_database
from ..core.errors import AppError
from ..core.security import Actor
from ..repositories.users import find_by_id, update_display_name
from .mappers import user_from_row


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
