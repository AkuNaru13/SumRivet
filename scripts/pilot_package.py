"""Build an unsigned companion kit with only named, synthetic resources."""

import argparse
import json
from pathlib import Path
from zipfile import ZipFile, ZipInfo

from scripts.package_preview import ROOT, build, digest


def collect_kit(archive: Path) -> dict[str, bytes]:
    with ZipFile(archive) as package:
        manifest = digest(package.read("SumRivet/SHA256SUMS"))
    files = {
        "verify_pilot.py": (ROOT / "scripts/pilot_verify.py").read_bytes(),
        "START.md": (ROOT / "docs/PILOT_GUIDE.md").read_bytes(),
        "REVIEW.md": (ROOT / "docs/PILOT_REVIEW.md").read_bytes(),
        "LICENSE.txt": (ROOT / "LICENSE.txt").read_bytes(),
    }
    binding = {
        "manifest": manifest,
        "archive": archive.name,
        "sha256": digest(archive.read_bytes()),
    }
    for name in ("register.xlsx", "gstr2b.xlsx"):
        files[name] = (ROOT / "examples/gst" / name).read_bytes()
        binding[name] = digest(files[name])
    files["release.json"] = json.dumps(binding, indent=2, sort_keys=True).encode(
        "ascii"
    )
    return files


def kit(archive: Path) -> Path:
    files = collect_kit(archive)
    files["SHA256SUMS"] = "".join(
        f"{digest(files[n])}  {n}\n" for n in sorted(files)
    ).encode("ascii")
    tag = digest(files["SHA256SUMS"])[:12]
    path = archive.parent / f"SumRivet-M25-verification-{tag}.zip"
    if path.is_symlink() or path.with_suffix(".zip.sha256").is_symlink():
        raise ValueError("Unexpected link")
    if not path.exists():
        with ZipFile(path, "x") as package:
            for name, data in sorted(files.items()):
                info = ZipInfo("Verification/" + name)
                info.create_system = 0
                package.writestr(info, data)
    with ZipFile(path) as package:
        if package.namelist() != ["Verification/" + n for n in sorted(files)] or any(
            package.read("Verification/" + n) != data for n, data in files.items()
        ):
            raise ValueError("Different kit contents")
    checksum = path.with_suffix(".zip.sha256")
    line = f"{digest(path.read_bytes())}  {path.name}\n"
    if not checksum.exists():
        with checksum.open("x", encoding="ascii", newline="\n") as output:
            output.write(line)
    if checksum.read_text(encoding="ascii") != line:
        raise ValueError("Kit digest mismatch")
    return path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pair", action="store_true", help="Print both archive paths")
    args = parser.parse_args()
    archive = build()
    if args.pair:
        print(archive)
    print(kit(archive))
