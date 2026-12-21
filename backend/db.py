import msvcrt
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.pool import QueuePool

from .crypto import protect, transform, unlock

INSERT = {
    "asset": "INSERT INTO asset VALUES(?1,?2,seal(?3,'asset',?1,?2))",
    "revision": "INSERT INTO revision VALUES(?1,?2,seal(?3,'revision',?1,?2))",
    "run": "INSERT INTO run VALUES(?1,?2,?3,seal(?4,'run',?1,?2,?3))",
    "decision": """INSERT OR REPLACE INTO decision VALUES(?1,?2,?3,?4,?5,
        seal(?6,'decision',?1,?2,?3,?4,?5,?7),?7)""",
}

# V4 restricts kind to invoice/po. A receipt is a procurement document
# with a distinct ID namespace, bound into encrypted asset and revision AAD.
RECEIPT_PREFIX = "grn-"


def document_kind(key: str, stored: str) -> str:
    return "grn" if stored == "po" and key.startswith(RECEIPT_PREFIX) else stored


SCHEMA = [
    """CREATE TABLE settings (
      singleton INTEGER PRIMARY KEY CHECK(singleton=1),
      tolerance TEXT NOT NULL DEFAULT '0.00'
    )""",
    "INSERT INTO settings(singleton) VALUES (1)",
    """CREATE TABLE document (
      id TEXT PRIMARY KEY, created TEXT NOT NULL, kind TEXT NOT NULL CHECK(kind IN ('invoice','po')),
      digest TEXT NOT NULL, mime TEXT NOT NULL, state TEXT NOT NULL,
      revision INTEGER NOT NULL DEFAULT 0, error TEXT, job TEXT UNIQUE NOT NULL,
      total_pages INTEGER DEFAULT 0, request_key TEXT UNIQUE NOT NULL
    )""",
    "CREATE INDEX by_digest ON document(digest)",
    "CREATE INDEX by_created ON document(created DESC,id DESC)",
    """CREATE TABLE revision (
      document TEXT REFERENCES document ON DELETE CASCADE, sequence INTEGER NOT NULL,
      fields TEXT NOT NULL, PRIMARY KEY(document, sequence)
    )""",
    """CREATE TABLE run (
      id TEXT PRIMARY KEY, document TEXT NOT NULL, sequence INTEGER NOT NULL, result TEXT NOT NULL,
      FOREIGN KEY(document,sequence) REFERENCES revision ON DELETE CASCADE
    )""",
    """CREATE TABLE export (
      id TEXT PRIMARY KEY, document TEXT REFERENCES document ON DELETE CASCADE,
      run TEXT NOT NULL, created TEXT NOT NULL, format TEXT NOT NULL
    )""",
]


@contextmanager
def client_lock(root: Path) -> Iterator[None]:
    """Windows releases the byte-range lock even after an abnormal process exit."""
    lock = root / ".active"
    if lock.is_symlink() or lock.is_junction():
        raise ValueError("Unexpected workspace lock link.")
    with lock.open("a+b") as handle:
        handle.seek(0)
        try:
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as exc:
            raise RuntimeError("Client workspace already open or unavailable.") from exc
        yield


def database(path: Path | None, password: str | None = None) -> Engine:
    cipher: AESGCM | None = None
    existing = False
    envelope = None
    if path is None:
        # Share one connection across API and parser threads, one transaction at a time.
        engine = create_engine(
            "sqlite:///:memory:",
            poolclass=QueuePool,
            pool_size=1,
            max_overflow=0,
            connect_args={"isolation_level": None, "check_same_thread": False},
        )
    else:
        if not password:
            raise ValueError("Retained workspaces require a passphrase.")
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.is_symlink() or path.is_junction():
            raise ValueError("Unexpected database link.")
        existing = path.exists()
        if not existing:
            envelope = protect(password)
        engine = create_engine(
            "sqlite:///" + path.as_posix(),
            connect_args={"isolation_level": None},
            hide_parameters=True,
        )

    @event.listens_for(engine, "connect")
    def setup(db: Any, _: Any) -> None:
        db.execute("PRAGMA trusted_schema=OFF")
        db.create_function("seal", -1, lambda *args: transform(cipher, True, *args))
        db.create_function("reveal", -1, lambda *args: transform(cipher, False, *args))
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA secure_delete=ON")
        db.execute("PRAGMA busy_timeout=5000")
        db.execute("PRAGMA temp_store=MEMORY")
        if path is None:
            # 256 MiB upper bound on the session database, including revisions.
            db.execute("PRAGMA page_size=4096")
            db.execute("PRAGMA max_page_count=65536")

    @event.listens_for(engine, "begin")
    def begin(conn: Any) -> None:
        conn.exec_driver_sql("BEGIN IMMEDIATE")

    try:
        with engine.begin() as conn:
            sql = conn.exec_driver_sql
            version = sql("PRAGMA user_version").scalar_one()
            if existing and version != 4:
                raise ValueError(
                    "Unsupported or plaintext store. Use the copy-only migration for v3."
                )
            if not existing:
                if version != 0:
                    raise ValueError("Unexpected existing workspace.")
                for ddl in SCHEMA:
                    sql(ddl)
                sql("""CREATE TABLE asset(document TEXT REFERENCES document ON DELETE CASCADE,
                    page INTEGER NOT NULL,data BLOB NOT NULL, PRIMARY KEY(document,page))""")
                sql("""CREATE TABLE decision(
                    document TEXT REFERENCES document ON DELETE CASCADE,
                    candidate TEXT REFERENCES document ON DELETE CASCADE,
                    revision INTEGER NOT NULL, candidate_revision INTEGER NOT NULL,
                    action TEXT NOT NULL, reason TEXT NOT NULL, created TEXT NOT NULL,
                    PRIMARY KEY(document,candidate,revision,candidate_revision))""")
                sql("PRAGMA user_version=3")
            if path is not None and password:
                if not existing:
                    sql("CREATE TABLE vault(key_blob BLOB NOT NULL)")
                    sql("INSERT INTO vault VALUES(?)", (envelope,))
                    sql("PRAGMA user_version=4")
                cipher = unlock(
                    password, sql("SELECT key_blob FROM vault").scalar_one()
                )
            # Install on new sessions and successfully unlocked v4 workspaces.
            for ddl in (
                "CREATE INDEX IF NOT EXISTS review_order ON document(state,created DESC,id DESC)",
                "CREATE INDEX IF NOT EXISTS kind_order ON document(state,kind,created DESC,id DESC)",
                "CREATE INDEX IF NOT EXISTS run_revision ON run(document,sequence)",
                "CREATE INDEX IF NOT EXISTS export_order ON export(document,created DESC)",
                "CREATE INDEX IF NOT EXISTS decision_candidate ON decision(candidate)",
            ):
                sql(ddl)
    except Exception:
        engine.dispose()
        raise
    return engine
