from __future__ import annotations

import uuid
from typing import Any

from fastapi.testclient import TestClient

PASSWORD = "password123"


def unique(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def register(
    client: TestClient,
    *,
    role: str = "student",
    username: str | None = None,
    password: str = PASSWORD,
    display_name: str | None = None,
    invite_code: str | None = None,
    include_invite: bool = True,
    **overrides: Any,
):
    payload = {
        "username": username or unique(role),
        "password": password,
        "display_name": display_name or (username or unique("用户")),
        "role": role,
    }
    if invite_code is not None:
        payload["teacher_invite_code"] = invite_code
    elif role == "teacher" and include_invite:
        payload["teacher_invite_code"] = "teacher-invite-code"
    payload.update(overrides)
    return client.post("/api/v1/auth/register", json=payload)


def login(
    client: TestClient,
    username: str,
    *,
    password: str = PASSWORD,
):
    return client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": password},
    )


def register_ok(
    client: TestClient,
    *,
    role: str = "student",
    username: str | None = None,
    display_name: str | None = None,
    password: str = PASSWORD,
) -> dict[str, Any]:
    response = register(
        client,
        role=role,
        username=username,
        display_name=display_name,
        password=password,
    )
    assert response.status_code == 201, response.text
    user = response.json()
    login_response = login(client, user["username"], password=password)
    assert login_response.status_code == 200, login_response.text
    token = login_response.json()["access_token"]
    return {"token": token, "user": user, "headers": auth_headers(token)}


def create_course(
    client: TestClient,
    token: str,
    *,
    title: str | None = None,
    capacity: int = 10,
    description: str = "",
):
    return client.post(
        "/api/v1/courses",
        headers=auth_headers(token),
        json={
            "title": title or unique("课程"),
            "description": description,
            "capacity": capacity,
        },
    )


def create_course_ok(
    client: TestClient,
    token: str,
    *,
    title: str | None = None,
    capacity: int = 10,
    description: str = "",
) -> dict[str, Any]:
    response = create_course(
        client,
        token,
        title=title,
        capacity=capacity,
        description=description,
    )
    assert response.status_code == 201, response.text
    return response.json()
