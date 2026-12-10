from __future__ import annotations

import threading

import httpx
import pytest
from openai import APITimeoutError

from app.core.config import Settings, set_settings
from app.core.db import connection
from app.core.errors import AppError
from app.services import files, generation, questions
from app.services.types import GeneratedAnswer

from .helpers import create_course_ok, register_ok


class _FakeTokenizer:
    is_fast = False

    def encode(self, text: str, add_special_tokens: bool = False) -> list[int]:
        return [ord(ch) for ch in text]

    def decode(self, token_ids: list[int], skip_special_tokens: bool = True) -> str:
        return "".join(chr(code) for code in token_ids)


@pytest.fixture(autouse=True)
def mock_embeddings(monkeypatch):
    def fake_embed(texts):
        return [[1.0] + [0.0] * 511 for _ in texts]

    monkeypatch.setattr(files, "get_tokenizer", lambda: _FakeTokenizer())
    monkeypatch.setattr(files, "embed_texts", fake_embed)
    monkeypatch.setattr(questions, "embed_texts", fake_embed)


def _qa_log_count() -> int:
    with connection() as conn, conn.cursor() as cursor:
        cursor.execute("SELECT COUNT(*) AS total FROM qa_logs")
        row = cursor.fetchone()
    return int(row["total"]) if row else 0


def test_rag_isolation_citations_and_no_context_at08(client, monkeypatch) -> None:
    teacher = register_ok(client, role="teacher")
    student1 = register_ok(client, role="student")
    student2 = register_ok(client, role="student")
    course = create_course_ok(client, teacher["token"], title="数据库系统")
    empty_course = create_course_ok(client, teacher["token"], title="空课程")

    for stu in (student1, student2):
        assert (
            client.post(
                f"/api/v1/courses/{course['id']}/enrollment",
                headers=stu["headers"],
            ).status_code
            == 201
        )
    assert (
        client.post(
            f"/api/v1/courses/{empty_course['id']}/enrollment",
            headers=student1["headers"],
        ).status_code
        == 201
    )

    # Zero candidates -> no_context without calling LLM
    llm_called = False

    def fail_if_called(*_args, **_kwargs):
        nonlocal llm_called
        llm_called = True
        raise AssertionError("LLM should not be called when there are no candidates")

    monkeypatch.setattr(questions, "generate_answer", fail_if_called)
    no_ctx = client.post(
        f"/api/v1/courses/{empty_course['id']}/questions",
        headers=student1["headers"],
        json={"question": "这门课讲什么？"},
    )
    assert no_ctx.status_code == 201, no_ctx.text
    assert llm_called is False
    body = no_ctx.json()
    assert body["status"] == "no_context"
    assert body["answer"] == "当前课程暂无可用的学习资料。"
    assert body["model"] is None
    assert body["citations"] == []

    # Upload teacher material + two students' private notes with distinct sentinels
    pub_mat = client.post(
        f"/api/v1/courses/{course['id']}/materials",
        headers=teacher["headers"],
        data={"title": "范式课件"},
        files={"file": ("slides.txt", b"TEACHER_SENTINEL BCNF", "text/plain")},
    ).json()
    s1_note = client.post(
        f"/api/v1/courses/{course['id']}/materials",
        headers=student1["headers"],
        data={"title": "学生1笔记"},
        files={"file": ("s1.txt", b"STUDENT1_SENTINEL 3NF", "text/plain")},
    ).json()
    client.post(
        f"/api/v1/courses/{course['id']}/materials",
        headers=student2["headers"],
        data={"title": "学生2私密笔记"},
        files={"file": ("s2.txt", b"STUDENT2_SENTINEL SECRET", "text/plain")},
    )

    captured_texts: list[str] = []

    def fake_generate(question: str, sources):
        captured_texts.extend(item.text for item in sources)
        return GeneratedAnswer(
            answer="结合课件 [1] 与个人笔记 [2] 解答。",
            model="deepseek-flash",
            cited_numbers=[1, 2],
        )

    monkeypatch.setattr(questions, "generate_answer", fake_generate)

    asked = client.post(
        f"/api/v1/courses/{course['id']}/questions",
        headers=student1["headers"],
        json={"question": "解释 BCNF 与 3NF"},
    )
    assert asked.status_code == 201, asked.text
    qa = asked.json()
    assert asked.headers["Location"] == f"/api/v1/courses/{course['id']}/questions/{qa['id']}"
    assert qa["status"] == "answered"
    assert qa["model"] == "deepseek-flash"
    assert all("STUDENT2_SENTINEL" not in text for text in captured_texts)
    assert any("TEACHER_SENTINEL" in text for text in captured_texts)
    assert any("STUDENT1_SENTINEL" in text for text in captured_texts)
    assert [c["n"] for c in qa["citations"]] == [1, 2]
    assert {c["material_id"] for c in qa["citations"]} == {pub_mat["id"], s1_note["id"]}

    # Verify citations are accessible via material detail API and question history
    for cit in qa["citations"]:
        assert (
            client.get(
                f"/api/v1/courses/{course['id']}/materials/{cit['material_id']}",
                headers=student1["headers"],
            ).status_code
            == 200
        )

    listed = client.get(
        f"/api/v1/courses/{course['id']}/questions",
        headers=student1["headers"],
    )
    assert listed.status_code == 200
    assert listed.json()["total"] == 1
    assert listed.json()["items"][0]["id"] == qa["id"]

    # Teacher cannot access QA endpoints
    assert (
        client.post(
            f"/api/v1/courses/{course['id']}/questions",
            headers=teacher["headers"],
            json={"question": "test"},
        ).json()["error"]["code"]
        == "FORBIDDEN"
    )


def test_withdraw_reenroll_history_isolation_at09(client, monkeypatch) -> None:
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
    note = client.post(
        f"/api/v1/courses/{course['id']}/materials",
        headers=student["headers"],
        data={"title": "我的笔记"},
        files={"file": ("note.txt", b"my retained note", "text/plain")},
    ).json()

    monkeypatch.setattr(
        questions,
        "generate_answer",
        lambda q, s: GeneratedAnswer(
            answer="根据笔记 [1]。", model="deepseek-flash", cited_numbers=[1]
        ),
    )
    qa = client.post(
        f"/api/v1/courses/{course['id']}/questions",
        headers=student["headers"],
        json={"question": "复习笔记"},
    ).json()

    # Withdraw
    assert (
        client.delete(
            f"/api/v1/courses/{course['id']}/enrollment",
            headers=student["headers"],
        ).status_code
        == 204
    )
    assert (
        client.get(
            f"/api/v1/courses/{course['id']}/questions",
            headers=student["headers"],
        ).json()["error"]["code"]
        == "NOT_ENROLLED"
    )
    assert (
        client.get(
            f"/api/v1/courses/{course['id']}/questions/{qa['id']}",
            headers=student["headers"],
        ).json()["error"]["code"]
        == "NOT_ENROLLED"
    )

    # Re-enroll -> old note accessible, old QA history gone (404 QA_NOT_FOUND)
    assert (
        client.post(
            f"/api/v1/courses/{course['id']}/enrollment",
            headers=student["headers"],
        ).status_code
        == 201
    )
    assert (
        client.get(
            f"/api/v1/courses/{course['id']}/materials/{note['id']}",
            headers=student["headers"],
        ).status_code
        == 200
    )
    assert (
        client.get(
            f"/api/v1/courses/{course['id']}/questions",
            headers=student["headers"],
        ).json()["total"]
        == 0
    )
    assert (
        client.get(
            f"/api/v1/courses/{course['id']}/questions/{qa['id']}",
            headers=student["headers"],
        ).json()["error"]["code"]
        == "QA_NOT_FOUND"
    )


def test_context_changed_during_generation_and_after_delete_at10_at11(
    client, monkeypatch
) -> None:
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
    mat1 = client.post(
        f"/api/v1/courses/{course['id']}/materials",
        headers=teacher["headers"],
        data={"title": "资料1"},
        files={"file": ("m1.txt", b"first material", "text/plain")},
    ).json()
    mat2 = client.post(
        f"/api/v1/courses/{course['id']}/materials",
        headers=teacher["headers"],
        data={"title": "资料2"},
        files={"file": ("m2.txt", b"second material", "text/plain")},
    ).json()

    # AT-10a: withdraw and immediately re-enroll while LLM is generating -> 409 QA_CONTEXT_CHANGED
    def mutate_enrollment(_q, _s):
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
        return GeneratedAnswer(
            answer="引用 [1]。", model="deepseek-flash", cited_numbers=[1]
        )

    monkeypatch.setattr(questions, "generate_answer", mutate_enrollment)
    before_logs = _qa_log_count()
    res_enroll = client.post(
        f"/api/v1/courses/{course['id']}/questions",
        headers=student["headers"],
        json={"question": "并发退课重选"},
    )
    assert res_enroll.status_code == 409
    assert res_enroll.json()["error"]["code"] == "QA_CONTEXT_CHANGED"
    assert _qa_log_count() == before_logs

    # AT-10b: teacher updates material title (revision increments) during LLM call -> 409
    def mutate_material(_q, _s):
        assert (
            client.patch(
                f"/api/v1/courses/{course['id']}/materials/{mat1['id']}",
                headers={**teacher["headers"], "X-Expected-Revision": "1"},
                files={"title": (None, "资料1已修订")},
            ).status_code
            == 200
        )
        return GeneratedAnswer(
            answer="引用 [1]。", model="deepseek-flash", cited_numbers=[1]
        )

    monkeypatch.setattr(questions, "generate_answer", mutate_material)
    res_mod = client.post(
        f"/api/v1/courses/{course['id']}/questions",
        headers=student["headers"],
        json={"question": "资料修改竞态"},
    )
    assert res_mod.status_code == 409
    assert res_mod.json()["error"]["code"] == "QA_CONTEXT_CHANGED"
    assert _qa_log_count() == before_logs

    # AT-11: ask citing ONLY [1], while [2] (mat2) is also in context_sources, then delete mat2
    monkeypatch.setattr(
        questions,
        "generate_answer",
        lambda q, s: GeneratedAnswer(
            answer="仅引用第一份资料 [1]。", model="deepseek-flash", cited_numbers=[1]
        ),
    )
    created = client.post(
        f"/api/v1/courses/{course['id']}/questions",
        headers=student["headers"],
        json={"question": "查询资料1"},
    )
    assert created.status_code == 201
    qa_id = created.json()["id"]

    # Delete mat2 (which was NOT explicitly cited in answer, only in context_sources)
    assert (
        client.delete(
            f"/api/v1/courses/{course['id']}/materials/{mat2['id']}",
            headers={**teacher["headers"], "X-Expected-Revision": "1"},
        ).status_code
        == 204
    )
    detail = client.get(
        f"/api/v1/courses/{course['id']}/questions/{qa_id}",
        headers=student["headers"],
    )
    assert detail.status_code == 409
    assert detail.json()["error"]["code"] == "QA_CONTEXT_CHANGED"


def test_llm_errors_and_concurrency_limit_at12(client, monkeypatch) -> None:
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
    client.post(
        f"/api/v1/courses/{course['id']}/materials",
        headers=teacher["headers"],
        data={"title": "资料"},
        files={"file": ("doc.txt", b"course content", "text/plain")},
    )

    # 1. Missing API key -> 503 LLM_UNAVAILABLE
    orig_settings = client.app.state.settings
    set_settings(
        Settings(
            app_env="test",
            jwt_secret=orig_settings.jwt_secret,
            teacher_invite_code=orig_settings.teacher_invite_code,
            seekdb_path=orig_settings.seekdb_path,
            seekdb_database=orig_settings.seekdb_database,
            deepseek_api_key=None,
        )
    )
    try:
        res = client.post(
            f"/api/v1/courses/{course['id']}/questions",
            headers=student["headers"],
            json={"question": "无密钥"},
        )
        assert res.status_code == 503
        assert res.json()["error"]["code"] == "LLM_UNAVAILABLE"
    finally:
        set_settings(orig_settings)

    # 2. Invalid LLM responses -> 502 LLM_BAD_RESPONSE
    for bad_payload in [
        "not json",
        '{"answer": "缺少引用编号"}',
        '{"answer": "引用越界 [9]"}',
    ]:
        with pytest.raises(AppError) as exc_info:
            generation._parse_model_payload(bad_payload, 1)
        assert exc_info.value.status_code == 502
        assert exc_info.value.code == "LLM_BAD_RESPONSE"

    # 3. Timeout via OpenAI client -> 504 LLM_TIMEOUT, and normal course API stays available
    class _TimeoutCompletions:
        def create(self, **_kwargs):
            raise APITimeoutError(request=httpx.Request("POST", "https://api.deepseek.com"))

    class _TimeoutChat:
        completions = _TimeoutCompletions()

    class _TimeoutOpenAI:
        def __init__(self, **_kwargs):
            self.chat = _TimeoutChat()

    set_settings(
        Settings(
            app_env="test",
            jwt_secret=orig_settings.jwt_secret,
            teacher_invite_code=orig_settings.teacher_invite_code,
            seekdb_path=orig_settings.seekdb_path,
            seekdb_database=orig_settings.seekdb_database,
            deepseek_api_key="test-key",
        )
    )
    monkeypatch.setattr(generation, "OpenAI", _TimeoutOpenAI)
    try:
        before_logs = _qa_log_count()
        timeout_res = client.post(
            f"/api/v1/courses/{course['id']}/questions",
            headers=student["headers"],
            json={"question": "模拟超时"},
        )
        assert timeout_res.status_code == 504
        assert timeout_res.json()["error"]["code"] == "LLM_TIMEOUT"
        assert _qa_log_count() == before_logs
        assert client.get("/api/v1/courses", headers=student["headers"]).status_code == 200
    finally:
        set_settings(orig_settings)

    # 4. QA concurrency limit (per-account max 1) -> 429 RATE_LIMITED
    entered = threading.Event()
    release = threading.Event()

    def slow_generate(_q, _s):
        entered.set()
        release.wait(timeout=5)
        return GeneratedAnswer(
            answer="回答 [1]。", model="deepseek-flash", cited_numbers=[1]
        )

    monkeypatch.setattr(questions, "generate_answer", slow_generate)
    results: list[int] = []

    def first_ask():
        r = client.post(
            f"/api/v1/courses/{course['id']}/questions",
            headers=student["headers"],
            json={"question": "并发1"},
        )
        results.append(r.status_code)

    t = threading.Thread(target=first_ask)
    t.start()
    assert entered.wait(timeout=5)
    try:
        second = client.post(
            f"/api/v1/courses/{course['id']}/questions",
            headers=student["headers"],
            json={"question": "并发2"},
        )
        assert second.status_code == 429
        assert second.json()["error"]["code"] == "RATE_LIMITED"
        assert int(second.headers["Retry-After"]) >= 1
    finally:
        release.set()
        t.join(timeout=5)
    assert results == [201]
