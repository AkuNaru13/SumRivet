"""Synthetic session controls and diagnostic privacy."""

from pathlib import Path
from typing import cast

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import event

from backend.main import API, BUDGETS, Operations, create
from tests.test_base import URL
from tests.test_gst_history import workspace

OPS = API + "/operations"


@pytest.mark.parametrize("name", list(BUDGETS))
def test_windows(name: str) -> None:
    tracker = Operations()
    for _ in range(BUDGETS[name]):
        assert tracker.admit(name, 10) is None
    for at, delay in [(10, 60), (69.9, 1)]:
        result = tracker.admit(name, at)
        assert (
            result
            and result.status_code == 429
            and result.headers["Retry-After"] == str(delay)
        )
    assert tracker.admit(name, 70) is None
    assert len(tracker.windows[name]) == 1


def test_access_and_independent_limits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for bucket in BUDGETS:
        monkeypatch.setitem(BUDGETS, bucket, 1)
    app = create(tmp_path, 8181, "once")
    with TestClient(app, base_url=URL, headers={"origin": URL}) as client:
        assert client.get(OPS).status_code == 401
        assert client.get(OPS).status_code == 429
        assert client.get(API + "/health").status_code == 200
        assert client.get(API + "/health").status_code == 429
        login = client.post(API + "/session", json={"token": "once"})
        client.headers["X-CSRF-Token"] = login.json()["csrf"]
        assert client.post(API + "/session", json={"token": "once"}).status_code == 429
        for path in (OPS, API + "/reconcile/aging"):
            assert client.get(path).status_code == 200
            limit = client.get(path)
            assert limit.status_code == 429 and limit.json()["code"] == "rate"
            assert limit.headers["x-request-id"] == limit.json()["requestId"]
            assert limit.headers["cache-control"] == "no-store"
            assert 0 < int(limit.headers["Retry-After"]) <= 60
        assert (
            client.put(API + "/settings", json={"tolerance": "0.10"}).status_code == 200
        )
        assert (
            client.put(API + "/settings", json={"tolerance": "0.20"}).status_code == 429
        )
        assert client.delete(API + "/session").status_code == 204


def test_redaction_and_capacity(tmp_path: Path) -> None:
    with workspace(tmp_path) as client:
        original = cast(FastAPI, client.app)
        assert client.get(OPS).json()["status"] == "attention"
        original.state.verified = True
        for _ in range(202):
            assert client.get(API + "/settings").status_code == 200
        private = "SYNTHETIC-PRIVATE-MARKER"
        client.headers["X-Request-ID"] = private
        response = client.get(API + "/documents/" + private + "?query=" + private)
        assert response.status_code == 404
        assert (
            client.put(API + "/settings", json={"tolerance": private}).status_code
            == 422
        )
        sample = client.get(OPS)
        assert (
            sample.status_code == 200 and sample.headers["cache-control"] == "no-store"
        )
        for secret in (
            private,
            client.headers["X-CSRF-Token"],
            *client.cookies.values(),
        ):
            assert secret not in sample.text
        data = sample.json()
        assert (
            data["status"] == "ready" and data["database"] and data["activeJobs"] == 0
        )
        assert len(data["recent"]) == 200 and data["requests"] > 200
        assert data["recent"][1]["id"] == response.json()["requestId"]
        assert data["recent"][1]["route"].startswith(API + "/documents/{")
        assert data["recent"][0]["status"] == 422 and data["p95Ms"] >= 0


def test_probe_failure_is_private(tmp_path: Path) -> None:
    with workspace(tmp_path) as client:
        app = cast(FastAPI, client.app)

        def offline(*args: object) -> None:
            raise RuntimeError("SYNTHETIC-FAULT")

        event.listen(app.state.engine, "before_cursor_execute", offline)
        sample = client.get(OPS)
        assert sample.json()["status"] == "attention" and not sample.json()["database"]
        assert "SYNTHETIC-FAULT" not in sample.text
        assert client.get(API + "/settings").status_code == 500
        assert client.get(OPS).json()["errors"] == 1
