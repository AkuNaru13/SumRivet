"""Synthetic retained fixtures only."""

import sqlite3
from contextlib import closing
from pathlib import Path
from typing import cast

import pytest
from cryptography.exceptions import InvalidTag
from fastapi import FastAPI

from backend import recovery as recovery_tool
from backend.db import INSERT, client_lock, database
from backend.gst_executive import SLA
from backend.gst_history import BASE
from backend.recovery import CHUNK, backup, digest, restore, verify
from tests.test_gst_executive import HOURS
from tests.test_gst_history import EXAMPLE, record, workspace
from tests.test_gst_workflow import EDIT
from tests.test_policy import PATH, RULE

OLD = "synthetic password only"
NEW = "new synthetic secret"
RECOVERY = "separate synthetic recovery phrase"


def test_fresh_recovery(tmp_path: Path) -> None:
    folder = tmp_path / "client-a"
    folder.mkdir()
    with client_lock(folder), workspace(folder, True) as client:
        key = record(client, EXAMPLE)
        case = BASE + "/" + key + "/cases/0"
        assert client.post(case, json=EDIT).status_code == 201
        assert client.post(SLA, json={"version": 0, "hours": HOURS}).status_code == 201
        assert client.put(PATH, json={"version": 0, "rules": [RULE]}).is_success
        with cast(FastAPI, client.app).state.engine.begin() as c:
            c.exec_driver_sql(
                "INSERT INTO document(id,created,kind,digest,mime,state,job,request_key) VALUES('secret-document','today','invoice','demo','application/pdf','review','job','key')"
            )
            c.exec_driver_sql(
                INSERT["asset"], ("secret-document", 0, b"X" * (2 * CHUNK + 4))
            )
        with pytest.raises(RuntimeError):
            backup(tmp_path, "a", "busy", OLD, RECOVERY)
    original = folder / "store.sqlite"
    before = digest(original)
    archive = backup(tmp_path, "a", "safe", OLD, RECOVERY)
    data = archive.read_bytes()
    for secret in (
        b"secret-document",
        b"SQLite format",
        RECOVERY.encode(),
        OLD.encode(),
        str(EDIT["note"]).encode(),
    ):
        assert secret not in data
    with pytest.raises(ValueError):
        backup(tmp_path, "a", "safe", OLD, RECOVERY)
    with pytest.raises(ValueError):
        restore(tmp_path, "safe", "a", NEW, RECOVERY)
    result = restore(tmp_path, "safe", "b", NEW, RECOVERY)
    path = result / "store.sqlite"
    with pytest.raises(ValueError):
        verify(path, OLD)
    db = database(path, NEW)
    try:
        with db.begin() as c:
            assert (
                str(EDIT["note"]).splitlines()[0]
                in c.exec_driver_sql(
                    "SELECT reveal(payload,'gst-event-1',snapshot,position,version) FROM gst_event"
                ).scalar_one()
            )
            assert c.exec_driver_sql(
                "SELECT reveal(data,'asset',document,page) FROM asset"
            ).scalar_one() == b"X" * (2 * CHUNK + 4)
            assert (
                c.exec_driver_sql("SELECT count(*) FROM policy_version").scalar_one()
                == 1
            )
            assert c.exec_driver_sql("SELECT count(*) FROM gst_sla").scalar_one() == 1
            c.exec_driver_sql("UPDATE settings SET tolerance='0.25'")
    finally:
        db.dispose()
    assert digest(original) == before and archive.read_bytes() == data
    with pytest.raises(InvalidTag):
        restore(tmp_path, "safe", "wrong", NEW, "different recovery phrase")
    assert not (tmp_path / "client-wrong").exists()
    damaged = tmp_path / "backup-invalid.srb"
    for bad in (
        data[:-1],
        data + b"x",
        data[:-1] + bytes([data[-1] ^ 1]),
        data[:120]
        + data[120 + CHUNK + 16 : 120 + 2 * (CHUNK + 16)]
        + data[120 : 120 + CHUNK + 16]
        + data[120 + 2 * (CHUNK + 16) :],
    ):
        damaged.write_bytes(bad)
        with pytest.raises((ValueError, InvalidTag)):
            restore(tmp_path, "invalid", "bad", NEW, RECOVERY)
        assert not (tmp_path / "client-bad").exists()


def test_reject_bad_source(tmp_path: Path) -> None:
    folder = tmp_path / "client-a"
    folder.mkdir()
    with client_lock(folder), workspace(folder, True) as client:
        record(client, EXAMPLE)
    for source, name, password, phrase in [
        ("../a", "bad", OLD, RECOVERY),
        ("a", "../x", OLD, RECOVERY),
        ("a", "bad", OLD, OLD),
        ("a", "bad", OLD, "short"),
        ("a", "bad", NEW, RECOVERY),
    ]:
        with pytest.raises(ValueError):
            backup(tmp_path, source, name, password, phrase)
    with closing(sqlite3.connect(folder / "store.sqlite")) as db:
        with db:
            db.execute("UPDATE gst_snapshot SET payload=zeroblob(64)")
    with pytest.raises(InvalidTag):
        backup(tmp_path, "a", "bad", OLD, RECOVERY)
    assert not (tmp_path / "backup-bad.srb").exists()


def test_interrupted_restore_is_not_published(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "client-base"
    root.mkdir()
    with client_lock(root), workspace(root, True) as client:
        record(client, EXAMPLE)
    archive = backup(tmp_path, "base", "safe", OLD, RECOVERY)
    fingerprint = digest(archive)

    def unavailable(password: str, key: bytes) -> bytes:
        raise OSError("Synthetic Windows protection failure")

    monkeypatch.setattr(recovery_tool, "protect_key", unavailable)
    with pytest.raises(OSError):
        restore(tmp_path, "safe", "fresh", NEW, RECOVERY)
    assert not (tmp_path / "client-fresh").exists()
    assert digest(archive) == fingerprint
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "backup-safe.srb",
        "client-base",
    ]
