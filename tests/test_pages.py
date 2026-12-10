from __future__ import annotations

import pytest


@pytest.mark.parametrize(
    ("path", "marker"),
    [
        ("/", 'id="login-form"'),
        ("/courses", 'id="course-list"'),
        ("/my-courses", 'id="enrollment-list"'),
        ("/courses/1", 'id="course-view"'),
    ],
)
def test_pages_are_served(client, path: str, marker: str) -> None:
    response = client.get(path)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert marker in response.text


def test_static_assets_are_served(client) -> None:
    script = client.get("/static/common.js")
    assert script.status_code == 200
    assert "apiFetch" in script.text

    stylesheet = client.get("/static/app.css")
    assert stylesheet.status_code == 200
    assert stylesheet.headers["content-type"].startswith("text/css")
    assert len(stylesheet.content) > 1000
