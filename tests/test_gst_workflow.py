"""Synthetic review workflow tests. Never use retained client data."""

import io
import sqlite3
import zipfile
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from backend import gst_workflow
from backend.gst_history import BASE, entries
from backend.main import API, create
from scripts.gst_benchmark import payload
from tests.test_base import URL
from tests.test_gst_history import EXAMPLE, SUPPLIER, record, workspace

AGING = API + "/reconcile/aging"
EDIT = {
    "version": 0,
    "reviewer": "Synthetic Reviewer",
    "status": "In review",
    "due": "",
    "note": "Checked reference 0012\nAwaiting confirmation",
}
TODAY = date.today()
PAST = (TODAY - timedelta(days=1)).isoformat()


def test_workflow_and_deadlines(tmp_path: Path) -> None:
    with workspace(tmp_path) as c:
        assert c.get(AGING).json()["items"] == []
        key = record(c, EXAMPLE)
        url = BASE + "/" + key
        before = c.get(url).json()
        queue = url + "/cases"
        cases = c.get(queue).json()
        assert len(cases["rows"]) == cases["summary"]["unassigned"] == 7
        assert c.get(AGING).json()["buckets"] == {"0–7": 7}
        case = queue + "/0"
        assert c.get(case).json() == []
        for pos in (7, -1, 999999):
            assert c.post(queue + "/" + str(pos), json=EDIT).status_code == 404
        assert c.post(case, json=EDIT).status_code == 201
        assert c.post(case, json=EDIT).status_code == 409
        waiting = {
            **EDIT,
            "version": 1,
            "reviewer": "Another reviewer",
            "status": "Waiting for vendor",
            "due": PAST,
            "note": "Requested a correction",
        }
        assert c.post(case, json=waiting).status_code == 201
        assert (
            c.post(queue + "/1", json={**EDIT, "due": TODAY.isoformat()}).status_code
            == 201
        )
        board = c.get(AGING).json()["items"][0]
        assert board["overdue"] == board["dueToday"] == 1 and board["unassigned"] == 5
        assert c.get(queue).json()["summary"] == board
        closed = {
            **EDIT,
            "version": 2,
            "status": "Resolved",
            "note": "Vendor corrected the reference from A to B",
        }
        assert c.post(case, json=closed).status_code == 201
        assert c.post(case, json={**EDIT, "version": 3}).status_code == 409
        board = c.get(AGING).json()["items"][0]
        assert (
            board["resolved"] == 1
            and board["overdue"] == 0
            and board["outstanding"] == 6
        )
        assert (
            c.post(
                case,
                json={
                    **EDIT,
                    "version": 3,
                    "status": "Open",
                    "reviewer": "",
                    "note": "Recheck after amendment",
                },
            ).status_code
            == 201
        )
        log = c.get(case).json()
        assert [e["version"] for e in log] == [1, 2, 3, 4]
        assert [e["note"] for e in log][:3] == [
            EDIT["note"],
            waiting["note"],
            closed["note"],
        ]
        assert c.get(queue).json()["rows"][0]["current"] == log[-1]
        assert c.get(url).json() == before
        assert c.delete(case).status_code == 405
        assert c.get(case).headers["cache-control"] == "no-store"
    with workspace(tmp_path) as c:
        assert c.get(queue).status_code == 404


def test_validation_and_boundaries(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with workspace(tmp_path) as c:
        case = BASE + "/" + record(c, EXAMPLE) + "/cases/0"
        for bad in (
            {"status": "Paid"},
            {"note": " "},
            {"note": "N" * 601},
            {"reviewer": "A\nB"},
            {"reviewer": ""},
            {"reviewer": "Y" * 81},
            {"due": "2026-02-29"},
            {"due": "20261201"},
            {"status": "Waiting for vendor"},
            {"status": "Resolved", "due": PAST},
            {"version": False},
            {"version": -1},
            {"amount": "1234"},
            {"created": "yesterday"},
        ):
            assert c.post(case, json={**EDIT, **bad}).status_code == 422
        assert c.get(case).json() == []
        assert (
            c.post(case, json=EDIT, headers={"X-CSRF-Token": "incorrect"}).status_code
            == 403
        )
        assert (
            c.post(
                case, json=EDIT, headers={"origin": "https://example.invalid"}
            ).status_code
            == 403
        )
        assert c.post(case, json=EDIT).status_code == 201
        monkeypatch.setattr(gst_workflow, "MAX_EVENTS", 1)
        assert c.post(case, json={**EDIT, "version": 1}).status_code == 409
        assert len(c.get(case).json()) == 1
    with TestClient(
        create(tmp_path, 8181, "test"), base_url=URL, headers={"origin": URL}
    ) as guest:
        for url in (AGING, case):
            assert guest.get(url).status_code == 401


def test_protected_and_separate(tmp_path: Path) -> None:
    with workspace(tmp_path, True) as c:
        url = BASE + "/" + record(c, EXAMPLE)
        second = BASE + "/" + record(c, EXAMPLE)
        archive = c.get(url + "?archive=true").content
        case = url + "/cases/0"
        assert c.post(case, json=EDIT).status_code == 201
        assert c.get(url + "?archive=true").content == archive
        assert c.get(second + "/cases/0").json() == []
        assert c.get(url + "/cases/1").json() == []
        for suffix in ("?excel=true", "?supplier=" + SUPPLIER):
            with zipfile.ZipFile(io.BytesIO(c.get(url + suffix).content)) as z:
                xml = b"".join(z.read(n) for n in z.namelist())
                assert (
                    b"Synthetic Reviewer" not in xml and b"Checked reference" not in xml
                )
    db = tmp_path / "store.sqlite"
    assert (
        b"Synthetic Reviewer" not in db.read_bytes()
        and b"Checked reference" not in db.read_bytes()
    )
    with workspace(tmp_path, True) as c:
        assert c.get(case).json()[0]["note"] == EDIT["note"]
    with sqlite3.connect(db) as conn:
        conn.execute("UPDATE gst_event SET position=1")
    conn.close()
    with workspace(tmp_path, True) as c:
        assert c.get(AGING).status_code == 500
        assert c.get(url + "/cases/1").status_code == 500
        assert c.get(url).status_code == 200


def test_age_boundaries(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    real = entries

    def past(c: Any) -> list[dict[str, Any]]:
        items = real(c)
        for days, item in zip([0, 7, 8, 30, 31, 60, 61, 800], items, strict=True):
            item["created"] = (
                datetime.now().astimezone() - timedelta(days=days)
            ).isoformat()
        return items

    with workspace(tmp_path) as c:
        for _ in range(8):
            record(c, EXAMPLE)
        monkeypatch.setattr(gst_workflow, "entries", past)
        assert c.get(AGING).json()["buckets"] == {
            "0–7": 14,
            "8–30": 14,
            "31–60": 14,
            "61+": 14,
        }


def test_large_worklist(tmp_path: Path) -> None:
    with workspace(tmp_path) as c:
        url = BASE + "/" + record(c, payload(25000)) + "/cases"
        assert c.post(url + "/12499", json=EDIT).status_code == 201
        cases = c.get(url).json()
        assert len(cases["rows"]) == 12500
        assert cases["rows"][-1]["current"]["version"] == 1
        assert c.get(AGING).json()["items"][0]["unassigned"] == 12499


def test_matching_rows_never_become_cases(tmp_path: Path) -> None:
    with workspace(tmp_path) as c:
        url = BASE + "/" + record(c, {**payload(2), "valueTolerance": "1"}) + "/cases"
        result = c.get(url).json()
        assert result["rows"] == [] and result["summary"]["outstanding"] == 0
        for i in range(2):
            assert c.post(url + "/" + str(i), json=EDIT).status_code == 404
        assert c.get(AGING).json()["items"][0]["outstanding"] == 0


def test_duplicate_references_have_distinct_histories(tmp_path: Path) -> None:
    data = payload(1)
    data["register"] += "\n" + data["register"].splitlines()[-1]
    with workspace(tmp_path) as c:
        path = BASE + "/" + record(c, data) + "/cases"
        rows = c.get(path).json()["rows"]
        assert len(rows) == 3 and all(r["finding"]["status"] == "Review" for r in rows)
        for position in range(3):
            assert (
                c.post(
                    path + "/" + str(position),
                    json={**EDIT, "note": "Reference " + str(position)},
                ).status_code
                == 201
            )
        assert [row["current"]["note"] for row in c.get(path).json()["rows"]] == [
            "Reference 0",
            "Reference 1",
            "Reference 2",
        ]
