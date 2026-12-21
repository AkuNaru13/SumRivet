"""Synthetic M22 calendar, batch integrity and management export tests."""

import io
import sqlite3
import xml.etree.ElementTree as ET
import zipfile
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, cast

from backend.db import database
from backend.gst_history import BASE, append
from backend.gst_management import management
from backend.gst_workflow import Event, Status
from backend.main import API
from backend.reconciliation import Reconcile, reconcile
from scripts.gst_benchmark import payload
from tests.test_gst_history import EXAMPLE, SUPPLIER, record, workspace
from tests.test_gst_workflow import EDIT


def test_month_end_rollover_and_cycles() -> None:
    engine = database(None)
    key = "a" * 32
    result = reconcile(Reconcile.model_validate(EXAMPLE))
    saved = datetime(2025, 12, 31, 18).astimezone()
    try:
        with engine.begin() as c:
            append(
                c, {"id": key, "created": saved.isoformat(), "result": result}, False
            )
            c.exec_driver_sql(
                "CREATE TABLE gst_event(snapshot TEXT,position INTEGER,version INTEGER,payload BLOB)"
            )
            for i, (elapsed, status, name) in enumerate(
                [
                    (1, "In review", "One"),
                    (2, "Resolved", "One"),
                    (7, "Open", "Two"),
                    (11, "Resolved", "Two"),
                    (12, "Open", "One"),
                    (24, "Resolved", "One"),
                    (800, "Open", "Three"),
                ],
                1,
            ):
                ev = Event(
                    version=i,
                    reviewer=name,
                    note="Synthetic",
                    status=cast(Status, status),
                    due="",
                    created=(saved + timedelta(hours=elapsed)).isoformat(),
                )
                c.exec_driver_sql(
                    "INSERT INTO gst_event VALUES(?,0,?,?)",
                    (key, i, ev.model_dump_json()),
                )
            today = date(2026, 2, 15)
            dec = management(c, date(2025, 12, 1), today)
            assert (
                dec["opening"],
                dec["saved"],
                dec["closures"],
                dec["outstanding"],
            ) == (0, 7, 1, 6)
            assert dec["meanHours"] == "2.00"
            jan = management(c, date(2026, 1, 1), today)
            assert (
                jan["opening"],
                jan["reopened"],
                jan["closures"],
                jan["outstanding"],
            ) == (6, 2, 2, 6)
            assert jan["medianHours"] == jan["meanHours"] == "8.00"
            assert {r["reviewer"]: r["meanHours"] for r in jan["reviewers"]} == {
                "": None,
                "Two": "4.00",
                "One": "12.00",
            }
            feb = management(c, date(2026, 2, 1), today)
            assert feb["through"] == "2026-02-15" and feb["outstanding"] == 7
            assert feb["closures"] == 0 and feb["medianHours"] is None
            assert management(c, date(2024, 2, 1), today)["through"] == "2024-02-29"
    finally:
        engine.dispose()


MONTH = date.today().isoformat()[:7]
REPORT = API + "/reconcile/management?month=" + MONTH


def selection(*positions: int, version: int = 0, **patch: Any) -> dict[str, Any]:
    return {
        "targets": [{"position": i, "version": version} for i in positions],
        "note": "Private action note",
        **patch,
    }


def test_atomic_assignment_and_resolution(tmp_path: Path) -> None:
    with workspace(tmp_path) as c:
        url = BASE + "/" + record(c, EXAMPLE) + "/cases"
        bulk = url + "/bulk"
        batch = selection(
            0,
            1,
            2,
            reviewer="Sana",
            priority="Urgent",
            status="Waiting for vendor",
            due="2020-01-02",
        )
        response = c.post(bulk, json=batch)
        assert response.status_code == 201
        result = response.json()
        assert result["updated"] == 3
        for i in range(3):
            event = c.get(url + "/" + str(i)).json()[0]
            assert (
                event["batch"] == result["batch"]
                and event["workflow"] == "GST-review-2"
            )
            assert event["priority"] == "Urgent" and event["reviewer"] == "Sana"
        assert c.post(bulk, json=selection(3, 0, priority="Low")).status_code == 409
        assert c.post(bulk, json=selection(3, 7, reviewer="Sana")).status_code == 404
        assert c.get(url + "/3").json() == []
        assert (
            c.post(bulk, json=selection(0, 1, version=1, reviewer="Lee")).status_code
            == 201
        )
        changed = c.get(url + "/1").json()[-1]
        assert changed["priority"] == "Urgent" and changed["due"] == "2020-01-02"
        assert (
            c.post(bulk, json=selection(0, 1, version=2, status="Resolved")).status_code
            == 201
        )
        assert c.get(url + "/1").json()[-1]["due"] == ""
        assert (
            c.post(bulk, json=selection(0, 1, version=3, priority="Low")).status_code
            == 409
        )
        assert (
            c.post(
                bulk,
                json=selection(
                    0, 1, version=3, status="Open", reviewer="", priority="Low"
                ),
            ).status_code
            == 201
        )
        assert (
            c.post(url + "/1", json={**EDIT, "version": 4}).json()["priority"] == "Low"
        )
        assert len(c.get(url + "/1").json()) == 5


def test_invalid_selection_and_auth(tmp_path: Path) -> None:
    with workspace(tmp_path) as c:
        path = BASE + "/" + record(c, EXAMPLE) + "/cases/bulk"
        good = selection(0, reviewer="N")
        for bad in (
            selection(),
            selection(0),
            selection(0, 0, priority="High"),
            selection(-1, reviewer="N"),
            selection(1, priority="Severe"),
            selection(0, reviewer="A", note=" "),
            selection(0, due="2026-02-29"),
            selection(0, status="Waiting for vendor", reviewer="A"),
            selection(0, status="Resolved"),
            selection(0, amount="12"),
            selection(0, version=True, priority="High"),
            selection(*range(501), reviewer="A"),
        ):
            assert c.post(path, json=bad).status_code == 422
        assert (
            c.post(path, json=good, headers={"X-CSRF-Token": "invalid"}).status_code
            == 403
        )
        assert (
            c.post(
                path, json=good, headers={"Origin": "https://example.invalid"}
            ).status_code
            == 403
        )
        assert c.get(path.removesuffix("bulk") + "0").json() == []
        for month in ("2026-13", "2000-1", "9999-01", "bogus"):
            assert (
                c.get(API + "/reconcile/management?month=" + month).status_code == 422
            )
        c.delete(API + "/session")
        assert c.get(REPORT).status_code == 401


def test_bulk_limit_and_privacy(tmp_path: Path) -> None:
    with workspace(tmp_path, True) as c:
        key = record(c, payload(1000))
        path = BASE + "/" + key + "/cases"
        response = c.post(
            path + "/bulk",
            json=selection(
                *range(500),
                priority="High",
                reviewer="=Synthetic()",
                status="In review",
                due="2018-01-01",
            ),
        )
        assert response.status_code == 201 and response.json()["updated"] == 500
        assert c.get(path + "/499").json()[0]["priority"] == "High"
    db = tmp_path / "store.sqlite"
    for value in (b"=Synthetic()", b"Private action note"):
        assert value not in db.read_bytes()
    with workspace(tmp_path, True) as c:
        data = c.get(REPORT).json()
        assert (
            data["saved"]
            == data["outstanding"]
            == data["highUrgent"]
            == data["overdue"]
            == 500
        )
        assert data["reviewers"][0]["reviewer"] == "=Synthetic()"
        assert data["priorities"] == {"High": 500}
        response = c.get(REPORT + "&excel=true")
        assert (
            response.headers["cache-control"] == "no-store"
            and MONTH in response.headers["content-disposition"]
        )
        with zipfile.ZipFile(io.BytesIO(response.content)) as z:
            assert z.testzip() is None
            xml = b"".join(z.read(k) for k in z.namelist())
            assert all(
                value not in xml
                for value in (
                    b"Private action note",
                    b"N-000001",
                    SUPPLIER.encode(),
                    b"27ABCDE1234F1Z0",
                    b"1180.00",
                    b"<f>",
                )
            )
            assert b"=Synthetic()" in xml and b"<v>500</v>" in xml
            for i in range(1, 4):
                ET.fromstring(z.read(f"xl/worksheets/sheet{i}.xml"))


def test_failed_sql_write_rolls_back(tmp_path: Path) -> None:
    with workspace(tmp_path, True) as c:
        url = BASE + "/" + record(c, EXAMPLE) + "/cases"
        assert c.post(url + "/2", json=EDIT).status_code == 201
    with sqlite3.connect(tmp_path / "store.sqlite") as db:
        db.execute(
            "CREATE TRIGGER abort_second BEFORE INSERT ON gst_event WHEN NEW.position=1 BEGIN SELECT RAISE(ABORT,'synthetic failure'); END"
        )
    db.close()
    with workspace(tmp_path, True) as c:
        assert (
            c.post(url + "/bulk", json=selection(0, 1, reviewer="A")).status_code == 500
        )
        assert c.get(url + "/0").json() == c.get(url + "/1").json() == []
        assert len(c.get(url + "/2").json()) == 1


def test_m21_event_defaults_and_later_assignment(tmp_path: Path) -> None:
    import json

    with workspace(tmp_path, True) as c:
        key = record(c, EXAMPLE)
        queue = BASE + "/" + key + "/cases"
        assert c.post(queue + "/0", json=EDIT).status_code == 201
    engine = database(tmp_path / "store.sqlite", "synthetic password only")
    try:
        with engine.begin() as conn:
            raw = conn.exec_driver_sql(
                "SELECT reveal(payload,'gst-event-1',snapshot,position,version) FROM gst_event"
            ).scalar_one()
            earlier = json.loads(raw)
            del earlier["batch"], earlier["priority"]
            earlier["workflow"] = "GST-review-1"
            conn.exec_driver_sql(
                "UPDATE gst_event SET payload=seal(?,'gst-event-1',snapshot,position,version)",
                (json.dumps(earlier),),
            )
    finally:
        engine.dispose()
    with workspace(tmp_path, True) as c:
        assert c.get(REPORT).json()["priorities"] == {"Normal": 7}
        assert (
            c.post(
                queue + "/bulk", json=selection(0, version=1, priority="High")
            ).status_code
            == 201
        )
        history = c.get(queue + "/0").json()
        assert [e["priority"] for e in history] == ["Normal", "High"]
        assert [e["workflow"] for e in history] == ["GST-review-1", "GST-review-2"]
        assert history[-1]["reviewer"] == EDIT["reviewer"]


def test_clear_deadlines_requires_consistent_state(tmp_path: Path) -> None:
    with workspace(tmp_path) as c:
        url = BASE + "/" + record(c, EXAMPLE) + "/cases"
        assert (
            c.post(
                url + "/bulk",
                json=selection(
                    0, 1, reviewer="X", due=MONTH + "-01", status="Waiting for vendor"
                ),
            ).status_code
            == 201
        )
        assert (
            c.post(url + "/bulk", json=selection(0, 1, version=1, due="")).status_code
            == 422
        )
        assert (
            c.post(
                url + "/bulk",
                json=selection(0, 1, version=1, status="In review", due=""),
            ).status_code
            == 201
        )
        assert c.get(REPORT).json()["waiting"] == 0
        assert c.get(url + "/0").json()[-1]["due"] == ""
