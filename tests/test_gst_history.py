"""Synthetic GST history, reporting and workspace boundary checks."""

import io
import shutil
import zipfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import gst_history
from backend.db import database
from backend.gst_history import BASE, MAGIC, changes
from backend.gst_report import follow_up_supplier
from backend.main import API, create
from backend.reconciliation import Reconcile, reconcile
from scripts.gst_benchmark import payload
from tests.test_base import URL
from tests.test_reconciliation import REGISTER, ROW, TWO_A, TWO_B, run, single

SUPPLIER = "29ABCDE1234F1ZW"
OTHER = "07ABCDE1234F1Z2"


def test_follow_up_excludes_uncertain_ownership_and_matches() -> None:
    data, invoice = single()
    other = ROW.replace(SUPPLIER, OTHER)
    third = ROW.replace(SUPPLIER, "27ABCDE1234F1Z0")
    for register in (ROW, other, other + "\n" + third):
        assert all(follow_up_supplier(r) is None for r in run(data, register)["rows"])
    invoice["val"] = 1179
    assert follow_up_supplier(run(data, valueTolerance="1")["rows"][0]) is None
    assert follow_up_supplier(run(data)["rows"][0]) == SUPPLIER
    invoice["inum"] = "different"
    assert {follow_up_supplier(r) for r in run(data, other)["rows"]} == {
        SUPPLIER,
        OTHER,
    }


POST = API + "/reconcile"
IMPORT = BASE + "/import"
BINARY = {"content-type": "application/octet-stream"}
EXAMPLE = {"form": "GSTR-2B", "register": REGISTER, "statement": TWO_B}


@contextmanager
def workspace(root: Path, saved: bool = False) -> Iterator[TestClient]:
    app = create(
        root, 8181, "once", saved, password="synthetic password only" if saved else None
    )
    with TestClient(app, base_url=URL, headers={"origin": URL}) as client:
        assert client.get(BASE).status_code == 401
        token = client.post(API + "/session", json={"token": "once"}).json()["csrf"]
        assert client.post(IMPORT, content=b"bad", headers=BINARY).status_code == 403
        client.headers["X-CSRF-Token"] = token
        yield client


def record(client: TestClient, body: dict[str, str]) -> str:
    result = client.post(POST, json=body).json()
    response = client.post(
        POST,
        json={
            **body,
            "saveHistory": True,
            "expectedHashes": [result["registerHash"], result["statementHash"]],
        },
    )
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def test_explicit_only(tmp_path: Path) -> None:
    with workspace(tmp_path) as c:
        assert c.post(POST, json=EXAMPLE).status_code == 200
        save = {**EXAMPLE, "saveHistory": True}
        assert c.post(POST, json=save).status_code == 422
        assert (
            c.post(
                POST, json={**save, "exportExcel": True, "expectedHashes": ["a", "b"]}
            ).status_code
            == 422
        )
        assert (
            c.post(POST, json={**save, "expectedHashes": ["a", "b"]}).status_code == 409
        )
        assert c.get(BASE).json() == {"persistent": False, "items": []}
        key = record(c, EXAMPLE)
        url = BASE + "/" + key
        assert c.get(url + "?archive=true").status_code == 409
        assert c.post(IMPORT, content=b"bad", headers=BINARY).status_code == 409
        assert c.post(IMPORT, json={}).status_code == 415
        assert (
            c.post(
                IMPORT, content=b"x", headers={**BINARY, "content-length": "41943041"}
            ).status_code
            == 413
        )
        assert c.get(url + "?archive=true&excel=true").status_code == 422
        assert c.get(BASE + "/unknown").status_code == 404
        assert c.delete(url).status_code == 405
        assert c.get(url).json()["previous"] is None
        assert c.get(url + "?excel=true").content.startswith(b"PK")
        assert "rows" not in c.get(BASE).json()["items"][0]
    with workspace(tmp_path) as c:
        assert not c.get(BASE).json()["items"]


def month(period: str) -> dict[str, str]:
    return {k: v.replace("112026", period) for k, v in EXAMPLE.items()}


def test_latest_compatible_month_and_rollover(tmp_path: Path) -> None:
    with workspace(tmp_path) as c:
        record(c, EXAMPLE)
        january = record(c, month("012027"))
        url = BASE + "/" + january
        assert c.get(url).json()["previous"] is None
        dec = month("122026")
        record(c, dec)
        previous = record(
            c,
            {
                **dec,
                "register": dec["register"].replace("SR-102", "NEW"),
                "valueTolerance": "0.00",
            },
        )
        for change in (
            {"taxTolerance": "1"},
            {"valueTolerance": "1"},
            {"form": "GSTR-2A", "statement": TWO_A.replace("112026", "122026")},
            {k: v.replace("27ABCDE1234F1Z0", OTHER) for k, v in dec.items()},
        ):
            record(c, {**dec, **change})
        actual = c.get(url).json()["previous"]
        assert actual["id"] == previous
        assert actual["delta"] == {
            "Review": 0,
            "Mismatch": 1,
            "Register only": -1,
            "Statement only": -1,
        }
        index = c.get(BASE).json()["items"]
        current = next(x for x in index if x["id"] == january)
        assert changes({**current, "engine": "next"}, index) is None


def test_vendor_workbook(tmp_path: Path) -> None:
    body = {
        **EXAMPLE,
        "register": REGISTER.replace("SR-102", "=SUM(1)")
        .replace("SR-104", "PRIVATE")
        .replace(SUPPLIER + ",PRIVATE", OTHER + ",PRIVATE"),
    }
    with workspace(tmp_path) as c:
        url = BASE + "/" + record(c, body)
        detail = c.get(url).json()
        assert detail["vendors"][OTHER] == 1
        assert c.get(url + "?supplier=unknown").status_code == 404
        result = c.get(url + "?supplier=" + SUPPLIER)
        assert result.headers["cache-control"] == "no-store"
        with zipfile.ZipFile(io.BytesIO(result.content)) as z:
            assert z.testzip() is None
            xml = b"".join(z.read(n) for n in z.namelist())
            assert b"Vendor follow-up" in xml and SUPPLIER.encode() in xml
            assert b"=SUM(1)" in xml and b"<f>" not in xml
            assert all(
                x not in xml
                for x in (
                    OTHER.encode(),
                    b"PRIVATE",
                    b"SR-101",
                    detail["result"]["registerHash"].encode(),
                )
            )
            assert b"SR-103" in xml and b"20.00" in xml


def test_encrypted_restore_and_tamper(tmp_path: Path) -> None:
    source = tmp_path / "source"
    with workspace(source, True) as c:
        assert c.get(BASE).json()["persistent"]
    backup = tmp_path / "before"
    shutil.copytree(source, backup)
    with workspace(source, True) as c:
        key = record(c, EXAMPLE)
        url = BASE + "/" + key
        original = c.get(url).json()
        archive = c.get(url + "?archive=true").content
        assert archive.startswith(MAGIC)
    for file in [archive, (source / "store.sqlite").read_bytes()]:
        assert all(
            x not in file
            for x in (
                b"SR-102",
                SUPPLIER.encode(),
                original["result"]["statementHash"].encode(),
                b"GSTR-B2B-1",
            )
        )
    with workspace(source, True) as c:
        assert c.get(url).json() == original
    with workspace(tmp_path / "different", True) as c:
        assert c.post(IMPORT, headers=BINARY, content=archive).status_code == 422
        assert c.get(BASE).json()["items"] == []
    with workspace(backup, True) as c:
        for i in (0, len(MAGIC), len(MAGIC) + 16, len(archive) - 1):
            corrupt = bytearray(archive)
            corrupt[i] ^= 1
            assert (
                c.post(IMPORT, headers=BINARY, content=bytes(corrupt)).status_code
                == 422
            )
        assert c.post(IMPORT, headers=BINARY, content=archive[:-1]).status_code == 422
        assert c.get(BASE).json()["items"] == []
        for added in (True, False):
            response = c.post(IMPORT, headers=BINARY, content=archive)
            assert response.json() == {"id": key, "added": added}
        assert c.get(url).json() == original
        assert len(c.get(BASE).json()["items"]) == 1


def test_large_comparison(tmp_path: Path) -> None:
    with workspace(tmp_path, True) as c:
        key = record(c, payload(25000))
        archive = c.get(BASE + "/" + key + "?archive=true").content
        assert len(archive) > 1024**2
        assert c.post(IMPORT, headers=BINARY, content=archive).json()["added"] is False
        assert c.get(BASE).json()["items"][0]["counts"] == {
            "Exact": 12500,
            "Mismatch": 12500,
        }


def test_history_capacity_keeps_all_earlier_versions(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    engine = database(None)
    result = reconcile(Reconcile.model_validate(EXAMPLE))
    try:
        with monkeypatch.context() as limits:
            limits.setattr(gst_history, "LIMIT", 100)
            assert gst_history.save(engine, result, False).status_code == 413
        with engine.begin() as c:
            assert gst_history.entries(c) == []
        for _ in range(500):
            assert gst_history.save(engine, result, False).status_code == 201
        with engine.begin() as c:
            before = gst_history.entries(c)
        assert len({x["id"] for x in before}) == 500
        assert gst_history.save(engine, result, False).status_code == 409
        with engine.begin() as c:
            assert gst_history.entries(c) == before
    finally:
        engine.dispose()


def test_corrupted_retained_payload_cannot_be_downloaded(tmp_path: Path) -> None:
    import sqlite3

    with workspace(tmp_path, True) as client:
        first = record(client, EXAMPLE)
        second = record(client, month("122026"))
    with sqlite3.connect(tmp_path / "store.sqlite") as db:
        db.execute(
            "UPDATE gst_snapshot SET payload=(SELECT payload FROM gst_snapshot WHERE id=?) WHERE id=?",
            (second, first),
        )
    db.close()
    with workspace(tmp_path, True) as client:
        for suffix in ("", "?archive=true", "?excel=true", "?supplier=" + SUPPLIER):
            response = client.get(BASE + "/" + first + suffix)
            assert response.status_code == 500 and SUPPLIER not in response.text
        assert client.get(BASE + "/" + second).status_code == 200


def test_single_exports_skip_unrelated_history(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with workspace(tmp_path, True) as client:
        key = record(client, EXAMPLE)

        def unexpected_scan(*args: object) -> None:
            pytest.fail("A single download must not scan every comparison")

        monkeypatch.setattr(gst_history, "entries", unexpected_scan)
        for query in ("archive=true", "excel=true", "supplier=" + SUPPLIER):
            response = client.get(BASE + "/" + key + "?" + query)
            assert response.status_code == 200
        assert client.get(BASE + "/missing?excel=true").status_code == 404
