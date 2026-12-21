"""Copy a closed, trusted v3 synthetic workspace into a new encrypted client."""

import argparse
import re
import sqlite3
from contextlib import closing
from itertools import zip_longest
from pathlib import Path

from backend.crypto import prompt, transform, unlock
from backend.db import INSERT, client_lock, database
from backend.isolation import BASE, private

# Preserve insertion order, especially for the latest run within a revision.
TABLES = {
    "settings": "singleton,tolerance",
    "document": "id,created,kind,digest,mime,state,revision,error,job,total_pages,request_key",
    "asset": "document,page,data",
    "revision": "document,sequence,fields",
    "run": "id,document,sequence,result",
    "decision": "document,candidate,revision,candidate_revision,action,reason,created",
    "export": "id,document,run,created,format",
}
READ = {
    "asset": "document,page,reveal(data,'asset',document,page)",
    "revision": "document,sequence,reveal(fields,'revision',document,sequence)",
    "run": "id,document,sequence,reveal(result,'run',id,document,sequence)",
    "decision": """document,candidate,revision,candidate_revision,action,
        reveal(reason,'decision',document,candidate,revision,candidate_revision,action,created),created""",
}


def readonly(path: Path) -> sqlite3.Connection:
    if (
        path.is_symlink()
        or not path.is_file()
        or any(
            Path(str(path) + suffix).exists() for suffix in ("-journal", "-wal", "-shm")
        )
    ):
        raise ValueError("Use a closed, standalone database.")
    return sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)


def verify_copy(old: sqlite3.Connection, path: Path, password: str) -> None:
    with closing(readonly(path)) as restored:
        restored.execute("PRAGMA trusted_schema=OFF")
        restored.execute("PRAGMA temp_store=MEMORY")
        restored.execute("BEGIN")
        if (
            restored.execute("PRAGMA user_version").fetchone() != (4,)
            or restored.execute("PRAGMA integrity_check").fetchall() != [("ok",)]
            or restored.execute("PRAGMA foreign_key_check").fetchone()
        ):
            raise ValueError("Expected an intact encrypted destination.")
        [(envelope,)] = restored.execute("SELECT key_blob FROM vault")
        cipher = unlock(password, envelope)
        restored.create_function(
            "reveal", -1, lambda *args: transform(cipher, False, *args)
        )
        for table, columns in TABLES.items():
            rows = old.execute(f"SELECT {columns} FROM {table} ORDER BY rowid")
            copy = restored.execute(
                f"SELECT {READ.get(table, columns)} FROM {table} ORDER BY rowid"
            )
            if any(a != b for a, b in zip_longest(rows, copy)):
                raise ValueError("Destination differs. No overwrite allowed.")


def copy_store(source: Path, target: Path, password: str) -> bool:
    """True for a verified new copy, False for a verified identical destination."""
    if target.is_symlink() or target.is_junction():
        raise ValueError("Unexpected destination link.")
    with closing(readonly(source)) as old:
        old.execute("PRAGMA trusted_schema=OFF")
        old.execute("PRAGMA temp_store=MEMORY")
        old.execute("BEGIN")
        if (
            old.execute("PRAGMA user_version").fetchone() != (3,)
            or old.execute("PRAGMA integrity_check").fetchall() != [("ok",)]
            or old.execute("PRAGMA foreign_key_check").fetchone()
            or {
                row[0]
                for row in old.execute(
                    "SELECT name FROM sqlite_schema WHERE type='table'"
                )
            }
            != TABLES.keys()
        ):
            raise ValueError("Expected an intact v3 workspace.")
        for table, columns in TABLES.items():
            if [
                row[1] for row in old.execute(f"PRAGMA table_info({table})")
            ] != columns.split(","):
                raise ValueError("Unexpected source columns.")
        pending = target / "pending.sqlite"
        final = target / "store.sqlite"
        if target.exists():
            if (
                pending.exists()
                or not (target / ".active").is_file()
                or not final.is_file()
            ):
                raise FileExistsError(
                    "Incomplete or unrelated destination. Choose a fresh client."
                )
            with client_lock(target):
                verify_copy(old, final, password)
            return False
        target.mkdir(exist_ok=False)
        private(target)
        with client_lock(target):
            db = database(pending, password)
            try:
                with db.begin() as conn:
                    conn.exec_driver_sql("DELETE FROM settings")
                    for table, columns in TABLES.items():
                        params = ",".join("?" for _ in columns.split(","))
                        insert = INSERT.get(
                            table, f"INSERT INTO {table} VALUES({params})"
                        )
                        for row in old.execute(
                            f"SELECT {columns} FROM {table} ORDER BY rowid"
                        ):
                            conn.exec_driver_sql(insert, row)
            finally:
                db.dispose()
            verify_copy(old, pending, password)
            pending.rename(final)
            return True


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source")
    parser.add_argument("destination")
    args = parser.parse_args()
    local = BASE / ".local"
    if any(
        not re.fullmatch("[a-z0-9_-]{1,40}", code)
        for code in (args.source, args.destination)
    ):
        parser.error("Use lowercase client codes.")
    root = local / ("client-" + args.source)
    if (
        any(p.is_symlink() or p.is_junction() for p in (local, root))
        or not (root / ".active").is_file()
    ):
        parser.error("Expected an existing local client with a workspace lock file.")
    destination = local / ("client-" + args.destination)
    if destination == root:
        parser.error("Choose a different destination client.")
    with client_lock(root):
        created = copy_store(
            root / "store.sqlite", destination, prompt(not destination.exists())
        )
    print(
        "Verified new encrypted copy."
        if created
        else "Identical encrypted copy verified. No changes."
    )
    print("The original remains plaintext.")
