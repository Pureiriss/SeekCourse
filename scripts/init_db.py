from __future__ import annotations

from app.core.config import get_settings
from app.core.db import Database
from app.core.migrations import apply_migrations


def main() -> None:
    settings = get_settings()
    database = Database(settings.seekdb_path, settings.seekdb_database)
    database.open()
    try:
        version = apply_migrations(database, settings.seekdb_database)
        print(f"SeekCourse database is ready at migration version {version}.")
    finally:
        database.close()


if __name__ == "__main__":
    main()
