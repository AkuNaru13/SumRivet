"""Standalone, offline M25 check. Run with the installed interpreter in isolated mode."""

import argparse
import base64
import json
import os
import re
import secrets
import shutil
import sys
import tempfile
from datetime import UTC, date, datetime
from hashlib import file_digest
from importlib.metadata import distributions
from pathlib import Path
from typing import Any

KIT = Path(__file__).resolve().parent


def require(ok: bool, reason: str) -> None:
    if not ok:
        raise ValueError(reason)


def fingerprint(path: Path) -> str:
    require(path.is_file() and not path.is_symlink(), "Expected a regular file")
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def check_install(root: Path, expected: str) -> int:
    manifest = root / "SHA256SUMS"
    require(fingerprint(manifest) == expected, "Wrong installation manifest")
    names = set()
    for line in manifest.read_text(encoding="ascii").splitlines():
        digest, name = line.split("  ", 1)
        file = root / name
        require(
            name not in names
            and file.resolve().is_relative_to(root)
            and fingerprint(file) == digest,
            "Installed file mismatch",
        )
        names.add(name)
    require(
        all(
            path.relative_to(root).as_posix() in names
            for path in (root / "backend").rglob("*")
            if path.is_file() and "__pycache__" not in path.parts
        ),
        "Unexpected backend file",
    )
    pins = (root / "runtime.lock").read_text(encoding="ascii").splitlines()
    installed = {
        re.sub(r"[-_.]+", "-", d.name.lower()): d.version
        for d in distributions(path=[str(root / ".venv/Lib/site-packages")])
    }
    for pin in pins:
        name, version = pin.split()[0].split("==")
        require(
            installed.get(re.sub(r"[-_.]+", "-", name.lower())) == version,
            "Wrong runtime version",
        )
    require(bool(pins), "Empty runtime lock")
    return len(pins)


def smoke() -> dict[str, Any]:
    from backend.ingest import unpack
    from backend.isolation import run, verify
    from backend.reconciliation import Reconcile, reconcile
    from backend.sample import sample
    from backend.validation import check

    require(verify(), "Parser isolation failed")
    fields, images = unpack(run(sample()))
    result = check(fields)
    require(
        len(images) == 1
        and result["status"] == "Failed validation"
        and "+10.00" in result["checks"][-1]["detail"],
        "Seeded invoice discrepancy missed",
    )

    def encoded(name: str) -> str:
        return base64.b64encode((KIT / name).read_bytes()).decode("ascii")

    data = reconcile(
        Reconcile.model_validate(
            {
                "form": "GSTR-2B",
                "statementFormat": "xlsx",
                "registerFormat": "xlsx",
                "statement": encoded("gstr2b.xlsx"),
                "register": encoded("register.xlsx"),
            }
        )
    )
    require(
        data["counts"]
        == {
            "Exact": 1,
            "Mismatch": 2,
            "Review": 3,
            "Register only": 1,
            "Statement only": 1,
        },
        "Workbook result mismatch",
    )
    return data


def seed(folder: Path, data: dict[str, Any], phrase: str) -> Path:
    from backend.db import INSERT, client_lock, database
    from backend.gst_history import entries, save
    from backend.gst_workflow import Update, append
    from backend.isolation import private
    from backend.recovery import backup
    from backend.sample import sample

    source = folder / "client-seed"
    private(source)
    password = secrets.token_urlsafe(32)
    with client_lock(source):
        engine = database(source / "store.sqlite", password)
        try:
            require(save(engine, data, True).status_code == 201, "History save failed")
            with engine.begin() as c:
                c.exec_driver_sql(
                    "INSERT INTO document(id,created,kind,digest,mime,state,job,request_key) VALUES('pilot','demo','invoice','demo','application/pdf','review','job','key')"
                )
                c.exec_driver_sql(INSERT["asset"], ("pilot", 0, sample()))
                [entry] = entries(c)
                update = Update(
                    version=0,
                    reviewer="Pilot",
                    note="Synthetic review",
                    status="In review",
                    due="",
                )
                require(
                    append(c, entry["id"], 0, update).status_code == 201,
                    "Case save failed",
                )
        finally:
            engine.dispose()
    return backup(folder, "seed", "transfer", password, phrase)


def recover(folder: Path, phrase: str, data: dict[str, Any]) -> None:
    from backend.db import database
    from backend.gst_history import entries
    from backend.gst_management import management, workbook
    from backend.gst_workflow import timeline
    from backend.recovery import restore
    from backend.sample import sample

    password = secrets.token_urlsafe(32)
    target = restore(folder, "transfer", "recovered", password, phrase)
    engine = database(target / "store.sqlite", password)
    try:
        with engine.begin() as c:
            [entry] = entries(c)
            require(entry["counts"] == data["counts"], "Wrong saved counts")
            [event] = timeline(c, entry["id"], 0)
            require(
                event.note == "Synthetic review" and event.reviewer == "Pilot",
                "Wrong case",
            )
            require(
                c.exec_driver_sql(
                    "SELECT reveal(data,'asset',document,page) FROM asset"
                ).scalar_one()
                == sample(),
                "Wrong original",
            )
            today = date.today()
            require(
                workbook(management(c, today.replace(day=1), today)).startswith(b"PK"),
                "Report failed",
            )
    finally:
        engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("source", "recover", "rehearse"))
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--sha256")
    args = parser.parse_args()
    root = Path.cwd().resolve()
    require(
        sys.flags.isolated == 1
        and sys.flags.dont_write_bytecode == 1
        and Path(sys.prefix).resolve() == root / ".venv",
        "Use the installed interpreter with -I -B",
    )
    bound = json.loads((KIT / "release.json").read_text(encoding="ascii"))
    count = check_install(root, bound["manifest"])
    for name in ("register.xlsx", "gstr2b.xlsx"):
        require(fingerprint(KIT / name) == bound[name], "Fixture mismatch")
    sys.path.insert(0, str(root))
    from backend.crypto import prompt
    from backend.isolation import private

    temp = root / ".tmp"
    require(
        temp.is_dir() and not temp.is_junction() and not temp.is_symlink(),
        "Unexpected temp folder",
    )
    os.environ.update(TMP=str(temp), TEMP=str(temp))
    data = smoke()
    phrase = (
        secrets.token_urlsafe(32)
        if args.mode == "rehearse"
        else prompt(args.mode == "source", recovery=True)
    )
    output = temp / ("pilot-" + secrets.token_hex(6))
    output.mkdir()
    private(output)
    with tempfile.TemporaryDirectory(dir=temp) as scratch:
        folder = Path(scratch)
        private(folder)
        if args.mode == "recover":
            incoming = args.archive
            if (
                not incoming
                or not args.sha256
                or incoming.stat().st_size > 16 * 1024 * 1024
                or fingerprint(incoming) != args.sha256.lower()
            ):
                raise ValueError("Use only the verified synthetic handoff")
            archive = folder / "backup-transfer.srb"
            shutil.copyfile(incoming, archive)
            require(fingerprint(archive) == args.sha256.lower(), "Changed handoff")
        else:
            archive = seed(folder, data, phrase)
        digest = fingerprint(archive)
        if args.mode == "source":
            archive.rename(output / "transfer.srb")
        else:
            recover(folder, phrase, data)
        evidence = {
            "build": bound["manifest"],
            "mode": args.mode,
            "at": datetime.now(UTC).isoformat(),
            "windowsBuild": sys.getwindowsversion().build,
            "python": sys.version.split()[0],
            "runtimePins": count,
            "isolation": True,
            "seededErrorDetected": True,
            "workbookCounts": data["counts"],
            "archiveSha256": digest,
            "recovered": args.mode != "source",
            "independentSignoff": "required",
        }
        with (output / "result.json").open("x", encoding="ascii") as f:
            json.dump(evidence, f, indent=2)
        print("Local checks passed. Review required.", output.name, digest)


if __name__ == "__main__":
    try:
        main()
    except Exception:  # noqa: BLE001 - keep local details out of evidence
        raise SystemExit(
            "Verification stopped. Check package, isolated installation, credentials and test fixture. No sign-off."
        ) from None
