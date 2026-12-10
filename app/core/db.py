from contextlib import contextmanager
from collections.abc import Iterator
from typing import Any

class DatabaseNotConfigured(RuntimeError):
    pass

class Database:
    """SeekDB connection boundary. Replace the body after validating the target driver."""
    def __init__(self, path: str, database: str):
        self.path, self.database = path, database
        self._connection_factory: Any = None

    def configure_connection_factory(self, factory: Any) -> None:
        self._connection_factory = factory

    @contextmanager
    def connection(self) -> Iterator[Any]:
        if self._connection_factory is None:
            raise DatabaseNotConfigured("SeekDB connection factory has not been configured")
        connection = self._connection_factory()
        try:
            yield connection
        finally:
            connection.close()

    @contextmanager
    def transaction(self) -> Iterator[Any]:
        with self.connection() as connection:
            try:
                yield connection
                connection.commit()
            except Exception:
                connection.rollback()
                raise
