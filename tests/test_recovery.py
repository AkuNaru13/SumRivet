import os
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.db import client_lock, database
from backend.main import API, create
from tests.test_base import URL


def test_client_lock(tmp_path: Path) -> None:
    with (
        client_lock(tmp_path),
        pytest.raises(RuntimeError, match="already open"),
        client_lock(tmp_path),
    ):
        pytest.fail("duplicate launcher accepted")
    with client_lock(tmp_path):
        assert (tmp_path / ".active").exists()


def test_interrupted_retained(tmp_path: Path) -> None:
    db = database(tmp_path / "store.sqlite", "synthetic-test")
    with db.begin() as c:
        c.exec_driver_sql("""INSERT INTO document(id,created,kind,digest,mime,state,job,request_key)
        VALUES('id','2026-01-01','invoice','demo','image/png','processing','sample','test')""")
    db.dispose()
    for count in (1, 0):
        with TestClient(
            create(tmp_path, 8181, "key", True, password="synthetic-test"),
            base_url=URL,
            headers={"origin": URL},
        ) as c2:
            assert (
                c2.post(API + "/session", json={"token": "key"}).json()["interrupted"]
                == count
            )
            assert c2.get(API + "/jobs/sample").json()["state"] == "failed"


def test_memory_form(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def forbid(*args: object, **kwargs: object) -> None:
        pytest.fail("Unexpected disk spool")

    monkeypatch.setattr(tempfile, "TemporaryFile", forbid)
    app = create(tmp_path, 8181, "key")
    with TestClient(app, base_url=URL, headers={"origin": URL}) as c:
        token = c.post(API + "/session", json={"token": "key"}).json()["csrf"]
        response = c.post(
            API + "/documents",
            data={"kind": "invoice"},
            files={
                "file": ("a.pdf", b"%PDF-" + bytes(10 * 1024**2 - 5), "application/pdf")
            },
            headers={"X-CSRF-Token": token, "Idempotency-Key": "sample"},
        )
        assert response.status_code == 503  # isolation deliberately disabled
        with app.state.engine.begin() as conn:
            assert conn.exec_driver_sql("PRAGMA database_list").one()[2] == ""
            assert conn.exec_driver_sql("PRAGMA max_page_count").scalar_one() == 65536
    assert not list(tmp_path.iterdir())


def test_abnormal_exit(tmp_path: Path) -> None:
    code = """
import os,sys
from pathlib import Path
from backend.main import create
from backend.db import client_lock
root=Path(sys.argv[1])
app=create(root,8181,"seed")
with client_lock(root):
    with app.state.engine.begin() as c:
        c.exec_driver_sql("CREATE TABLE synthetic(data BLOB)")
        c.exec_driver_sql("INSERT INTO synthetic VALUES(zeroblob(2097152))")
    os._exit(23)
"""
    result = subprocess.run(
        [sys.executable, "-c", code, str(tmp_path)],
        env={**os.environ, "TEMP": str(tmp_path), "TMP": str(tmp_path)},
        check=False,
        timeout=20,
    )
    assert result.returncode == 23
    with client_lock(tmp_path):
        assert list(tmp_path.iterdir()) == [tmp_path / ".active"]


def test_retained_crash_rolls_back_only_uncommitted_work(tmp_path: Path) -> None:
    code = """
import os, sys
from pathlib import Path
from backend.db import INSERT, client_lock, database

root = Path(sys.argv[1])
with client_lock(root):
    engine = database(root / "store.sqlite", "synthetic-only")
    with engine.begin() as c:
        c.exec_driver_sql(
            "INSERT INTO document(id,created,kind,digest,mime,state,revision,job,request_key) "
            "VALUES('id','2026-01-01','invoice','demo','application/pdf','review',1,'job','key')"
        )
        c.exec_driver_sql(INSERT["revision"], ("id", 1, "committed"))
        c.exec_driver_sql(INSERT["run"], ("run", "id", 1, "checked"))
    with engine.begin() as c:
        c.exec_driver_sql("DELETE FROM document WHERE id='id'")
        if c.exec_driver_sql("SELECT count(*) FROM document").scalar_one() == 0:
            os._exit(23)
"""
    child = subprocess.run(
        [sys.executable, "-c", code, str(tmp_path)], check=False, timeout=30
    )
    assert child.returncode == 23
    with client_lock(tmp_path):
        engine = database(tmp_path / "store.sqlite", "synthetic-only")
        try:
            with engine.begin() as c:
                assert c.exec_driver_sql("PRAGMA integrity_check").scalar_one() == "ok"
                assert c.exec_driver_sql("SELECT id FROM document").scalar_one() == "id"
                assert (
                    c.exec_driver_sql(
                        "SELECT reveal(fields,'revision',document,sequence) FROM revision"
                    ).scalar_one()
                    == "committed"
                )
                assert (
                    c.exec_driver_sql(
                        "SELECT reveal(result,'run',id,document,sequence) FROM run"
                    ).scalar_one()
                    == "checked"
                )
        finally:
            engine.dispose()
