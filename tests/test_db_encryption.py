import hashlib
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
from sqlalchemy.exc import OperationalError

from backend.crypto import protect, unlock
from backend.db import INSERT, database
from scripts.migrate_workspace import copy_store

PASSWORD = "fictional-test-only"
PRIVATE = "private-marker-48209"


def test_key_envelope() -> None:
    envelope = protect(PASSWORD)
    assert envelope != protect(PASSWORD)
    with pytest.raises(ValueError, match="Cannot unlock"):
        unlock(PASSWORD, envelope[:-1])


def test_retained_requires_password(tmp_path: Path) -> None:
    path = tmp_path / "store.sqlite"
    for bad in (None, "", "short"):
        with pytest.raises(ValueError, match="passphrase"):
            database(path, bad)
        assert not path.exists()


@pytest.fixture
def source(tmp_path: Path) -> Path:
    original = tmp_path / "client-sample-books" / "store.sqlite"
    original.parent.mkdir()
    memory = database(None)
    with memory.begin() as conn:
        for key in ("a", "b"):
            conn.exec_driver_sql(
                """INSERT INTO document(id,created,kind,digest,mime,state,revision,job,request_key)
                VALUES(?1,'2026-01-01','invoice','demo','image/png','review',1,?1,?1)""",
                (key,),
            )
            conn.exec_driver_sql(INSERT["revision"], (key, 1, PRIVATE))
        for page in (0, 1):
            conn.exec_driver_sql(INSERT["asset"], ("a", page, PRIVATE.encode()))
        conn.exec_driver_sql(INSERT["run"], ("report", "a", 1, PRIVATE))
        conn.exec_driver_sql(
            INSERT["decision"], ("a", "b", 1, 1, "distinct", PRIVATE, "today")
        )
        conn.exec_driver_sql(
            "INSERT INTO export VALUES('e','a','report','today','pdf')"
        )
        driver = conn.connection.driver_connection
        assert isinstance(driver, sqlite3.Connection)
        legacy = driver.serialize()
    memory.dispose()
    original.write_bytes(legacy)
    assert PRIVATE.encode() in legacy
    return original


def fingerprint(path: Path) -> tuple[str, int]:
    return hashlib.sha256(path.read_bytes()).hexdigest(), path.stat().st_mtime_ns


def test_migration_twice_is_noop(source: Path, tmp_path: Path) -> None:
    target = tmp_path / "client-sample-books-encrypted"
    path = target / "store.sqlite"
    before = fingerprint(source)
    assert copy_store(source, target, PASSWORD) is True
    assert fingerprint(source) == before
    encrypted = fingerprint(path)
    assert encrypted[0] != before[0]
    assert copy_store(source, target, PASSWORD) is False
    assert fingerprint(source) == before and fingerprint(path) == encrypted
    print(
        "Verified both runs. SHA-256 and modification times unchanged.",
        before,
        encrypted,
    )
    with pytest.raises(ValueError, match="Cannot unlock"):
        copy_store(source, target, "wrong-passphrase")
    assert fingerprint(path) == encrypted
    with closing(sqlite3.connect(path)) as db:
        db.execute("UPDATE settings SET tolerance='0.03'")
        db.commit()
    changed = fingerprint(path)
    with pytest.raises(ValueError, match="differs"):
        copy_store(source, target, PASSWORD)
    assert fingerprint(path) == changed and fingerprint(source) == before


def test_copy_only_round_trip(source: Path, tmp_path: Path) -> None:
    target = tmp_path / "new"
    path = target / "store.sqlite"
    legacy = source.read_bytes()
    with pytest.raises(ValueError, match="copy-only"):
        database(source, PASSWORD)
    copy_store(source, target, PASSWORD)
    assert source.read_bytes() == legacy
    with pytest.raises(ValueError, match="Cannot unlock"):
        database(path, "wrong-passphrase")
    assert PRIVATE.encode() not in path.read_bytes()
    assert PASSWORD.encode() not in path.read_bytes()
    with closing(sqlite3.connect(path)) as raw:
        for table, column in [
            ("asset", "data"),
            ("run", "result"),
            ("revision", "fields"),
            ("decision", "reason"),
        ]:
            blobs = [row[0] for row in raw.execute(f"SELECT {column} FROM {table}")]
            assert blobs and all(isinstance(b, bytes) for b in blobs)
            assert len(set(blobs)) == len(blobs)
        raw.execute(
            "UPDATE asset SET data=(SELECT data FROM asset WHERE page=0) WHERE page=1"
        )
        raw.execute("UPDATE revision SET fields=zeroblob(40)")
        raw.commit()
    db = database(path, PASSWORD)
    try:
        with db.begin() as c:
            assert (
                c.exec_driver_sql(
                    "SELECT reveal(data,'asset',document,page) FROM asset WHERE page=0"
                ).scalar_one()
                == PRIVATE.encode()
            )
            with pytest.raises(OperationalError):
                c.exec_driver_sql(
                    "SELECT reveal(data,'asset',document,page) FROM asset WHERE page=1"
                )
            with pytest.raises(OperationalError):
                c.exec_driver_sql(
                    "SELECT reveal(fields,'revision',document,sequence) FROM revision"
                )
    finally:
        db.dispose()


def test_corrupt_source_never_published(tmp_path: Path) -> None:
    path = tmp_path / "old"
    path.write_bytes(b"broken database")
    with pytest.raises(sqlite3.DatabaseError):
        copy_store(path, tmp_path / "destination", PASSWORD)
    assert not (tmp_path / "destination").exists()
