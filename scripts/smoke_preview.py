"""Check an offline installation against the release ZIP without starting the app."""

import re
import sys
from importlib.metadata import distributions
from pathlib import Path
from zipfile import ZipFile

from scripts.offline_setup import check_files


def verify(archive: Path, root: Path) -> None:
    root = root.resolve()
    with ZipFile(archive) as package:
        if (
            package.read(
                "SumRivet/SHA256SUMS"
                if "SumRivet/SHA256SUMS" in package.namelist()
                else "InvoiceGuard/SHA256SUMS"
            )
            != (root / "SHA256SUMS").read_bytes()
        ):
            raise ValueError("Installed manifest differs from the archive")
    check_files(root)
    installed = {
        re.sub(r"[-_.]+", "-", d.name).lower(): d.version
        for d in distributions(path=[str(root / ".venv/Lib/site-packages")])
    }
    pins = (root / "runtime.lock").read_text(encoding="ascii").splitlines()
    for pin in pins:
        name, version = pin.split()[0].split("==")
        if installed.get(re.sub(r"[-_.]+", "-", name).lower()) != version:
            raise ValueError(f"Missing or incorrect installation of {name}")
    print(f"Installed files match the manifest and all {len(pins)} runtime pins match.")


if __name__ == "__main__":
    verify(Path(sys.argv[1]), Path(sys.argv[2]))
