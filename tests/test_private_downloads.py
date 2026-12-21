"""Synthetic security regressions for v4, file protection and Git exclusions."""

import os
import subprocess
from pathlib import Path

import pytest
import win32security as security  # type: ignore[import-untyped]

from backend.isolation import private
from backend.main import DOWNLOAD, DOWNLOAD_MAGIC, DOWNLOAD_TYPES
from tests.test_gst_history import BINARY, workspace

DATA = b"synthetic-private-bytes\x00\xff"


def test_download_roundtrip_and_workspace_binding(tmp_path: Path) -> None:
    with workspace(tmp_path, True) as client:
        for kind in DOWNLOAD_TYPES:
            url = DOWNLOAD + "?extension=" + kind
            response = client.post(url, content=DATA, headers=BINARY)
            assert response.status_code == 200
            assert response.headers["cache-control"] == "no-store"
            assert response.headers["content-disposition"].endswith('.srex"')
            sealed = response.content
            assert sealed.startswith(DOWNLOAD_MAGIC) and DATA not in sealed
            assert client.post(url, content=DATA, headers=BINARY).content != sealed
            reopened = client.post(DOWNLOAD, content=sealed, headers=BINARY)
            assert reopened.content == DATA
            assert reopened.headers["content-disposition"].endswith("." + kind + '"')
        for bad in (sealed[:-1], sealed[1:], sealed + b"x", DATA, b""):
            refused = client.post(DOWNLOAD, content=bad, headers=BINARY)
            assert refused.status_code == 422
            assert DATA not in refused.content
    with workspace(tmp_path, True) as client:
        assert client.post(DOWNLOAD, content=sealed, headers=BINARY).content == DATA
    with workspace(tmp_path / "other", True) as client:
        assert client.post(DOWNLOAD, content=sealed, headers=BINARY).status_code == 422


def test_export_guards(tmp_path: Path) -> None:
    url = DOWNLOAD + "?extension=pdf"
    with workspace(tmp_path) as client:
        assert client.post(url, content=DATA, headers=BINARY).status_code == 409
    with workspace(tmp_path, True) as client:
        assert client.post(url, content=DATA).status_code == 415
        for ext in ("exe", "../file", "pdf.exe", "srex"):
            assert (
                client.post(
                    DOWNLOAD, params={"extension": ext}, headers=BINARY, content=DATA
                ).status_code
                == 422
            )
        assert (
            client.post(
                url,
                headers={**BINARY, "Content-Length": str(65 * 1024**2)},
                content=DATA,
            ).status_code
            == 413
        )
        del client.headers["X-CSRF-Token"]
        assert client.post(url, headers=BINARY, content=DATA).status_code == 403
        client.cookies.clear()
        assert client.post(url, headers=BINARY, content=DATA).status_code == 401


def test_private_file_and_link_refusal(tmp_path: Path) -> None:
    store = tmp_path / "store.sqlite"
    store.write_bytes(DATA)
    private(store, existing_file=True)
    acl = security.GetNamedSecurityInfo(str(store), 1, 4).GetSecurityDescriptorDacl()
    assert acl.GetAceCount() == 2 and store.read_bytes() == DATA
    os.link(store, tmp_path / "other")
    with pytest.raises(ValueError):
        private(store, existing_file=True)


def test_sensitive_paths_ignored() -> None:
    names = [
        "test_invoices/fixture.pdf",
        "backup-test.srb",
        "example.srex",
        "example.srgst",
        "SumRivet_AuditPack_test.zip",
        "sumrivet-r1.json",
        "SumRivet-executive-test.pdf",
        "SumRivet-test.xlsx",
        "original.jpeg",
        "original (1).pdf",
    ]
    assert set(
        subprocess.check_output(
            ["git", "check-ignore", "--no-index", "--", *names], text=True
        ).splitlines()
    ) == set(names)


def test_git_scan_staged_and_force_added(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from scripts.check_history import main

    monkeypatch.chdir(tmp_path)
    subprocess.run(["git", "init", "--quiet"], check=True)
    Path(".gitignore").write_text("*.srex\n")
    sample = Path("settings.txt")
    sample.write_text('api_key="' + "x" * 20 + '"')
    subprocess.run(["git", "add", "settings.txt", ".gitignore"], check=True)
    sample.write_text("clean working copy")
    with pytest.raises(SystemExit) as check:
        main()
    assert check.value.code == 1
    subprocess.run(["git", "add", "settings.txt"], check=True)
    main()
    Path("example.srex").write_bytes(DATA)
    subprocess.run(["git", "add", "-f", "example.srex"], check=True)
    with pytest.raises(SystemExit, match="project exclusions"):
        main()
