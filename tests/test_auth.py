from __future__ import annotations

from datetime import UTC, datetime, timedelta

import jwt

from .helpers import auth_headers, login, register, register_ok, unique


def test_register_student_and_login(client) -> None:
    username = unique("student")
    response = register(client, username=username, display_name="学生甲")
    assert response.status_code == 201, response.text
    user = response.json()
    assert user["id"].isdigit()
    assert user["username"] == username
    assert user["display_name"] == "学生甲"
    assert user["role"] == "student"
    assert user["created_at"].endswith("Z")
    assert "password" not in user

    response = login(client, username)
    assert response.status_code == 200, response.text
    token = response.json()
    assert token["token_type"] == "bearer"
    assert token["expires_in"] == 3600
    assert token["user"]["id"] == user["id"]


def test_register_normalizes_username(client) -> None:
    username = unique("Student").upper()
    response = register(client, username=f"  {username}  ")
    assert response.status_code == 201, response.text
    assert response.json()["username"] == username.lower()


def test_register_duplicate_username(client) -> None:
    username = unique("dup")
    assert register(client, username=username).status_code == 201
    response = register(client, username=username)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "USERNAME_TAKEN"


def test_register_validation_errors(client) -> None:
    response = register(client, username="ab")
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_ERROR"
    assert error["details"][0]["field"].startswith("body.")

    response = register(client, role="student", invite_code="teacher-invite-code")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


def test_teacher_registration_requires_valid_invite(client) -> None:
    response = register(client, role="teacher", invite_code="wrong-code")
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "TEACHER_INVITE_INVALID"

    response = register(client, role="teacher", include_invite=False)
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "TEACHER_INVITE_INVALID"

    response = register(client, role="teacher")
    assert response.status_code == 201, response.text
    assert response.json()["role"] == "teacher"


def test_login_rejects_bad_credentials(client) -> None:
    account = register_ok(client)
    username = account["user"]["username"]

    response = login(client, username, password="wrongpass1")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "INVALID_CREDENTIALS"

    response = login(client, unique("missing"))
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "INVALID_CREDENTIALS"
    assert response.headers["WWW-Authenticate"] == "Bearer"


def test_current_user_and_profile_update(client) -> None:
    account = register_ok(client)
    headers = account["headers"]

    response = client.get("/api/v1/users/me", headers=headers)
    assert response.status_code == 200
    assert response.json()["id"] == account["user"]["id"]

    response = client.patch(
        "/api/v1/users/me",
        headers=headers,
        json={"display_name": "新昵称"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["display_name"] == "新昵称"

    response = client.get("/api/v1/users/me")
    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"

    response = client.get("/api/v1/users/me", headers=auth_headers("not-a-token"))
    assert response.status_code == 401

    response = client.patch(
        "/api/v1/users/me",
        headers=headers,
        json={"display_name": "新昵称", "role": "teacher"},
    )
    assert response.status_code == 422


def test_expired_token_is_rejected(client) -> None:
    settings = client.app.state.settings
    now = datetime.now(UTC)
    token = jwt.encode(
        {
            "sub": "1",
            "iss": "seekcourse",
            "aud": "seekcourse-web",
            "iat": now - timedelta(hours=2),
            "exp": now - timedelta(hours=1),
        },
        settings.jwt_secret,
        algorithm="HS256",
    )
    response = client.get("/api/v1/users/me", headers=auth_headers(token))
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHENTICATED"


def test_login_rate_limit(client) -> None:
    account = register_ok(client)
    username = account["user"]["username"]
    for _ in range(9):
        assert login(client, username, password="wrongpass1").status_code == 401
    response = login(client, username, password="wrongpass1")
    assert response.status_code == 429
    assert response.json()["error"]["code"] == "RATE_LIMITED"
    assert int(response.headers["Retry-After"]) >= 1


def test_login_payload_validation(client) -> None:
    response = client.post(
        "/api/v1/auth/login",
        json={"username": "valid_name", "password": "short"},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"
