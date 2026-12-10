from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from datetime import UTC, datetime
from typing import Any

import pymysql
from pymysql.cursors import DictCursor

from .errors import AppError


class DatabaseNotConfigured(RuntimeError):
    pass


def utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _error_code(exc: BaseException) -> int | None:
    if not exc.args:
        return None
    code = exc.args[0]
    return code if isinstance(code, int) else None


def raise_database_error(exc: BaseException, *, phase: str) -> None:
    code = _error_code(exc)
    if code in (1205, 1213):
        raise AppError(503, "DB_BUSY", "数据库繁忙，请稍后重试。") from exc
    if code in (1040, 1045, 2002, 2003, 2006, 2013):
        error_code = "DB_OUTCOME_UNKNOWN" if phase == "commit" else "DB_UNAVAILABLE"
        message = (
            "数据库提交结果不确定，请先查询实际状态。"
            if phase == "commit"
            else "数据库暂不可用。"
        )
        raise AppError(503, error_code, message) from exc
    raise exc


class Database:
    def __init__(self, path: str, database: str):
        self.path = path
        self.database = database
        self._instance: Any = None
        self._options: dict[str, Any] | None = None

    def open(self) -> None:
        if self._instance is not None:
            return
        import pylibseekdb

        os.makedirs(self.path, exist_ok=True)
        self._instance = pylibseekdb.open(self.path)
        self._options = dict(self._instance.connection_options())

    def close(self) -> None:
        if self._instance is None:
            return
        try:
            self._instance.close()
        finally:
            self._instance = None
            self._options = None

    def _connect(
        self,
        *,
        database: str | None,
        autocommit: bool = False,
    ) -> pymysql.connections.Connection:
        if self._instance is None or self._options is None:
            raise DatabaseNotConfigured("SeekDB runtime has not been opened")
        options = dict(self._options)
        if database is not None:
            options["database"] = database
        return pymysql.connect(
            autocommit=autocommit,
            cursorclass=DictCursor,
            charset="utf8mb4",
            **options,
        )

    @contextmanager
    def connection(
        self,
        database: str | None = None,
        *,
        autocommit: bool = False,
    ) -> Iterator[pymysql.connections.Connection]:
        target = self.database if database is None else database
        try:
            connection = self._connect(database=target, autocommit=autocommit)
        except pymysql.err.MySQLError as exc:
            raise_database_error(exc, phase="connect")
        try:
            try:
                yield connection
            except AppError:
                raise
            except pymysql.err.MySQLError as exc:
                raise_database_error(exc, phase="statement")
        finally:
            connection.close()

    @contextmanager
    def admin_connection(self) -> Iterator[pymysql.connections.Connection]:
        try:
            connection = self._connect(database=None, autocommit=True)
        except pymysql.err.MySQLError as exc:
            raise_database_error(exc, phase="connect")
        try:
            yield connection
        finally:
            connection.close()

    @contextmanager
    def transaction(self, *, consistent_read: bool = False) -> Iterator[pymysql.connections.Connection]:
        try:
            connection = self._connect(database=self.database)
        except pymysql.err.MySQLError as exc:
            raise_database_error(exc, phase="connect")
        try:
            try:
                with connection.cursor() as cursor:
                    if consistent_read:
                        cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
                        cursor.execute("START TRANSACTION READ ONLY, WITH CONSISTENT SNAPSHOT")
                    else:
                        cursor.execute("SET TRANSACTION ISOLATION LEVEL READ COMMITTED")
                        cursor.execute("START TRANSACTION")
                yield connection
            except AppError:
                connection.rollback()
                raise
            except pymysql.err.MySQLError as exc:
                connection.rollback()
                raise_database_error(exc, phase="statement")
            except Exception:
                connection.rollback()
                raise

            try:
                connection.commit()
            except pymysql.err.MySQLError as exc:
                with suppress(pymysql.err.MySQLError):
                    connection.rollback()
                raise_database_error(exc, phase="commit")
            except Exception:
                with suppress(pymysql.err.MySQLError):
                    connection.rollback()
                raise
        finally:
            connection.close()

    def ping(self) -> None:
        with self.connection() as connection, connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()


_database: Database | None = None


def set_database(database: Database) -> None:
    global _database
    _database = database


def clear_database(database: Database) -> None:
    global _database
    if _database is database:
        _database = None


def get_database() -> Database:
    if _database is None:
        raise DatabaseNotConfigured("SeekDB runtime has not been configured")
    return _database


@contextmanager
def connection(
    database: str | None = None,
    *,
    autocommit: bool = False,
) -> Iterator[pymysql.connections.Connection]:
    """Acquire a short-lived PyMySQL connection from the active database runtime."""
    with get_database().connection(database=database, autocommit=autocommit) as conn:
        yield conn


@contextmanager
def transaction(*, consistent_read: bool = False) -> Iterator[pymysql.connections.Connection]:
    """Open a transaction on the active database runtime."""
    with get_database().transaction(consistent_read=consistent_read) as conn:
        yield conn
