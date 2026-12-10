from __future__ import annotations

from typing import Any

import pymysql

from ..core.db import utcnow
from ..core.errors import AppError


def find_by_username(conn: Any, username: str) -> dict[str, Any] | None:
    with conn.cursor() as cursor:
        cursor.execute(
            """
            SELECT id, username, display_name, role, password_hash, created_at
            FROM users
            WHERE username = %s
            """,
            (username,),
        )
        return cursor.fetchone()


def find_by_id(conn: Any, user_id: int) -> dict[str, Any] | None:
    with conn.cursor() as cursor:
        cursor.execute(
            """
            SELECT id, username, display_name, role, created_at
            FROM users
            WHERE id = %s
            """,
            (user_id,),
        )
        return cursor.fetchone()


def insert_user(
    conn: Any,
    *,
    username: str,
    display_name: str,
    password_hash: str,
    role: str,
) -> dict[str, Any]:
    now = utcnow()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO users
                    (username, display_name, password_hash, role, created_at, updated_at)
                VALUES (%s, %s, %s, %s, %s, %s)
                """,
                (username, display_name, password_hash, role, now, now),
            )
            user_id = cursor.lastrowid
    except pymysql.err.IntegrityError as exc:
        if exc.args and exc.args[0] == 1062:
            raise AppError(409, "USERNAME_TAKEN", "用户名已被使用。") from exc
        raise
    return {
        "id": user_id,
        "username": username,
        "display_name": display_name,
        "role": role,
        "created_at": now,
    }


def update_display_name(conn: Any, user_id: int, display_name: str) -> dict[str, Any] | None:
    with conn.cursor() as cursor:
        cursor.execute(
            """
            UPDATE users
            SET display_name = %s, updated_at = %s
            WHERE id = %s
            """,
            (display_name, utcnow(), user_id),
        )
    return find_by_id(conn, user_id)
