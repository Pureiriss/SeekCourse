from __future__ import annotations


def test_unknown_route_error_shape(client) -> None:
    response = client.get("/api/v1/does-not-exist")
    assert response.status_code == 404
    error = response.json()["error"]
    assert error["code"] == "NOT_FOUND"
    assert error["details"] == []
    assert error["request_id"] == response.headers["X-Request-ID"]
    assert response.headers["Cache-Control"] == "no-store"


def test_method_not_allowed_keeps_allow_header(client) -> None:
    response = client.post("/api/v1/health/live")
    assert response.status_code == 405
    assert "GET" in response.headers["Allow"]
    assert response.json()["error"]["code"] == "METHOD_NOT_ALLOWED"


def test_internal_error_shape(client, monkeypatch) -> None:
    from app.repositories import courses as course_repo

    def fail(*_args, **_kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(course_repo, "count_courses", fail)
    from .helpers import register_ok

    account = register_ok(client)
    response = client.get("/api/v1/courses", headers=account["headers"])
    assert response.status_code == 500
    error = response.json()["error"]
    assert error["code"] == "INTERNAL_ERROR"
    assert error["request_id"] == response.headers["X-Request-ID"]


def test_validation_error_details_use_field_prefixes(client) -> None:
    response = client.post("/api/v1/auth/login", json={})
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_ERROR"
    assert {detail["field"] for detail in error["details"]} == {
        "body.username",
        "body.password",
    }


def test_unsupported_media_type_returns_415(client) -> None:
    response = client.post(
        "/api/v1/auth/login",
        content='{"username":"abc","password":"password123"}',
        headers={"Content-Type": "text/plain"},
    )
    assert response.status_code == 415
    assert response.json()["error"]["code"] == "UNSUPPORTED_MEDIA_TYPE"

    response = client.post(
        "/api/v1/auth/login",
        data={"username": "abc", "password": "password123"},
    )
    assert response.status_code == 415
    assert response.json()["error"]["code"] == "UNSUPPORTED_MEDIA_TYPE"

    response = client.post(
        "/api/v1/courses",
        content='{"title":"x","capacity":1}',
        headers={"Content-Type": "text/plain"},
    )
    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"


def test_db_helpers_consistent_snapshot_and_error_mapping(client) -> None:
    import pymysql
    import pytest

    from app.core.db import connection, raise_database_error, transaction
    from app.core.errors import AppError

    with transaction() as conn, conn.cursor() as cursor:
        cursor.execute("SELECT 1 AS ok")
        assert cursor.fetchone()["ok"] == 1

    with transaction(consistent_read=True) as read_conn:
        with read_conn.cursor() as cursor:
            cursor.execute("SELECT COUNT(*) AS total FROM users")
            before = cursor.fetchone()["total"]

        with connection(autocommit=True) as write_conn, write_conn.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO users
                    (username, display_name, password_hash, role, created_at, updated_at)
                VALUES ('snap_u1', '快照用户', 'hash', 'student', UTC_TIMESTAMP(6), UTC_TIMESTAMP(6))
                """
            )

        with read_conn.cursor() as cursor:
            cursor.execute("SELECT COUNT(*) AS total FROM users")
            after = cursor.fetchone()["total"]
        assert before == after == 0

    with pytest.raises(AppError) as busy_exc:
        raise_database_error(pymysql.err.OperationalError(1205, "lock wait"), phase="statement")
    assert busy_exc.value.status_code == 503
    assert busy_exc.value.code == "DB_BUSY"

    with pytest.raises(AppError) as unknown_exc:
        raise_database_error(pymysql.err.OperationalError(2013, "lost"), phase="commit")
    assert unknown_exc.value.status_code == 503
    assert unknown_exc.value.code == "DB_OUTCOME_UNKNOWN"

    with pytest.raises(AppError) as unavail_exc:
        raise_database_error(pymysql.err.OperationalError(2006, "gone"), phase="connect")
    assert unavail_exc.value.status_code == 503
    assert unavail_exc.value.code == "DB_UNAVAILABLE"
