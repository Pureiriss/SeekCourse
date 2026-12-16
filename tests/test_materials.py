from __future__ import annotations

import threading

import pytest

from app.core.db import connection
from app.core.errors import AppError
from app.repositories import materials as material_repo
from app.services import files
from app.services import materials as material_service

from .helpers import create_course_ok, register_ok


class _FakeTokenizer:
    is_fast = False

    def encode(self, text: str, add_special_tokens: bool = False) -> list[int]:
        return [ord(ch) for ch in text]

    def decode(self, token_ids: list[int], skip_special_tokens: bool = True) -> str:
        return "".join(chr(code) for code in token_ids)


@pytest.fixture(autouse=True)
def mock_embeddings(monkeypatch):
    monkeypatch.setattr(files, "get_tokenizer", lambda: _FakeTokenizer())
    monkeypatch.setattr(
        files,
        "embed_texts",
        lambda texts: [[1.0] + [0.0] * 511 for _ in texts],
    )


def _chunk_count(material_id: int) -> int:
    with connection() as conn, conn.cursor() as cursor:
        cursor.execute(
            "SELECT COUNT(*) AS total FROM material_chunks WHERE material_id = %s",
            (material_id,),
        )
        row = cursor.fetchone()
    return int(row["total"]) if row else 0


def test_material_permissions_and_isolation_at05(client) -> None:
    teacher = register_ok(client, role="teacher")
    other_teacher = register_ok(client, role="teacher")
    student1 = register_ok(client, role="student")
    student2 = register_ok(client, role="student")
    unenrolled = register_ok(client, role="student")

    course = create_course_ok(client, teacher["token"], title="数据库原理")
    other_course = create_course_ok(client, other_teacher["token"], title="编译原理")

    assert (
        client.post(
            f"/api/v1/courses/{course['id']}/enrollment",
            headers=student1["headers"],
        ).status_code
        == 201
    )
    assert (
        client.post(
            f"/api/v1/courses/{course['id']}/enrollment",
            headers=student2["headers"],
        ).status_code
        == 201
    )

    # Teacher uploads public material
    res = client.post(
        f"/api/v1/courses/{course['id']}/materials",
        headers=teacher["headers"],
        data={"title": "第一章课件"},
        files={"file": ("ch1.md", b"# BCNF\nContent here", "text/markdown")},
    )
    assert res.status_code == 201, res.text
    pub_mat = res.json()
    assert res.headers["Location"] == f"/api/v1/courses/{course['id']}/materials/{pub_mat['id']}"
    assert pub_mat["visibility"] == "public"
    assert pub_mat["revision"] == 1
    assert _chunk_count(int(pub_mat["id"])) == 1

    # Student 1 and Student 2 upload private notes
    res1 = client.post(
        f"/api/v1/courses/{course['id']}/materials",
        headers=student1["headers"],
        data={"title": "学生1笔记"},
        files={"file": ("note1.txt", b"Student 1 private sentinel", "text/plain")},
    )
    assert res1.status_code == 201, res1.text
    note1 = res1.json()
    assert note1["visibility"] == "private"

    res2 = client.post(
        f"/api/v1/courses/{course['id']}/materials",
        headers=student2["headers"],
        data={"title": "学生2笔记"},
        files={"file": ("note2.txt", b"Student 2 private sentinel", "text/plain")},
    )
    assert res2.status_code == 201, res2.text
    note2 = res2.json()

    # Stats exclude private notes
    stats = client.get(
        f"/api/v1/courses/{course['id']}/stats", headers=teacher["headers"]
    )
    assert stats.status_code == 200
    assert stats.json()["public_material_count"] == 1

    # Teacher sees only public materials; private filter returns empty page
    t_list = client.get(
        f"/api/v1/courses/{course['id']}/materials", headers=teacher["headers"]
    )
    assert t_list.status_code == 200
    assert [m["id"] for m in t_list.json()["items"]] == [pub_mat["id"]]

    t_priv = client.get(
        f"/api/v1/courses/{course['id']}/materials",
        headers=teacher["headers"],
        params={"visibility": "private"},
    )
    assert t_priv.status_code == 200
    assert t_priv.json()["total"] == 0
    assert t_priv.json()["items"] == []

    # Student 1 sees public + own private, never Student 2's private
    s1_list = client.get(
        f"/api/v1/courses/{course['id']}/materials", headers=student1["headers"]
    )
    assert s1_list.status_code == 200
    assert {m["id"] for m in s1_list.json()["items"]} == {pub_mat["id"], note1["id"]}

    # Search filter q trims whitespace and escapes wildcards
    s1_search = client.get(
        f"/api/v1/courses/{course['id']}/materials",
        headers=student1["headers"],
        params={"q": "  学生1  "},
    )
    assert s1_search.status_code == 200
    assert [m["id"] for m in s1_search.json()["items"]] == [note1["id"]]

    # Isolation checks
    assert (
        client.get(
            f"/api/v1/courses/{course['id']}/materials/{note2['id']}",
            headers=student1["headers"],
        ).status_code
        == 404
    )
    assert (
        client.get(
            f"/api/v1/courses/{course['id']}/materials/{note1['id']}",
            headers=teacher["headers"],
        ).status_code
        == 404
    )
    # Cross-course material ID -> 404
    assert (
        client.get(
            f"/api/v1/courses/{other_course['id']}/materials/{pub_mat['id']}",
            headers=other_teacher["headers"],
        ).status_code
        == 404
    )

    # Other teacher -> 403 FORBIDDEN; unenrolled student -> 403 NOT_ENROLLED
    assert (
        client.get(
            f"/api/v1/courses/{course['id']}/materials",
            headers=other_teacher["headers"],
        ).json()["error"]["code"]
        == "FORBIDDEN"
    )
    assert (
        client.get(
            f"/api/v1/courses/{course['id']}/materials",
            headers=unenrolled["headers"],
        ).json()["error"]["code"]
        == "NOT_ENROLLED"
    )

    # Download checks headers and content
    dl = client.get(
        f"/api/v1/courses/{course['id']}/materials/{pub_mat['id']}/download",
        headers=student1["headers"],
    )
    assert dl.status_code == 200
    assert dl.content == b"# BCNF\nContent here"
    assert dl.headers["X-Content-Type-Options"] == "nosniff"
    assert "attachment" in dl.headers["Content-Disposition"]
    assert int(dl.headers["Content-Length"]) == len(dl.content)

    # Student cannot edit/delete teacher's visible public material -> 403 FORBIDDEN
    patch_pub = client.patch(
        f"/api/v1/courses/{course['id']}/materials/{pub_mat['id']}",
        headers={**student1["headers"], "X-Expected-Revision": "1"},
        files={"title": (None, "越权修改")},
    )
    assert patch_pub.status_code == 403
    assert patch_pub.json()["error"]["code"] == "FORBIDDEN"

    del_pub = client.delete(
        f"/api/v1/courses/{course['id']}/materials/{pub_mat['id']}",
        headers={**student1["headers"], "X-Expected-Revision": "1"},
    )
    assert del_pub.status_code == 403
    assert del_pub.json()["error"]["code"] == "FORBIDDEN"

    # Unenrolled student missing X-Expected-Revision still hits 403 NOT_ENROLLED before 428
    assert (
        client.patch(
            f"/api/v1/courses/{course['id']}/materials/{pub_mat['id']}",
            headers=unenrolled["headers"],
            files={"title": (None, "x")},
        ).json()["error"]["code"]
        == "NOT_ENROLLED"
    )


def test_material_update_replace_rollback_and_revision_at07(client, monkeypatch) -> None:
    teacher = register_ok(client, role="teacher")
    course = create_course_ok(client, teacher["token"])

    created = client.post(
        f"/api/v1/courses/{course['id']}/materials",
        headers=teacher["headers"],
        data={"title": "初始标题"},
        files={"file": ("v1.txt", b"version one text", "text/plain")},
    ).json()
    mat_id = int(created["id"])

    # Missing/stale revision and wrong content-type
    assert (
        client.patch(
            f"/api/v1/courses/{course['id']}/materials/{mat_id}",
            headers=teacher["headers"],
            files={"title": (None, "无版本号")},
        ).status_code
        == 428
    )
    assert (
        client.patch(
            f"/api/v1/courses/{course['id']}/materials/{mat_id}",
            headers={**teacher["headers"], "X-Expected-Revision": "1"},
            data={"title": "非multipart请求"},
        ).status_code
        == 415
    )
    assert (
        client.patch(
            f"/api/v1/courses/{course['id']}/materials/{mat_id}",
            headers={**teacher["headers"], "X-Expected-Revision": "99"},
            files={"title": (None, "过期版本号")},
        ).status_code
        == 412
    )

    # Title-only update increments revision and preserves chunks
    renamed = client.patch(
        f"/api/v1/courses/{course['id']}/materials/{mat_id}",
        headers={**teacher["headers"], "X-Expected-Revision": "1"},
        files={"title": (None, "更新后标题")},
    )
    assert renamed.status_code == 200
    assert renamed.json()["title"] == "更新后标题"
    assert renamed.json()["revision"] == 2
    assert _chunk_count(mat_id) == 1

    # Simulated failure during chunk insert rolls back file & chunk replacement
    original_insert = material_repo.insert_chunks

    def fail_insert(*_args, **_kwargs):
        raise RuntimeError("chunk insert failed")

    monkeypatch.setattr(material_repo, "insert_chunks", fail_insert)
    failed = client.patch(
        f"/api/v1/courses/{course['id']}/materials/{mat_id}",
        headers={**teacher["headers"], "X-Expected-Revision": "2"},
        files={"file": ("v2.txt", b"A" * 500, "text/plain")},
    )
    assert failed.status_code == 500
    monkeypatch.setattr(material_repo, "insert_chunks", original_insert)

    # Old file & chunk remain intact
    current = client.get(
        f"/api/v1/courses/{course['id']}/materials/{mat_id}",
        headers=teacher["headers"],
    ).json()
    assert current["revision"] == 2
    assert current["filename"] == "v1.txt"
    assert _chunk_count(mat_id) == 1
    assert (
        client.get(
            f"/api/v1/courses/{course['id']}/materials/{mat_id}/download",
            headers=teacher["headers"],
        ).content
        == b"version one text"
    )

    # Real replacement succeeds
    replaced = client.patch(
        f"/api/v1/courses/{course['id']}/materials/{mat_id}",
        headers={**teacher["headers"], "X-Expected-Revision": "2"},
        files={"file": ("v2.txt", b"A" * 500, "text/plain")},
    )
    assert replaced.status_code == 200
    assert replaced.json()["revision"] == 3
    assert replaced.json()["filename"] == "v2.txt"
    assert _chunk_count(mat_id) == 2

    # Delete material
    deleted = client.delete(
        f"/api/v1/courses/{course['id']}/materials/{mat_id}",
        headers={**teacher["headers"], "X-Expected-Revision": "3"},
    )
    assert deleted.status_code == 204
    assert _chunk_count(mat_id) == 0


def test_material_upload_errors_and_enrollment_change_at06(client, monkeypatch) -> None:
    teacher = register_ok(client, role="teacher")
    student = register_ok(client, role="student")
    course = create_course_ok(client, teacher["token"])

    assert (
        client.post(
            f"/api/v1/courses/{course['id']}/enrollment",
            headers=student["headers"],
        ).status_code
        == 201
    )

    # Unsupported extension -> 415
    assert (
        client.post(
            f"/api/v1/courses/{course['id']}/materials",
            headers=student["headers"],
            data={"title": "bad"},
            files={"file": ("bad.exe", b"mz", "application/octet-stream")},
        ).json()["error"]["code"]
        == "UNSUPPORTED_FILE_TYPE"
    )

    # Unknown form field -> 422
    assert (
        client.post(
            f"/api/v1/courses/{course['id']}/materials",
            headers=student["headers"],
            data={"title": "ok", "extra": "unknown"},
            files={"file": ("ok.txt", b"hello", "text/plain")},
        ).status_code
        == 422
    )

    # Oversized multipart (> 6 MiB) -> 413
    oversized = client.post(
        f"/api/v1/courses/{course['id']}/materials",
        headers=student["headers"],
        data={"title": "big"},
        files={"file": ("big.txt", b"a" * (6 * 1024 * 1024 + 1024), "text/plain")},
    )
    assert oversized.status_code == 413
    assert oversized.json()["error"]["code"] == "UPLOAD_TOO_LARGE"

    # Withdraw & re-enroll mid-upload -> 409 ENROLLMENT_CHANGED
    original_prepare = material_service.prepare_file

    def withdraw_and_reenroll(file_input):
        assert (
            client.delete(
                f"/api/v1/courses/{course['id']}/enrollment",
                headers=student["headers"],
            ).status_code
            == 204
        )
        assert (
            client.post(
                f"/api/v1/courses/{course['id']}/enrollment",
                headers=student["headers"],
            ).status_code
            == 201
        )
        return original_prepare(file_input)

    monkeypatch.setattr(material_service, "prepare_file", withdraw_and_reenroll)
    changed = client.post(
        f"/api/v1/courses/{course['id']}/materials",
        headers=student["headers"],
        data={"title": "并发退重选"},
        files={"file": ("note.txt", b"hello", "text/plain")},
    )
    assert changed.status_code == 409
    assert changed.json()["error"]["code"] == "ENROLLMENT_CHANGED"
    monkeypatch.setattr(material_service, "prepare_file", original_prepare)

    # Upload a note, then withdraw -> course delete blocked by retained private note
    uploaded = client.post(
        f"/api/v1/courses/{course['id']}/materials",
        headers=student["headers"],
        data={"title": "保留笔记"},
        files={"file": ("keep.txt", b"keep me", "text/plain")},
    )
    assert uploaded.status_code == 201
    assert (
        client.delete(
            f"/api/v1/courses/{course['id']}/enrollment",
            headers=student["headers"],
        ).status_code
        == 204
    )
    # Withdrawn student blocked from materials
    assert (
        client.get(
            f"/api/v1/courses/{course['id']}/materials",
            headers=student["headers"],
        ).json()["error"]["code"]
        == "NOT_ENROLLED"
    )
    # Course cannot be deleted while withdrawn student's note exists
    assert (
        client.delete(
            f"/api/v1/courses/{course['id']}",
            headers={**teacher["headers"], "X-Expected-Revision": "1"},
        ).json()["error"]["code"]
        == "COURSE_HAS_DEPENDENCIES"
    )


def test_upload_concurrency_limit_returns_429(client, monkeypatch) -> None:
    teacher = register_ok(client, role="teacher")
    course = create_course_ok(client, teacher["token"])

    entered = threading.Event()
    release = threading.Event()
    original_prepare = material_service.prepare_file

    def blocking_prepare(file_input):
        entered.set()
        release.wait(timeout=5)
        return original_prepare(file_input)

    monkeypatch.setattr(material_service, "prepare_file", blocking_prepare)
    results: list[int] = []

    def upload_first():
        res = client.post(
            f"/api/v1/courses/{course['id']}/materials",
            headers=teacher["headers"],
            data={"title": "first"},
            files={"file": ("first.txt", b"first", "text/plain")},
        )
        results.append(res.status_code)

    thread = threading.Thread(target=upload_first)
    thread.start()
    assert entered.wait(timeout=5)

    try:
        second = client.post(
            f"/api/v1/courses/{course['id']}/materials",
            headers=teacher["headers"],
            data={"title": "second"},
            files={"file": ("second.txt", b"second", "text/plain")},
        )
        assert second.status_code == 429
        assert second.json()["error"]["code"] == "RATE_LIMITED"
        assert int(second.headers["Retry-After"]) >= 1
    finally:
        release.set()
        thread.join(timeout=5)

    assert results == [201]
    assert isinstance(AppError(429, "RATE_LIMITED", "x"), AppError)
