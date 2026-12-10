from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor

import pytest

from app.core.errors import AppError
from app.core.security import Actor
from app.repositories import enrollments as enrollment_repo
from app.services import enrollments as enrollment_service

from .helpers import create_course_ok, register_ok, unique


def test_enrollment_lifecycle(client) -> None:
    teacher = register_ok(client, role="teacher")
    student = register_ok(client)
    course = create_course_ok(client, teacher["token"], capacity=2)

    response = client.post(
        f"/api/v1/courses/{course['id']}/enrollment",
        headers=student["headers"],
    )
    assert response.status_code == 201, response.text
    assert response.headers["Location"] == f"/api/v1/courses/{course['id']}/enrollment"
    enrollment = response.json()
    assert enrollment["id"].isdigit()
    assert enrollment["course"]["id"] == course["id"]
    assert enrollment["course"]["enrolled_count"] == 1
    assert enrollment["course"]["remaining_capacity"] == 1
    assert enrollment["course"]["is_enrolled"] is True

    response = client.post(
        f"/api/v1/courses/{course['id']}/enrollment",
        headers=student["headers"],
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "ALREADY_ENROLLED"

    response = client.get(
        "/api/v1/users/me/enrollments",
        headers=student["headers"],
    )
    assert response.status_code == 200
    assert response.json()["total"] == 1
    assert response.json()["items"][0]["id"] == enrollment["id"]

    response = client.get(
        f"/api/v1/courses/{course['id']}/enrollment",
        headers=student["headers"],
    )
    assert response.status_code == 200
    assert response.json()["id"] == enrollment["id"]

    response = client.delete(
        f"/api/v1/courses/{course['id']}/enrollment",
        headers=student["headers"],
    )
    assert response.status_code == 204

    response = client.get(
        f"/api/v1/courses/{course['id']}/enrollment",
        headers=student["headers"],
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "ENROLLMENT_NOT_FOUND"

    response = client.delete(
        f"/api/v1/courses/{course['id']}/enrollment",
        headers=student["headers"],
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "ENROLLMENT_NOT_FOUND"

    response = client.get(
        f"/api/v1/courses/{course['id']}",
        headers=student["headers"],
    )
    assert response.json()["enrolled_count"] == 0
    assert response.json()["is_enrolled"] is False


def test_enrollment_permissions_and_missing_course(client) -> None:
    teacher = register_ok(client, role="teacher")
    student = register_ok(client)
    course = create_course_ok(client, teacher["token"])

    response = client.post(
        f"/api/v1/courses/{course['id']}/enrollment",
        headers=teacher["headers"],
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "FORBIDDEN"

    response = client.post(
        "/api/v1/courses/999999999/enrollment",
        headers=student["headers"],
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "COURSE_NOT_FOUND"

    response = client.delete(
        "/api/v1/courses/999999999/enrollment",
        headers=student["headers"],
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "COURSE_NOT_FOUND"

    response = client.get(
        "/api/v1/courses/999999999/enrollment",
        headers=student["headers"],
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "COURSE_NOT_FOUND"


def test_course_full(client) -> None:
    teacher = register_ok(client, role="teacher")
    first = register_ok(client)
    second = register_ok(client)
    course = create_course_ok(client, teacher["token"], capacity=1)

    response = client.post(
        f"/api/v1/courses/{course['id']}/enrollment",
        headers=first["headers"],
    )
    assert response.status_code == 201

    response = client.post(
        f"/api/v1/courses/{course['id']}/enrollment",
        headers=second["headers"],
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "COURSE_FULL"


def test_concurrent_enrollment_only_one_succeeds(client) -> None:
    teacher = register_ok(client, role="teacher")
    first = register_ok(client)
    second = register_ok(client)
    course = create_course_ok(client, teacher["token"], capacity=1)
    course_id = int(course["id"])

    barrier = threading.Barrier(2)

    def attempt(user_id: str) -> str:
        barrier.wait(timeout=10)
        try:
            enrollment_service.enroll(Actor(int(user_id), "student"), course_id)
            return "ok"
        except AppError as exc:
            return exc.code

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(
            executor.map(
                attempt,
                [first["user"]["id"], second["user"]["id"]],
            )
        )

    assert sorted(results) == ["COURSE_FULL", "ok"]

    response = client.get(
        f"/api/v1/courses/{course['id']}",
        headers=teacher["headers"],
    )
    assert response.json()["enrolled_count"] == 1
    assert response.json()["remaining_capacity"] == 0


def test_enrollment_rolls_back_on_failure(client, monkeypatch) -> None:
    teacher = register_ok(client, role="teacher")
    student = register_ok(client)
    course = create_course_ok(client, teacher["token"], capacity=2)

    def fail(_connection, _course_id):
        raise RuntimeError("simulated failure")

    monkeypatch.setattr(enrollment_repo, "increment_enrolled_count", fail)

    with pytest.raises(RuntimeError):
        enrollment_service.enroll(
            Actor(int(student["user"]["id"]), "student"),
            int(course["id"]),
        )

    response = client.get(
        f"/api/v1/courses/{course['id']}",
        headers=student["headers"],
    )
    assert response.json()["enrolled_count"] == 0

    response = client.get(
        "/api/v1/users/me/enrollments",
        headers=student["headers"],
    )
    assert response.json()["total"] == 0


def test_reenroll_creates_new_id_and_allows_course_delete(client) -> None:
    teacher = register_ok(client, role="teacher")
    student = register_ok(client)
    course = create_course_ok(client, teacher["token"], capacity=1)

    first = client.post(
        f"/api/v1/courses/{course['id']}/enrollment",
        headers=student["headers"],
    )
    assert first.status_code == 201
    assert (
        client.delete(
            f"/api/v1/courses/{course['id']}/enrollment",
            headers=student["headers"],
        ).status_code
        == 204
    )

    second = client.post(
        f"/api/v1/courses/{course['id']}/enrollment",
        headers=student["headers"],
    )
    assert second.status_code == 201
    assert second.json()["id"] != first.json()["id"]

    assert (
        client.delete(
            f"/api/v1/courses/{course['id']}/enrollment",
            headers=student["headers"],
        ).status_code
        == 204
    )
    response = client.delete(
        f"/api/v1/courses/{course['id']}",
        headers={**teacher["headers"], "X-Expected-Revision": "1"},
    )
    assert response.status_code == 204


def test_enrollment_list_pagination(client) -> None:
    teacher = register_ok(client, role="teacher")
    student = register_ok(client)
    courses = [
        create_course_ok(client, teacher["token"], title=unique("课程"))
        for _ in range(3)
    ]
    for course in courses:
        assert (
            client.post(
                f"/api/v1/courses/{course['id']}/enrollment",
                headers=student["headers"],
            ).status_code
            == 201
        )

    response = client.get(
        "/api/v1/users/me/enrollments",
        headers=student["headers"],
        params={"page": 1, "page_size": 2},
    )
    body = response.json()
    assert body["total"] == 3
    assert len(body["items"]) == 2
