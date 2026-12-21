"""Exercise queue boundaries deterministically with a paused synthetic parser."""

import base64
import json
from pathlib import Path
from threading import Event

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event

from backend import ingest
from backend.db import database
from backend.main import API, create
from tests.test_base import URL
from tests.test_decode import fixture
from tests.test_flow import wait
from tests.test_layouts import proposed
from tests.test_validation import SAMPLE


@pytest.mark.parametrize("with_policy", [False, True])
def test_full_history_and_matches(tmp_path: Path, with_policy: bool) -> None:
    app = create(tmp_path, 8181, "bench")
    with TestClient(app, base_url=URL, headers={"origin": URL}) as client:
        client.headers["X-CSRF-Token"] = client.post(
            API + "/session", json={"token": "bench"}
        ).json()["csrf"]
        fields = proposed(SAMPLE.splitlines())
        fields["number"]["corrected"] = "00042"
        fields["supplier"]["corrected"] = "Café Paper"
        fields["total"]["corrected"] = "₹1,121.00"
        with app.state.engine.begin() as db:
            for i in range(50):
                key = f"inv{i:02d}"
                db.exec_driver_sql(
                    """INSERT INTO document(id,created,kind,digest,mime,state,job,request_key,revision)
                     VALUES(?,'2026-12-16','invoice',?,'application/pdf','review',?,?,1)""",
                    (key, key, key, key),
                )
                db.exec_driver_sql(
                    "INSERT INTO revision VALUES(?,1,?)", (key, json.dumps(fields))
                )
        draft = {
            "version": 0,
            "rules": [
                {
                    "id": "po",
                    "condition": "po",
                    "operator": "gt",
                    "threshold": "1121",
                    "message": "Check order",
                }
            ],
        }
        preview = client.post(API + "/policies/preview", json=draft).json()
        assert preview == {"checked": 50, "affected": []}
        if with_policy:
            assert client.put(API + "/policies", json=draft).status_code == 200
        queries = []

        @event.listens_for(app.state.engine, "before_cursor_execute")
        def count(*args: object) -> None:
            queries.append(1)

        path = API + "/documents"
        validate = path + "/inv00/validate"
        payload = {"revision": 1, "profileVersion": "INR-1"}
        result = client.post(validate, json=payload).json()
        assert len(queries) <= 6
        assert sum(c["label"] == "Strong match" for c in result["checks"]) == 49
        queries.clear()
        history = client.get(path).json()["items"]
        assert len(queries) <= 2
        assert len(history) == 50
        assert history[-1]["status"] == result["status"]
        assert history[-1]["number"] == "00042"
        assert history[-1]["supplier"] == "Café Paper"
        assert history[-1]["total"] == "₹1,121.00"
        assert (
            client.patch(
                API + "/matches/inv01",
                headers={"If-Match": "1"},
                json={
                    "document": "inv00",
                    "candidateRevision": 1,
                    "decision": "distinct",
                    "reason": "Second order",
                },
            ).status_code
            == 200
        )

        def match_status() -> str:
            checks = client.post(validate, json=payload).json()["checks"]
            return str(
                next(c["status"] for c in checks if c.get("candidate") == "inv01")
            )

        assert match_status() == "passed"
        assert (
            client.patch(
                path + "/inv01",
                json={"revision": 1, "changes": {"supplier": "Revised"}},
            ).status_code
            == 200
        )
        assert match_status() == "review"


@pytest.mark.parametrize("action", ["cancel", "close", "shutdown"])
def test_full_queue(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, action: str
) -> None:
    started, stopped = Event(), Event()
    calls = []

    def pause(data: bytes, *, cancel: Event) -> bytes:
        calls.append(len(data))
        started.set()
        if cancel.wait(5):
            stopped.set()
        raise InterruptedError

    monkeypatch.setattr(ingest, "run", pause)
    app = create(tmp_path, 8181, "bench", True, password="synthetic-test")
    app.state.verified = True
    with TestClient(app, base_url=URL, headers={"origin": URL}) as client:
        client.headers["X-CSRF-Token"] = client.post(
            API + "/session", json={"token": "bench"}
        ).json()["csrf"]
        jobs = [client.post(API + "/sample").json()["jobId"] for _ in range(5)]
        assert started.wait(2)
        assert client.post(API + "/sample").status_code == 429
        if action == "cancel":
            path = API + "/jobs/" + jobs[-1]
            assert client.post(path + "/cancel").status_code == 202
            assert client.get(path).json() == {
                "state": "failed",
                "error": "Cancelled.",
            }
            assert client.post(path + "/cancel").status_code == 409
            assert client.post(API + "/sample").status_code == 202
        if action != "shutdown":
            assert client.delete(API + "/session").status_code == 204
            assert stopped.wait(1)
    assert stopped.is_set()
    assert len(calls) == 1
    db = database(tmp_path / "store.sqlite", "synthetic-test")
    try:
        with db.begin() as conn:
            assert conn.exec_driver_sql("SELECT count(*) FROM asset").scalar_one() == 0
            assert (
                conn.exec_driver_sql(
                    "SELECT count(*) FROM document WHERE state != 'failed'"
                ).scalar_one()
                == 0
            )
    finally:
        db.dispose()


def test_temporary_storage_limit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    image = fixture("PNG")
    encoded = json.dumps(
        [{"lines": [], "image": base64.b64encode(image).decode(), "mixed": False}]
    ).encode()
    monkeypatch.setattr(ingest, "run", lambda data, cancel: encoded)
    data = fixture("PDF")
    monkeypatch.setattr(ingest, "SESSION_ASSET_LIMIT", len(image) + len(data))
    app = create(tmp_path, 8181, "bench")
    app.state.verified = True
    with TestClient(app, base_url=URL, headers={"origin": URL}) as client:
        client.headers["X-CSRF-Token"] = client.post(
            API + "/session", json={"token": "bench"}
        ).json()["csrf"]
        for state in ["review", "failed"]:
            result = client.post(
                API + "/documents",
                files={"file": ("test.pdf", data, "application/pdf")},
                data={"kind": "invoice"},
                headers={"Idempotency-Key": state},
            ).json()
            assert wait(client, result["jobId"]) == state
        with app.state.engine.begin() as conn:
            assert conn.exec_driver_sql("SELECT count(*) FROM asset").scalar_one() == 2
            assert (
                conn.exec_driver_sql("SELECT count(*) FROM revision").scalar_one() == 1
            )
