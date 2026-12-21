import hashlib
from pathlib import Path
from zipfile import ZipFile

import pytest

from scripts.offline_setup import FILES, RENAMED, check_files
from scripts.smoke_preview import verify


def test_runtime_pins_are_monitored() -> None:
    root = Path(__file__).resolve().parents[1]
    pins = (root / "requirements.txt").read_text().splitlines()
    runtime = (root / "runtime.lock").read_text().splitlines()
    assert {line.split()[0] for line in runtime if line.strip()} <= set(pins)


@pytest.fixture
def manifest(tmp_path: Path) -> str:
    files = dict.fromkeys([*FILES, *RENAMED], b"demo")
    files["frontend/dist/index.html"] = (
        b'"/assets/index-a.js" "/assets/index-b.css" "/assets/sumrivet-c.svg"'
    )
    files["frontend/dist/assets/index-a.js"] = b"js"
    files["frontend/dist/assets/index-b.css"] = b"css"
    files["frontend/dist/assets/sumrivet-c.svg"] = b"<svg/>"
    files["wheels/demo.whl"] = b"wheel"
    digest = hashlib.sha256(b"wheel").hexdigest()
    files["runtime.lock"] = f"example_data==1.0 --hash=sha256:{digest}\n".encode()
    text = ""
    for name, data in files.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        text += f"{hashlib.sha256(data).hexdigest()}  {name}\n"
    (tmp_path / "SHA256SUMS").write_bytes(text.encode())
    return text


@pytest.mark.parametrize(
    "missing",
    [
        "",
        "SumRivet.cmd",
        "LICENSE.txt",
        "frontend/dist/assets/sumrivet-c.svg",
        "backend/main.py",
        "backend/crypto.py",
        "backend/recovery.py",
        "frontend/dist/assets/index-a.js",
        "wheels/demo.whl",
    ],
)
def test_incomplete_manifest(tmp_path: Path, manifest: str, missing: str) -> None:
    partial = "".join(line for line in manifest.splitlines(True) if missing not in line)
    (tmp_path / "SHA256SUMS").write_bytes(partial.encode())
    with pytest.raises(ValueError, match="manifest"):
        check_files(tmp_path)


def test_installed_preview_integrity(tmp_path: Path, manifest: str) -> None:
    lock = tmp_path / "runtime.lock"
    archive = tmp_path / "preview.zip"
    with ZipFile(archive, "w") as package:
        package.writestr("SumRivet/SHA256SUMS", manifest)
    with pytest.raises(ValueError, match="example_data"):
        verify(archive, tmp_path)
    dist = tmp_path / ".venv/Lib/site-packages/example_data-1.0.dist-info"
    dist.mkdir(parents=True)
    (dist / "METADATA").write_text(
        "Name: example-data\nVersion: 1.0\n", encoding="ascii"
    )
    verify(archive, tmp_path)
    lock.write_bytes(b"changed")
    with pytest.raises(ValueError, match="Unexpected file contents"):
        verify(archive, tmp_path)
    (tmp_path / "SHA256SUMS").write_bytes(b"")
    with pytest.raises(ValueError, match="manifest differs"):
        verify(archive, tmp_path)
