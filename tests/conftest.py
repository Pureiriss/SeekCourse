from __future__ import annotations

import shutil
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.db import Database, get_database
from app.core.migrations import apply_migrations
from app.core.ratelimit import (
    login_limiter,
    qa_concurrency_limiter,
    upload_concurrency_limiter,
)
from app.main import create_app

REPO_ROOT = Path(__file__).resolve().parents[1]
TEST_DATA_ROOT = REPO_ROOT / ".test-data"


@pytest.fixture(scope="session")
def test_settings() -> Settings:
    TEST_DATA_ROOT.mkdir(parents=True, exist_ok=True)
    for stale in TEST_DATA_ROOT.glob("seekdb-*"):
        shutil.rmtree(stale, ignore_errors=True)
    run_id = uuid.uuid4().hex[:12]
    data_dir = TEST_DATA_ROOT / f"seekdb-{run_id}"
    data_dir.mkdir(parents=True, exist_ok=True)
    settings = Settings(
        app_env="test",
        jwt_secret="test-secret-" + "x" * 32,
        teacher_invite_code="teacher-invite-code",
        seekdb_path=str(data_dir),
        seekdb_database=f"seekcourse_test_{run_id}",
    )
    database = Database(settings.seekdb_path, settings.seekdb_database)
    database.open()
    try:
        apply_migrations(database, settings.seekdb_database)
    finally:
        database.close()
    yield settings
    shutil.rmtree(data_dir, ignore_errors=True)


@pytest.fixture(scope="session")
def application(test_settings: Settings):
    return create_app(test_settings)


@pytest.fixture(scope="session")
def client(application):
    with TestClient(application, raise_server_exceptions=False) as test_client:
        yield test_client


@pytest.fixture(autouse=True)
def reset_database(client):
    login_limiter.reset()
    upload_concurrency_limiter.reset()
    qa_concurrency_limiter.reset()
    database = get_database()
    with database.transaction() as connection, connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT table_name
            FROM information_schema.tables
            WHERE table_schema = DATABASE() AND table_name <> 'schema_migrations'
            """
        )
        tables = [row["table_name"] for row in cursor.fetchall()]
        if tables:
            cursor.execute("SET FOREIGN_KEY_CHECKS = 0")
            for table_name in tables:
                cursor.execute(f"TRUNCATE TABLE `{table_name}`")
            cursor.execute("SET FOREIGN_KEY_CHECKS = 1")
    yield
