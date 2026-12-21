"""Offline setup for a fresh extraction of the private Windows preview."""

import argparse
import hashlib
import os
import platform
import re
import shutil
import subprocess
import sys
from pathlib import Path

MODULES = "__init__ crypto recovery db decode evidence extraction gst ingest isolation main matching parser policy prepare reconciliation register review sample validation vendor_score xlsx_reader portal_excel gst_report gst_history gst_workflow gst_management gst_executive".split()
FILES = (
    "SumRivet.cmd",
    "LICENSE.txt",
    "runtime.lock",
    "KNOWN_ISSUES.md",
    "docs/GST_RULES.md",
    "frontend/dist/index.html",
    *(f"backend/{name}.py" for name in MODULES),
    *(
        f"examples/{name}.pdf"
        for name in ("invoice", "purchase-order", "offsetting-errors")
    ),
)
RENAMED = {
    "README.md": "docs/PREVIEW.md",
    "Install.cmd": "scripts/Install.cmd",
    "offline_setup.py": "scripts/offline_setup.py",
    "notices/frontend.md": "frontend/dist/.vite/license.md",
    "notices/tailwindcss.txt": "frontend/node_modules/tailwindcss/LICENSE",
    "ocr/eng.traineddata": ".cache/eng.traineddata",
    "notices/tessdata.txt": ".cache/tessdata-license.txt",
}


def frontend_assets(html: bytes) -> list[str]:
    assets = re.findall(
        r'"/(assets/(?:index-[a-zA-Z0-9_-]+\.(?:js|css)|sumrivet-[a-zA-Z0-9_-]+\.svg))"',
        html.decode(),
    )
    if sorted(Path(name).suffix for name in assets) != [".css", ".js", ".svg"]:
        raise ValueError("Unexpected frontend output")
    return ["frontend/dist/" + name for name in assets]


def wheel_hashes(lock: bytes) -> set[str]:
    expected = set(re.findall(r"--hash=sha256:([0-9a-f]{64})", lock.decode()))
    if len(expected) != len(lock.splitlines()) or not expected:
        raise ValueError("Incomplete runtime lock")
    return expected


def check_files(root: Path) -> None:
    entries: dict[str, str] = {}
    for line in (root / "SHA256SUMS").read_text(encoding="ascii").splitlines():
        expected, filename = line.split("  ", 1)
        if filename in entries:
            raise ValueError("Duplicate manifest entry")
        entries[filename] = expected
    required = set(FILES) | RENAMED.keys()
    if not required <= entries.keys():
        raise ValueError("Incomplete preview manifest")
    for filename, expected in entries.items():
        path = (root / filename).resolve(strict=True)
        if (
            not path.is_relative_to(root)
            or not path.is_file()
            or hashlib.sha256(path.read_bytes()).hexdigest() != expected
        ):
            raise ValueError(f"Unexpected file contents: {filename}")
    required.update(frontend_assets((root / "frontend/dist/index.html").read_bytes()))
    wheels = {
        name for name in entries if re.fullmatch(r"wheels/[a-zA-Z0-9_.+-]+\.whl", name)
    }
    hashes = wheel_hashes((root / "runtime.lock").read_bytes())
    if (
        entries.keys() != required | wheels
        or len(wheels) != len(hashes)
        or {entries[name] for name in wheels} != hashes
    ):
        raise ValueError("Unexpected preview manifest contents")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--register-profile",
        action="store_true",
        help="Create the dedicated Windows profile in this user account",
    )
    args = parser.parse_args()
    if (
        sys.version_info[:2] != (3, 13)
        or sys.platform != "win32"
        or platform.machine().upper() != "AMD64"
        or sys.maxsize <= 2**32
    ):
        raise SystemExit("Full CPython 3.13 x64 on Windows is required.")
    root = Path(__file__).resolve().parent
    os.chdir(root)
    check_files(root)
    if any((root / n).exists() for n in [".venv", ".cache", ".tmp", ".local"]):
        raise SystemExit(
            "Use a fresh folder for setup. For an installed copy, run SumRivet.cmd."
        )
    temp = root / ".tmp"
    temp.mkdir()
    os.environ.update(TMP=str(temp), TEMP=str(temp), PIP_CONFIG_FILE=os.devnull)
    for key in ("PYTHONHOME", "PYTHONPATH", "PIP_TARGET", "PIP_PREFIX", "PIP_USER"):
        os.environ.pop(key, None)
    subprocess.run([sys.executable, "-I", "-m", "venv", ".venv"], check=True)
    python = str(root / ".venv/Scripts/python.exe")

    def invoke(*command: str) -> None:
        subprocess.run([python, "-B", "-m", *command], check=True)

    invoke(
        "pip",
        "--isolated",
        "--disable-pip-version-check",
        "install",
        "--no-index",
        "--no-cache-dir",
        "--only-binary=:all:",
        "--require-hashes",
        "--find-links",
        "wheels",
        "-r",
        "runtime.lock",
    )
    invoke("pip", "check")
    (root / ".cache").mkdir()
    shutil.copyfile("ocr/eng.traineddata", ".cache/eng.traineddata")
    if args.register_profile:
        invoke("backend.register")
    invoke("backend.prepare")
    try:
        subprocess.run(
            [
                python,
                "-B",
                "-c",
                "from backend.isolation import verify; raise SystemExit(0 if verify() else 1)",
            ],
            check=True,
        )
    except subprocess.CalledProcessError as error:
        raise SystemExit(
            "Worker isolation unavailable. See README.md for the required Windows profile."
        ) from error
    print("Preview ready. Open SumRivet.cmd and use synthetic examples only.")


if __name__ == "__main__":
    main()
