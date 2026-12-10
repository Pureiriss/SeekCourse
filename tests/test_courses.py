from __future__ import annotations

from .helpers import (
    auth_headers,
    create_course,
    create_course_ok,
    register_ok,
    unique,
)


def test_student_cannot_create_course(client) -> None:
    account = register_ok(client)
    response = create_course(client, account["token"], title=unique("课程"))
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "FORBIDDEN"


def test_teacher_creates_and_reads_course(client) -> None:
    teacher = register_ok(client, role="teacher")
    response = create_course(
        client,
        teacher["token"],
        title="数据库系统",
        description="关系数据库",
        capacity=30,
    )
    assert response.status_code == 201, response.text
    course = response.json()
    assert response.headers["Location"] == f"/api/v1/courses/{course['id']}"
    assert course["id"].isdigit()
    assert course["teacher"]["id"] == teacher["user"]["id"]
    assert course["capacity"] == 30
    assert course["enrolled_count"] == 0
    assert course["remaining_capacity"] == 30
    assert course["is_enrolled"] is False
    assert course["revision"] == 1

    response = client.get(
        f"/api/v1/courses/{course['id']}",
        headers=teacher["headers"],
    )
    assert response.status_code == 200
    assert response.json()["id"] == course["id"]

    response = client.get(
        "/api/v1/courses/999999999",
        headers=teacher["headers"],
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "COURSE_NOT_FOUND"


def test_course_list_filters_and_pagination(client) -> None:
    teacher = register_ok(client, role="teacher")
    other_teacher = register_ok(client, role="teacher")
    student = register_ok(client)

    first = create_course_ok(
        client, teacher["token"], title="Database Systems", capacity=10
    )
    second = create_course_ok(client, teacher["token"], title="操作系统", capacity=10)
    third = create_course_ok(
        client, other_teacher["token"], title="Database Internals", capacity=10
    )

    response = client.get("/api/v1/courses", headers=student["headers"])
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 3
    assert [item["id"] for item in body["items"]] == [
        third["id"],
        second["id"],
        first["id"],
    ]

    response = client.get(
        "/api/v1/courses",
        headers=student["headers"],
        params={"q": "database"},
    )
    assert response.status_code == 200
    assert response.json()["total"] == 2

    response = client.get(
        "/api/v1/courses",
        headers=student["headers"],
        params={"teacher_id": teacher["user"]["id"]},
    )
    assert response.status_code == 200
    assert response.json()["total"] == 2

    response = client.get(
        "/api/v1/courses",
        headers=student["headers"],
        params={"page": 1, "page_size": 2},
    )
    body = response.json()
    assert body["total"] == 3
    assert len(body["items"]) == 2
    assert body["page"] == 1
    assert body["page_size"] == 2

    response = client.get(
        "/api/v1/courses",
        headers=student["headers"],
        params={"page": 99, "page_size": 2},
    )
    assert response.status_code == 200
    assert response.json()["items"] == []


def test_course_search_treats_wildcards_literally(client) -> None:
    teacher = register_ok(client, role="teacher")
    literal = create_course_ok(client, teacher["token"], title="100%_数据库")
    create_course_ok(client, teacher["token"], title="100X数据库")
    with_backslash = create_course_ok(client, teacher["token"], title="路径\\资料")

    response = client.get(
        "/api/v1/courses",
        headers=teacher["headers"],
        params={"q": "%_"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total"] == 1
    assert body["items"][0]["id"] == literal["id"]

    response = client.get(
        "/api/v1/courses",
        headers=teacher["headers"],
        params={"q": "\\"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total"] == 1
    assert body["items"][0]["id"] == with_backslash["id"]

    response = client.get(
        "/api/v1/courses",
        headers=teacher["headers"],
        params={"q": "  路径  "},
    )
    assert response.status_code == 200
    assert response.json()["total"] == 1

    response = client.get(
        "/api/v1/courses",
        headers=teacher["headers"],
        params={"q": "   "},
    )
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_ERROR"
    assert error["details"][0]["field"] == "query.q"


def test_update_course_revision_and_capacity(client) -> None:
    teacher = register_ok(client, role="teacher")
    other_teacher = register_ok(client, role="teacher")
    course = create_course_ok(client, teacher["token"], capacity=2)

    response = client.patch(
        f"/api/v1/courses/{course['id']}",
        headers=teacher["headers"],
        json={"title": "新名称"},
    )
    assert response.status_code == 428
    assert response.json()["error"]["code"] == "REVISION_REQUIRED"

    response = client.patch(
        f"/api/v1/courses/{course['id']}",
        headers={**teacher["headers"], "X-Expected-Revision": "2"},
        json={"title": "新名称"},
    )
    assert response.status_code == 412
    assert response.json()["error"]["code"] == "STALE_REVISION"

    response = client.patch(
        f"/api/v1/courses/{course['id']}",
        headers={**teacher["headers"], "X-Expected-Revision": "1"},
        json={"title": "新名称", "capacity": 3},
    )
    assert response.status_code == 200, response.text
    updated = response.json()
    assert updated["title"] == "新名称"
    assert updated["capacity"] == 3
    assert updated["revision"] == 2

    response = client.patch(
        f"/api/v1/courses/{course['id']}",
        headers={**other_teacher["headers"], "X-Expected-Revision": "2"},
        json={"title": "越权"},
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "COURSE_NOT_FOUND"

    student = register_ok(client)
    response = client.post(
        f"/api/v1/courses/{course['id']}/enrollment",
        headers=student["headers"],
    )
    assert response.status_code == 201, response.text

    response = client.patch(
        f"/api/v1/courses/{course['id']}",
        headers={**teacher["headers"], "X-Expected-Revision": "2"},
        json={"capacity": 1},
    )
    assert response.status_code == 200
    assert response.json()["revision"] == 3

    second_student = register_ok(client)
    response = client.post(
        f"/api/v1/courses/{course['id']}/enrollment",
        headers=second_student["headers"],
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "COURSE_FULL"

    crowded = create_course_ok(client, teacher["token"], capacity=2)
    assert (
        client.post(
            f"/api/v1/courses/{crowded['id']}/enrollment",
            headers=student["headers"],
        ).status_code
        == 201
    )
    assert (
        client.post(
            f"/api/v1/courses/{crowded['id']}/enrollment",
            headers=second_student["headers"],
        ).status_code
        == 201
    )
    response = client.patch(
        f"/api/v1/courses/{crowded['id']}",
        headers={**teacher["headers"], "X-Expected-Revision": "1"},
        json={"capacity": 1},
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "CAPACITY_BELOW_ENROLLED"


def test_delete_course_dependencies_and_revision(client) -> None:
    teacher = register_ok(client, role="teacher")
    course = create_course_ok(client, teacher["token"])
    student = register_ok(client)

    response = client.delete(
        f"/api/v1/courses/{course['id']}",
        headers={**teacher["headers"], "X-Expected-Revision": "1"},
    )
    assert response.status_code == 204

    course = create_course_ok(client, teacher["token"])
    response = client.post(
        f"/api/v1/courses/{course['id']}/enrollment",
        headers=student["headers"],
    )
    assert response.status_code == 201

    response = client.delete(
        f"/api/v1/courses/{course['id']}",
        headers={**teacher["headers"], "X-Expected-Revision": "1"},
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "COURSE_HAS_DEPENDENCIES"

    response = client.delete(
        f"/api/v1/courses/{course['id']}",
        headers={**teacher["headers"], "X-Expected-Revision": "9"},
    )
    assert response.status_code == 412


def test_course_stats(client) -> None:
    teacher = register_ok(client, role="teacher")
    other_teacher = register_ok(client, role="teacher")
    student = register_ok(client)
    course = create_course_ok(client, teacher["token"], capacity=5)

    response = client.post(
        f"/api/v1/courses/{course['id']}/enrollment",
        headers=student["headers"],
    )
    assert response.status_code == 201

    response = client.get(
        f"/api/v1/courses/{course['id']}/stats",
        headers=teacher["headers"],
    )
    assert response.status_code == 200, response.text
    stats = response.json()
    assert stats["enrollment_record_count"] == 1
    assert stats["public_material_count"] == 0
    assert stats["course"]["enrolled_count"] == 1
    assert stats["course"]["remaining_capacity"] == 4

    response = client.get(
        f"/api/v1/courses/{course['id']}/stats",
        headers=other_teacher["headers"],
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "COURSE_NOT_FOUND"

    response = client.get(
        f"/api/v1/courses/{course['id']}/stats",
        headers=student["headers"],
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "FORBIDDEN"


def test_course_patch_validation(client) -> None:
    teacher = register_ok(client, role="teacher")
    course = create_course_ok(client, teacher["token"])
    headers = {**teacher["headers"], "X-Expected-Revision": "1"}

    response = client.patch(
        f"/api/v1/courses/{course['id']}",
        headers=headers,
        json={},
    )
    assert response.status_code == 422

    response = client.patch(
        f"/api/v1/courses/{course['id']}",
        headers=headers,
        json={"title": None},
    )
    assert response.status_code == 422

    response = client.patch(
        f"/api/v1/courses/{course['id']}",
        headers=headers,
        json={"unknown": "field"},
    )
    assert response.status_code == 422

    response = client.patch(
        f"/api/v1/courses/{course['id']}",
        headers={**teacher["headers"], "X-Expected-Revision": "abc"},
        json={"title": "版本格式错误"},
    )
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_ERROR"
    assert error["details"][0]["field"].startswith("header.")

    response = client.get(
        "/api/v1/courses",
        headers=auth_headers("bad-token"),
    )
    assert response.status_code == 401
