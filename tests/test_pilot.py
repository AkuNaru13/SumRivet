"""M25 release-binding, recovery independence simulation and load result checks."""

import sqlite3
from contextlib import closing
from pathlib import Path
from zipfile import ZipFile

import pytest

from backend import crypto, recovery
from backend.reconciliation import Reconcile, reconcile
from scripts.pilot_load import stats, verify_rows
from scripts.pilot_package import collect_kit
from scripts.pilot_verify import check_install, fingerprint, recover, seed
from tests.test_gst_history import EXAMPLE


def test_result_contract() -> None:
    rows = [
        {
            "book": {"number": f"N-{i:06}"},
            "portal": {"number": f"N-{i:06}"},
            "status": status,
        }
        for i, status in enumerate(["Exact", "Mismatch"])
    ]
    verify_rows(rows[::-1], 2)
    with pytest.raises(ValueError):
        verify_rows(rows[:1], 2)
    with pytest.raises(ValueError):
        verify_rows([rows[0], rows[0]], 2)
    with pytest.raises(ValueError):
        verify_rows([rows[0], {**rows[1], "status": "Exact"}], 2)
    assert stats([0.01] * 19 + [0.21]) == {"requests": 20, "p95Ms": 10, "maxMs": 210}


def test_manifest_check(tmp_path: Path) -> None:
    manifest = tmp_path / "SHA256SUMS"
    pin = tmp_path / "runtime.lock"
    pin.write_text("demo==1\n")
    manifest.write_text(f"{fingerprint(pin)}  runtime.lock\n")
    expected = fingerprint(manifest)
    with pytest.raises(ValueError, match="runtime version"):
        check_install(tmp_path, expected)
    with pytest.raises(ValueError, match="manifest"):
        check_install(tmp_path, "bad")
    meta = tmp_path / ".venv/Lib/site-packages/demo-1.dist-info"
    meta.mkdir(parents=True)
    (meta / "METADATA").write_text("Name: demo\nVersion: 1\n")
    assert check_install(tmp_path, expected) == 1
    pin.write_text("demo==2\n")
    with pytest.raises(ValueError, match="Installed file mismatch"):
        check_install(tmp_path, expected)


def test_kit_allowlist(tmp_path: Path) -> None:
    candidate = tmp_path / "candidate.zip"
    with ZipFile(candidate, "x") as z:
        z.writestr("SumRivet/SHA256SUMS", "synthetic")
    items = collect_kit(candidate)
    assert set(items) == {
        "verify_pilot.py",
        "START.md",
        "REVIEW.md",
        "LICENSE.txt",
        "register.xlsx",
        "gstr2b.xlsx",
        "release.json",
    }
    assert fingerprint(candidate).encode() in items["release.json"]


def test_source_windows_envelope_unavailable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "origin"
    target = tmp_path / "destination"
    source.mkdir()
    target.mkdir()
    data = reconcile(Reconcile.model_validate(EXAMPLE))
    phrase = "synthetic recovery rehearsal only"
    archive = seed(source, data, phrase)
    with closing(sqlite3.connect(source / "client-seed/store.sqlite")) as db:
        envelope = db.execute("SELECT key_blob FROM vault").fetchone()[0]
    (target / archive.name).write_bytes(archive.read_bytes())
    original = crypto.workspace_key
    used: list[bytes] = []

    def new_profile(password: str, blob: bytes) -> bytes:
        assert blob != envelope, "Tried to use original DPAPI envelope"
        used.append(blob)
        return original(password, blob)

    monkeypatch.setattr(crypto, "workspace_key", new_profile)
    monkeypatch.setattr(recovery, "workspace_key", new_profile)
    recover(target, phrase, data)
    assert used and len(set(used)) == 1
    assert fingerprint(archive) == fingerprint(target / archive.name)
