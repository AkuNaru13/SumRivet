"""Offline portable v4 backup and fresh-copy recovery. Never replace a workspace."""

import argparse
import os
import re
import secrets
import sqlite3
from contextlib import closing
from hashlib import file_digest, sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import BinaryIO

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from backend.crypto import prompt, protect_key, transform, workspace_key, wrap
from backend.db import client_lock
from backend.isolation import BASE, private

REQUIRED = {
    "settings",
    "document",
    "vault",
    "export",
    "asset",
    "revision",
    "run",
    "decision",
}
PAYLOADS = {
    "asset": ("data,'asset',document,page",),
    "revision": ("fields,'revision',document,sequence",),
    "run": ("result,'run',id,document,sequence",),
    "decision": (
        "reason,'decision',document,candidate,revision,candidate_revision,action,created",
    ),
    "policy_version": ("payload,'policy',version,created",),
    "gst_snapshot": ("summary,'gst-index-1',id", "payload,'gst-snapshot-1',id"),
    "gst_event": ("payload,'gst-event-1',snapshot,position,version",),
    "gst_sla": ("payload,'gst-sla-1',version",),
}


def regular(path: Path) -> None:
    if (
        path.is_symlink()
        or path.is_junction()
        or not path.is_file()
        or path.stat().st_nlink != 1
    ):
        raise ValueError("Expected a standalone local file.")


def digest(path: Path) -> str:
    regular(path)
    with path.open("rb") as f:
        return file_digest(f, "sha256").hexdigest()


def verify(path: Path, password: str, *, recovered: bytes | None = None) -> bytes:
    regular(path)
    for suffix in ("-journal", "-wal", "-shm"):
        side = path.with_name(path.name + suffix)
        if side.exists() or side.is_symlink():
            raise ValueError(
                "Close the launcher and recover any interrupted transactions first."
            )
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        sql = db.execute
        sql("PRAGMA trusted_schema=OFF")
        sql("PRAGMA temp_store=MEMORY")
        sql("BEGIN")
        tables = {
            row[0] for row in sql("SELECT name FROM sqlite_schema WHERE type='table'")
        }
        if (
            sql("PRAGMA user_version").fetchone() != (4,)
            or not REQUIRED <= tables <= REQUIRED | PAYLOADS.keys()
            or sql(
                "SELECT 1 FROM sqlite_schema WHERE type IN ('view','trigger')"
            ).fetchone()
            or sql("PRAGMA integrity_check").fetchall() != [("ok",)]
            or sql("PRAGMA foreign_key_check").fetchone()
            or sql("SELECT singleton FROM settings").fetchall() != [(1,)]
        ):
            raise ValueError("Unsupported or damaged workspace.")
        [(envelope,)] = sql("SELECT key_blob FROM vault")
        key = recovered if recovered is not None else workspace_key(password, envelope)
        cipher = AESGCM(key)
        for table in tables & PAYLOADS.keys():
            for fields in PAYLOADS[table]:
                for value, *identity in sql(f"SELECT {fields} FROM {table}"):
                    if (
                        not isinstance(value, bytes)
                        or transform(cipher, False, value, *identity) is None
                    ):
                        raise ValueError("Invalid encrypted value.")

    return key


def location(root: Path, prefix: str, code: str) -> Path:
    if not re.fullmatch("[a-z0-9_-]{1,40}", code):
        raise ValueError("Invalid local code.")
    folder = root / (prefix + code)
    if (
        root.is_symlink()
        or root.is_junction()
        or folder.is_symlink()
        or folder.is_junction()
    ):
        raise ValueError("Unexpected storage link.")
    return folder


MAGIC = b"SRBACK01"
CHUNK = 1024 * 1024
HEADER = len(MAGIC) + 16 + 8 + 8


def check_passwords(password: str, recovery: str) -> None:
    if len(recovery.strip()) < 16 or recovery.strip() == password.strip():
        raise ValueError(
            "Use a distinct recovery passphrase of at least 16 characters."
        )


def encode(original: Path, archive: Path, key: bytes, recovery: str) -> None:
    # Each archive has an independent salt. Frame zero protects the key and digest.
    size = original.stat().st_size
    salt, prefix = secrets.token_bytes(16), secrets.token_bytes(8)
    header = MAGIC + salt + prefix + size.to_bytes(8)
    cipher = wrap(recovery, salt)
    with original.open("rb") as src, archive.open("xb") as dst:
        dst.write(header)
        dst.write(
            cipher.encrypt(
                prefix + bytes(4), key + bytes.fromhex(digest(original)), header
            )
        )
        index = 1
        while block := src.read(CHUNK):
            dst.write(cipher.encrypt(prefix + index.to_bytes(4), block, header))
            index += 1
        dst.flush()
        os.fsync(dst.fileno())


def decode(archive: Path, recovery: str, out: BinaryIO | None = None) -> bytes:
    regular(archive)
    with archive.open("rb") as src:
        header = src.read(HEADER)
        size = int.from_bytes(header[-8:])
        frames = (size + CHUNK - 1) // CHUNK
        if (
            len(header) != HEADER
            or not header.startswith(MAGIC)
            or not 0 < frames < 2**32
            or os.fstat(src.fileno()).st_size != HEADER + 80 + size + 16 * frames
        ):
            raise ValueError("Incomplete or unsupported backup.")
        prefix = header[-16:-8]
        cipher = wrap(recovery, header[8:24])
        metadata = cipher.decrypt(prefix + bytes(4), src.read(80), header)
        check = sha256()
        for index in range(1, frames + 1):
            length = min(size, CHUNK)
            block = cipher.decrypt(
                prefix + index.to_bytes(4), src.read(length + 16), header
            )
            check.update(block)
            if out is not None:
                out.write(block)
            size -= length
        if src.read(1) or check.digest() != metadata[32:]:
            raise ValueError("Backup verification failed.")
        return metadata[:32]


def backup(
    root: Path, source: str, destination: str, password: str, recovery: str
) -> Path:
    check_passwords(password, recovery)
    origin = location(root, "client-", source)
    archive = location(root, "backup-", destination).with_suffix(".srb")
    if archive.exists() or archive.is_symlink() or (origin / "pending.sqlite").exists():
        raise ValueError("Use a complete workspace and an unused backup name.")
    regular(origin / ".active")
    with client_lock(origin), TemporaryDirectory(dir=root) as temp:
        staging = Path(temp)
        private(staging)
        original = origin / "store.sqlite"
        key = verify(original, password)
        pending = staging / "backup.pending"
        encode(original, pending, key, recovery)
        if decode(pending, recovery) != key:
            raise ValueError("Failed to verify backup.")
        # Windows rename fails if a destination has appeared since preflight.
        pending.rename(archive)
    return archive


def restore(
    root: Path, source: str, destination: str, password: str, recovery: str
) -> Path:
    check_passwords(password, recovery)
    archive = location(root, "backup-", source).with_suffix(".srb")
    target = location(root, "client-", destination)
    if target.exists():
        raise ValueError("Use a fresh destination.")
    regular(archive)
    with TemporaryDirectory(dir=root) as temp:
        staging = Path(temp)
        private(staging)
        pending = staging / "pending.sqlite"
        with pending.open("xb") as dst:
            key = decode(archive, recovery, dst)
            dst.flush()
            os.fsync(dst.fileno())
        verify(pending, password, recovered=key)
        with closing(sqlite3.connect(pending)) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("PRAGMA temp_store=MEMORY")
            with db:
                db.execute("UPDATE vault SET key_blob=?", (protect_key(password, key),))
        if verify(pending, password) != key:
            raise ValueError("Cannot verify restored workspace.")
        # Publish only a complete, verified directory. Never expose an empty
        # client name to the launcher, even if the process exits mid-restore.
        complete = staging / "verified"
        complete.mkdir()
        private(complete)
        pending.rename(complete / "store.sqlite")
        with client_lock(complete):
            pass
        if (
            complete.resolve().parent.parent != root.resolve()
            or target.resolve().parent != root.resolve()
        ):
            raise ValueError("Unexpected recovery directory.")
        complete.rename(target)
    return target


def main() -> None:
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=("backup", "restore"))
    cli.add_argument("source")
    cli.add_argument("destination")
    args = cli.parse_args()
    restoring = args.action == "restore"
    try:
        root = BASE / ".local"
        private(root)
        password = prompt(restoring)
        recovery = prompt(not restoring, recovery=True)
        if restoring:
            restore(root, args.source, args.destination, password, recovery)
            print("Verified fresh workspace. Original and backup unchanged.")
        else:
            path = backup(root, args.source, args.destination, password, recovery)
            print("Verified backup:", path.name, "SHA-256", digest(path))
    except (OSError, ValueError, RuntimeError, sqlite3.Error, InvalidTag, EOFError):
        cli.error(
            "Recovery operation stopped. Check credentials, closed source, integrity, free space and unused destination. Originals preserved."
        )


if __name__ == "__main__":
    main()
