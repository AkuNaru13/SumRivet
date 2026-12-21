"""Synthetic database round-trip budgets for local reporting and batch edits."""

from datetime import date
from pathlib import Path
from typing import Any, cast

import pytest
from fastapi import FastAPI
from sqlalchemy import event

from backend import main
from backend.db import database
from backend.gst_executive import window
from backend.gst_history import BASE
from backend.main import API
from backend.reconciliation import blank_template
from backend.review import RECENT, RECENT_JOINS
from tests.test_gst_history import month, record, workspace
from tests.test_gst_management import selection


def test_read_counts_do_not_scale_with_history_or_selection(tmp_path: Path) -> None:
    start = date.today().replace(day=1)
    periods = window(start)
    with workspace(tmp_path) as client:
        reads: list[str] = []

        def capture(_: Any, cursor: Any, sql: str, *args: Any) -> None:
            if sql.strip().upper().startswith(("SELECT", "WITH")):
                reads.append(sql)

        event.listen(
            cast(FastAPI, client.app).state.engine, "before_cursor_execute", capture
        )

        def save(i: int) -> str:
            return (
                BASE
                + "/"
                + record(client, month(periods[i % 3].strftime("%m%Y")))
                + "/cases/bulk"
            )

        assert (
            client.post(save(2), json=selection(0, reviewer="Seed")).status_code == 201
        )

        def measure(path: str, size: int) -> list[int]:
            reads.clear()
            result = client.post(path, json=selection(*range(size), reviewer="Review"))
            assert result.status_code == 201, result.text
            counts = [len(reads)]
            for route in (
                "aging",
                "management?month=" + start.strftime("%Y-%m"),
                "executive",
            ):
                reads.clear()
                result = client.get(API + "/reconcile/" + route)
                assert result.status_code == 200, result.text
                counts.append(len(reads))
            return counts

        small = measure(save(2), 1)
        for i in range(7):
            save(i)
        large = measure(save(0), 7)
        assert small == large == [4, 4, 4, 6]


def test_query_plans() -> None:
    engine = database(None)
    with engine.begin() as c:

        def plan(sql: str) -> str:
            return " ".join(
                row[3] for row in c.exec_driver_sql("EXPLAIN QUERY PLAN " + sql)
            )

        for query, index in [
            (
                "SELECT result FROM run WHERE document='a' AND sequence=1 ORDER BY rowid DESC LIMIT 1",
                "run_revision",
            ),
            (
                "SELECT format,created FROM export WHERE document='a' ORDER BY created DESC",
                "export_order",
            ),
            (
                "SELECT id FROM document WHERE state='review' ORDER BY created DESC,id DESC LIMIT 50",
                "review_order",
            ),
            (
                "SELECT id FROM document WHERE state='review' AND kind='invoice' ORDER BY created DESC,id DESC LIMIT 50",
                "kind_order",
            ),
            ("SELECT action FROM decision WHERE candidate='a'", "decision_candidate"),
        ]:
            detail = plan(query)
            assert index in detail and "TEMP B-TREE" not in detail, detail
        recent = plan(RECENT + " SELECT d.id,t.result " + RECENT_JOINS)
        assert "CORRELATED" not in recent and "run_revision" in recent, recent
    engine.dispose()


def test_only_versioned_assets_and_blank_templates_cached(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dist = tmp_path / "frontend/dist"
    assets = dist / "assets"
    assets.mkdir(parents=True)
    (dist / "index.html").write_text("synthetic")
    (assets / "index-abc_def1.js").write_text("synthetic")
    (assets / "index.js").write_text("synthetic")
    monkeypatch.setattr(main, "BASE", tmp_path)
    blank_template.cache_clear()
    with workspace(tmp_path) as client:
        assert (
            "immutable"
            in client.get("/assets/index-abc_def1.js").headers["cache-control"]
        )
        for path in ("/", "/assets/index.js", API + "/settings", BASE):
            res = client.get(path)
            assert res.status_code == 200 and res.headers["cache-control"] == "no-store"
        for kind in ("statement", "register", "register", "statement"):
            response = client.get(API + "/reconcile/template/" + kind)
            assert (
                response.status_code == 200
                and response.headers["cache-control"] == "no-store"
            )
        assert blank_template.cache_info().hits == 2
