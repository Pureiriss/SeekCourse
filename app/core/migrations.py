from __future__ import annotations

import re
from pathlib import Path

import pymysql

from .db import Database, utcnow

MIGRATIONS_DIR = Path(__file__).resolve().parents[2] / "migrations"
_MIGRATION_NAME = re.compile(r"^(\d{3})_[^/]+\.sql$")


def discover_migrations() -> list[tuple[int, Path]]:
    migrations: list[tuple[int, Path]] = []
    for path in sorted(MIGRATIONS_DIR.glob("*.sql")):
        match = _MIGRATION_NAME.match(path.name)
        if match:
            migrations.append((int(match.group(1)), path))
    return migrations


def expected_version() -> int:
    migrations = discover_migrations()
    return migrations[-1][0] if migrations else 0


def split_sql(script: str) -> list[str]:
    statements: list[str] = []
    buffer: list[str] = []
    index = 0
    quote: str | None = None
    line_comment = False
    block_comment = False

    while index < len(script):
        char = script[index]
        next_char = script[index + 1] if index + 1 < len(script) else ""

        if line_comment:
            if char == "\n":
                line_comment = False
                buffer.append(char)
            index += 1
            continue

        if block_comment:
            if char == "*" and next_char == "/":
                block_comment = False
                index += 2
                continue
            index += 1
            continue

        if quote is not None:
            buffer.append(char)
            if char == "\\" and quote in ("'", '"'):
                if next_char:
                    buffer.append(next_char)
                    index += 2
                    continue
            elif char == quote:
                if next_char == quote:
                    buffer.append(next_char)
                    index += 2
                    continue
                quote = None
            index += 1
            continue

        if char in ("'", '"', "`"):
            quote = char
            buffer.append(char)
            index += 1
            continue

        if char == "-" and next_char == "-":
            line_comment = True
            index += 2
            continue

        if char == "/" and next_char == "*":
            block_comment = True
            index += 2
            continue

        if char == ";":
            statement = "".join(buffer).strip()
            if statement:
                statements.append(statement)
            buffer = []
            index += 1
            continue

        buffer.append(char)
        index += 1

    tail = "".join(buffer).strip()
    if tail:
        statements.append(tail)
    return statements


def current_version(database: Database, database_name: str) -> int:
    try:
        with (
            database.connection(database=database_name) as connection,
            connection.cursor() as cursor,
        ):
            cursor.execute("SELECT MAX(version) AS version FROM schema_migrations")
            row = cursor.fetchone()
    except pymysql.err.ProgrammingError as exc:
        if exc.args and exc.args[0] == 1146:
            return 0
        raise
    if row is None or row["version"] is None:
        return 0
    return int(row["version"])


def apply_migrations(database: Database, database_name: str) -> int:
    with database.admin_connection() as connection, connection.cursor() as cursor:
        cursor.execute(
            f"CREATE DATABASE IF NOT EXISTS `{database_name}` "
            "CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
        )

    with (
        database.connection(database=database_name, autocommit=True) as connection,
        connection.cursor() as cursor,
    ):
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version INT NOT NULL,
                name VARCHAR(200) NOT NULL,
                applied_at DATETIME(6) NOT NULL,
                PRIMARY KEY (version)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
            """
        )

    applied = current_version(database, database_name)
    for version, path in discover_migrations():
        if version <= applied:
            continue
        statements = split_sql(path.read_text(encoding="utf-8"))
        with (
            database.connection(database=database_name, autocommit=True) as connection,
            connection.cursor() as cursor,
        ):
            for statement in statements:
                cursor.execute(statement)
            cursor.execute(
                "INSERT INTO schema_migrations (version, name, applied_at) VALUES (%s, %s, %s)",
                (version, path.name, utcnow()),
            )
        applied = version
    return applied
