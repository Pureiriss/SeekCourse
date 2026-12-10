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
