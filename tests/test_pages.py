from __future__ import annotations

import pytest


@pytest.mark.parametrize(
    ("path", "marker"),
    [
        ("/", 'id="login-form"'),
        ("/courses", 'id="course-list"'),
        ("/my-courses", 'id="enrollment-list"'),
        ("/courses/1", 'id="course-view"'),
        ("/courses/1/materials", 'id="material-list"'),
        ("/courses/1/questions", 'id="qa-workspace"'),
    ],
)
def test_pages_are_served(client, path: str, marker: str) -> None:
    response = client.get(path)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert marker in response.text


def test_static_assets_are_served(client) -> None:
    for path, marker in [
        ("/static/common.js", "apiFetch"),
        ("/static/materials.js", "downloadWithAuth"),
        ("/static/questions.js", "openQuestionDetail"),
    ]:
        script = client.get(path)
        assert script.status_code == 200
        assert marker in script.text

    stylesheet = client.get("/static/app.css")
    assert stylesheet.status_code == 200
    assert stylesheet.headers["content-type"].startswith("text/css")
    assert len(stylesheet.content) > 1000
