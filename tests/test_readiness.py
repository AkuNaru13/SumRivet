"""Local readiness checks. All retained workspaces here are synthetic and disposable."""

import shutil
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import event

from backend import main
from backend.gst_executive import SLA
from backend.gst_history import BASE
from backend.main import API
from tests.test_base import URL
from tests.test_gst_executive import HOURS
from tests.test_gst_history import EXAMPLE, record, workspace
from tests.test_gst_workflow import EDIT


def test_launch_and_idle_expiry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = 100.0
    monkeypatch.setattr(main, "time", SimpleNamespace(monotonic=lambda: now))
    app = main.create(tmp_path, 8181, "once")
    with TestClient(app, base_url=URL, headers={"origin": URL}) as client:
        now += 121
        assert app.state.expires()
        assert client.post(API + "/session", json={"token": "once"}).status_code == 401
    with workspace(tmp_path) as client:
        now += 1799
        assert client.get(BASE).status_code == 200
        now += 1801
        assert cast(FastAPI, client.app).state.expires()
        assert client.get(BASE).status_code == 401
        assert client.post(SLA, json={"version": 0, "hours": HOURS}).status_code == 401


def test_failed_write_rolls_back_and_redacts(tmp_path: Path) -> None:
    app = main.create(tmp_path, 8181, "once")
    marker = "synthetic private diagnostic"

    injected = False

    def interrupted(conn: Any, cursor: Any, sql: str, *args: Any) -> None:
        nonlocal injected
        if sql.startswith("UPDATE settings"):
            injected = True
            raise RuntimeError(marker)

    event.listen(app.state.engine, "after_cursor_execute", interrupted)
    with TestClient(app, base_url=URL, headers={"origin": URL}) as client:
        client.headers["X-CSRF-Token"] = client.post(
            API + "/session", json={"token": "once"}
        ).json()["csrf"]
        before = client.get(API + "/settings").json()
        assert before["tolerance"] != "0.75"
        response = client.put(API + "/settings", json={"tolerance": "0.75"})
        assert injected
        assert response.status_code == 500
        assert response.json()["code"] == "internal" and response.json()["requestId"]
        assert marker not in response.text
        assert client.get(API + "/settings").json() == before


def test_closed_copy_recovers_cases_and_targets(tmp_path: Path) -> None:
    source = tmp_path / "original"
    copy = tmp_path / "restored"
    with workspace(source, True) as client:
        key = record(client, EXAMPLE)
        detail = BASE + "/" + key
        case = detail + "/cases/0"
        assert client.post(case, json=EDIT).status_code == 201
        assert client.post(SLA, json={"version": 0, "hours": HOURS}).status_code == 201
        expected = {}
        for path in (detail, case, SLA):
            res = client.get(path)
            assert res.status_code == 200
            expected[path] = res.json()
    original = source / "store.sqlite"
    fingerprint = sha256(original.read_bytes()).digest()
    copy.mkdir()
    shutil.copyfile(original, copy / "store.sqlite")
    with workspace(copy, True) as restored:
        with cast(FastAPI, restored.app).state.engine.begin() as db:
            assert db.exec_driver_sql("PRAGMA integrity_check").scalar_one() == "ok"
            assert not db.exec_driver_sql("PRAGMA foreign_key_check").all()
        for path, data in expected.items():
            assert restored.get(path).json() == data
        assert (
            restored.post(
                case, json={**EDIT, "version": 1, "note": "Copy only"}
            ).status_code
            == 201
        )
    assert sha256(original.read_bytes()).digest() == fingerprint
