from __future__ import annotations

from app.core.db import get_database
from scripts.seed_demo import DEMO_PASSWORD, seed
from tests.helpers import login


def test_seed_demo_is_idempotent(client) -> None:
    database = get_database()
    with database.transaction() as connection:
        seed(connection)
    with database.transaction() as connection:
        seed(connection)

    teacher = login(client, "demo_teacher", password=DEMO_PASSWORD)
    assert teacher.status_code == 200, teacher.text
    assert teacher.json()["user"]["role"] == "teacher"

    student = login(client, "demo_student", password=DEMO_PASSWORD)
    assert student.status_code == 200, student.text
    student_headers = {"Authorization": f"Bearer {student.json()['access_token']}"}

    response = client.get("/api/v1/courses", headers=student_headers)
    assert response.status_code == 200
    assert response.json()["total"] == 3

    response = client.get("/api/v1/users/me/enrollments", headers=student_headers)
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 1
    assert body["items"][0]["course"]["title"] == "数据库系统"
    assert body["items"][0]["course"]["enrolled_count"] == 1
