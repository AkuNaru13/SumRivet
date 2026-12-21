import sqlite3
from pathlib import Path

from fastapi.testclient import TestClient

from backend.db import database
from backend.main import API, create

URL = "http://127.0.0.1:8181"


def test_boundary(tmp_path: Path) -> None:
    with TestClient(
        create(tmp_path, 8181, "once"), base_url=URL, headers={"origin": URL}
    ) as client:
        assert client.get(API + "/health").json() == {"status": "ok"}
        for header in ["origin", "host"]:
            assert (
                client.get(API + "/health", headers={header: "evil.test"}).status_code
                == 403
            )
        path = API + "/session"
        assert client.delete(path).status_code == 401
        res = client.post(path, json={"token": "once"})
        assert res.status_code == 201
        assert client.post(path, json={"token": "once"}).status_code == 401
        assert client.delete(path).status_code == 403
        assert (
            client.delete(
                path, headers={"x-csrf-token": res.json()["csrf"]}
            ).status_code
            == 204
        )
        assert client.delete(path).status_code == 401


def test_restore(tmp_path: Path) -> None:
    original = tmp_path / "db"
    backup = tmp_path / "backup"
    engine = database(original, "synthetic-test")
    with engine.begin() as c:
        c.exec_driver_sql("UPDATE settings SET tolerance='0.25'")
    engine.dispose()
    a, b = sqlite3.connect(original), sqlite3.connect(backup)
    a.backup(b)
    a.close()
    b.close()
    restored = database(backup, "synthetic-test")
    with restored.begin() as c:
        assert (
            c.exec_driver_sql("SELECT tolerance FROM settings").scalar_one() == "0.25"
        )
        assert c.exec_driver_sql("PRAGMA foreign_keys").scalar_one() == 1
    restored.dispose()


def test_closed_upload_and_no_leak(tmp_path: Path) -> None:
    with TestClient(
        create(tmp_path, 8181, "once"), base_url=URL, headers={"origin": URL}
    ) as c:
        res = c.post(API + "/session", json={"token": "once"})
        c.headers["X-CSRF-Token"] = res.json()["csrf"]
        assert c.post(API + "/sample").status_code == 503
        bad = c.put(API + "/settings", json={"tolerance": "synthetic-private-value"})
        assert bad.status_code == 422
        assert "synthetic-private-value" not in bad.text
        assert c.get(API + "/documents").json()["items"] == []
