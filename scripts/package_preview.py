"""Build a deterministic, allowlisted Windows x64 preview archive."""

import hashlib
import re
from pathlib import Path
from zipfile import ZipFile, ZipInfo

from scripts.offline_setup import FILES, RENAMED, frontend_assets, wheel_hashes

ROOT = Path(__file__).resolve().parents[1]
NAME = "SumRivet-preview-win-x64"
OCR = "7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2"
LICENSE = "cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30"


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def collect(root: Path) -> dict[str, bytes]:
    files: dict[str, bytes] = {}

    def include(source: str, dest: str | None = None) -> None:
        path = root / source
        if not path.resolve(strict=True).is_relative_to(root) or path.is_symlink():
            raise ValueError(source)
        files[dest or source] = path.read_bytes()

    for name in FILES:
        include(name)
    for target, source in RENAMED.items():
        include(source, target)
    for name in frontend_assets(files["frontend/dist/index.html"]):
        include(name)
    if (
        digest(files["ocr/eng.traineddata"]) != OCR
        or digest(files["notices/tessdata.txt"]) != LICENSE
    ):
        raise ValueError("Unexpected OCR assets")
    expected = wheel_hashes(files["runtime.lock"])
    for path in sorted((root / ".cache/release-wheels").glob("*.whl")):
        if not re.fullmatch(r"[a-zA-Z0-9_.+-]+\.whl", path.name):
            raise ValueError("Invalid wheel filename")
        target = "wheels/" + path.name
        include(path.relative_to(root).as_posix(), target)
        fingerprint = digest(files[target])
        if fingerprint not in expected:
            raise ValueError("Unexpected wheel: " + path.name)
        expected.remove(fingerprint)
    if expected:
        raise ValueError("Missing wheel")
    files["SHA256SUMS"] = "".join(
        f"{digest(files[n])}  {n}\n" for n in sorted(files)
    ).encode("ascii")
    return files


def build(root: Path = ROOT) -> Path:
    files = collect(root)
    tag = digest(files["SHA256SUMS"])[:12]
    directory = root / "releases"
    directory.mkdir(exist_ok=True)
    if (
        directory.resolve().parent != root
        or directory.is_symlink()
        or directory.is_junction()
    ):
        raise ValueError("Unexpected release directory")
    output = directory / f"{NAME}-{tag}.zip"
    # Repeating a build can verify the existing artifact without overwriting it.
    if not output.exists():
        with ZipFile(output, "x") as archive:
            for name in sorted(files):
                info = ZipInfo("SumRivet/" + name)
                info.create_system = 0
                archive.writestr(info, files[name])
    with ZipFile(output) as archive:
        if archive.namelist() != ["SumRivet/" + n for n in sorted(files)] or any(
            archive.read("SumRivet/" + n) != data for n, data in files.items()
        ):
            raise ValueError("Release archive verification failed")
    checksum = output.with_suffix(".zip.sha256")
    line = f"{digest(output.read_bytes())}  {output.name}\n"
    if not checksum.exists():
        with checksum.open("x", encoding="ascii", newline="\n") as file:
            file.write(line)
    if checksum.read_text(encoding="ascii") != line:
        raise ValueError("Release hash mismatch")
    return output


if __name__ == "__main__":
    print(build())
