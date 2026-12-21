"""Synthetic executive reporting, SLA history and privacy regressions."""

import io
import sqlite3
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from uuid import uuid4

from pdfminer.high_level import extract_text

from backend.db import database
from backend.gst_executive import (
    EXEC,
    SLA,
    Targets,
    evaluate,
    executive,
    policies,
    recurrence,
    render_pdf,
    save_policy,
    window,
)
from backend.gst_history import BASE, append
from backend.reconciliation import Reconcile, reconcile
from scripts.gst_benchmark import payload
from tests.test_gst_history import EXAMPLE, SUPPLIER, month, record, workspace
from tests.test_gst_workflow import EDIT


def test_repeat_periods_and_superseded_saves() -> None:
    engine = database(None)
    months = window(date(2027, 1, 1))
    assert months == [date(2026, 11, 1), date(2026, 12, 1), date(2027, 1, 1)]
    try:
        with engine.begin() as c:

            def save(period: str, day: int, **patch: str) -> None:
                data = {**month(period), **patch}
                item = {
                    "id": uuid4().hex,
                    "created": datetime(2027, 1, day, 12).astimezone().isoformat(),
                    "result": reconcile(Reconcile.model_validate(data)),
                }
                append(c, item, False)

            save("112026", 1)
            save("112026", 2)
            save("102026", 3)
            save("122026", 4, valueTolerance="1")
            assert recurrence(c, months, date(2027, 1, 4))["patterns"] == []
            save("122026", 5, valueTolerance="0.00")
            save("012027", 8)
            summary = recurrence(c, months, date(2027, 1, 6))
            assert summary["comparisons"] == 2
            mismatch = next(r for r in summary["patterns"] if r["status"] == "Mismatch")
            assert mismatch["supplier"] == SUPPLIER and mismatch["counts"] == [2, 2, 0]
            assert all(
                r["months"] == 3
                for r in recurrence(c, months, date(2027, 1, 9))["patterns"]
            )
            save(
                "012027",
                10,
                register=month("012027")["register"].replace(
                    SUPPLIER, "07ABCDE1234F1Z2"
                ),
            )
            assert recurrence(c, months, date(2027, 1, 11))["excluded"] > 0
    finally:
        engine.dispose()


HOURS = {"Urgent": 1, "High": 2, "Normal": 4, "Low": 8}


def test_exact_boundaries() -> None:
    engine = database(None)
    try:
        with engine.begin() as c:
            start = datetime(2026, 2, 1, tzinfo=UTC)
            save_policy(c, Targets(version=0, hours=HOURS), start)
            rules = policies(c)
            assert (
                evaluate(rules, start - timedelta(seconds=1), "Urgent", start)["hours"]
                == 8
            )
            for seconds, state in [
                (0, "On track"),
                (2879, "On track"),
                (2880, "Due soon"),
                (3600, "Due soon"),
                (3601, "Breached"),
                (5400, "Breached"),
                (5401, "Escalated"),
            ]:
                result = evaluate(
                    rules, start, "Urgent", start + timedelta(seconds=seconds)
                )
                assert result["state"] == state and result["version"] == 1
            assert (
                evaluate(rules, start, "Urgent", start + timedelta(hours=1), True)[
                    "state"
                ]
                == "Met"
            )
            assert (
                evaluate(
                    rules,
                    start,
                    "Urgent",
                    start + timedelta(hours=1, microseconds=1),
                    True,
                )["state"]
                == "Missed"
            )
    finally:
        engine.dispose()


def test_targets_and_reopened_cycles(tmp_path: Path) -> None:
    with workspace(tmp_path, True) as c:
        key = record(c, EXAMPLE)
        case = BASE + "/" + key + "/cases"
        body = {"version": 0, "hours": HOURS}
        assert (
            c.post(SLA, json=body, headers={"X-CSRF-Token": "wrong"}).status_code == 403
        )
        for hours in (
            {},
            {**HOURS, "Low": 0},
            {**HOURS, "High": 1.2},
            {**HOURS, "High": True},
            {**HOURS, "High": 9},
            {**HOURS, "Low": 8761},
            {**HOURS, "other": 4},
        ):
            assert c.post(SLA, json={**body, "hours": hours}).status_code == 422
        assert c.post(SLA, json=body).status_code == 201
        assert c.post(SLA, json=body).status_code == 409
        assert c.post(SLA, json={**body, "version": 1}).status_code == 200
        assert c.get(case).json()["rows"][0]["sla"]["hours"] == 72
        for version, status in enumerate(["Resolved", "Open", "In review"]):
            assert (
                c.post(
                    case + "/0",
                    json={
                        **EDIT,
                        "version": version,
                        "status": status,
                        "priority": "High" if version == 2 else "Urgent",
                    },
                ).status_code
                == 201
            )
            stats = c.get(case).json()["rows"][0]["sla"]
            assert stats["hours"] == [8, 1, 2][version]
            assert stats["version"] == [0, 1, 1][version]
        assert c.get(EXEC).json()["periods"][-1]["attainment"] == "100.0"
    db = tmp_path / "store.sqlite"
    assert b'"Urgent":1' not in db.read_bytes()
    with workspace(tmp_path, True) as c:
        assert c.get(SLA).json()[0]["hours"] == HOURS
        assert len(c.get(SLA).json()) == 2
        assert c.get(case).json()["rows"][0]["sla"]["version"] == 1
    with sqlite3.connect(db) as connection:
        connection.execute("UPDATE gst_sla SET version=3")
    connection.close()
    with workspace(tmp_path, True) as c:
        assert c.get(SLA).status_code == 500
        assert c.get(EXEC).status_code == 500


def test_historical_trend_and_pdf() -> None:
    engine = database(None)
    start = datetime(2026, 12, 2, 9).astimezone()
    try:
        with engine.begin() as c:
            save_policy(c, Targets(version=0, hours=HOURS), start - timedelta(days=40))
            for i, period in enumerate(("112026", "122026")):
                append(
                    c,
                    {
                        "id": str(i),
                        "created": (start - timedelta(days=30 * i)).isoformat(),
                        "result": reconcile(Reconcile.model_validate(month(period))),
                    },
                    False,
                )
            from backend.gst_workflow import Event, insert

            changes = []
            for i, delay in enumerate((1, 5, 7)):
                changes.append(
                    (
                        i,
                        Event(
                            version=1,
                            status="Resolved",
                            reviewer="Asha",
                            due="",
                            note="Secret detail",
                            created=(start + timedelta(hours=delay)).isoformat(),
                        ),
                    )
                )
            insert(c, "0", changes)
            data = executive(c, date(2026, 12, 1), start + timedelta(hours=8))
            oct_, nov, dec = data["periods"]
            assert oct_["attainment"] is None
            assert nov["escalated"] == 7 and nov["closures"] == 0
            assert (
                dec["attainment"] == "33.3" and dec["met"] == 1 and dec["missed"] == 2
            )
            assert dec["breached"] == dec["escalated"] == 11
            assert dec["reviewers"][1]["meanHours"] == "4.33"
            text = extract_text(io.BytesIO(render_pdf(data)))
            assert "Asha" in text and "33.3%" in text and SUPPLIER[-4:] in text
            for private in (
                "SR-101",
                "Secret detail",
                SUPPLIER,
                "27ABCDE1234F1Z0",
                "1180.00",
            ):
                assert private not in text
            for i in range(70):
                dec["reviewers"].append(
                    {**dec["reviewers"][1], "reviewer": f"Person {i:03} " + ("X" * 60)}
                )
            pages = extract_text(io.BytesIO(render_pdf(data))).split("\f")
            assert len(pages) >= 4 and "Person 069" in "".join(pages)
    finally:
        engine.dispose()


def test_empty_large_and_session(tmp_path: Path) -> None:
    with workspace(tmp_path) as c:
        for invalid in ("9999-12", "2024-02-01", "1999-01", "2024-00"):
            assert c.get(EXEC + "?month=" + invalid).status_code == 422
        assert c.get(EXEC).json()["patterns"] == []
        assert c.post(SLA, json={"hours": HOURS, "version": 0}).status_code == 201
        record(c, payload(25000))
        assert c.get(EXEC).json()["periods"][-1]["outstanding"] == 12500
        pdf = c.get(EXEC + "?pdf=true")
        assert (
            pdf.content.startswith(b"%PDF")
            and pdf.headers["cache-control"] == "no-store"
        )
        assert pdf.headers["content-type"] == "application/pdf"
        c.cookies.clear()
        assert c.get(EXEC).status_code == 401
    with workspace(tmp_path) as c:
        assert c.get(SLA).json()[0]["version"] == 0
