"""Build read-only, isolated Python runtime from locally installed wheels."""

import hashlib
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

from .isolation import BASE, RUNTIME, container_sid, sid_text


def prepare() -> None:
    home = Path(sys.base_prefix)
    packages = Path(sys.prefix) / "Lib" / "site-packages"
    target = RUNTIME
    target.mkdir(exist_ok=True, parents=True)
    data = BASE / ".cache" / "eng.traineddata"
    if (
        hashlib.sha256(data.read_bytes()).hexdigest()
        != "7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2"
    ):
        raise ValueError("Unexpected OCR data")
    for src in [
        home / "python.exe",
        *home.glob("*.dll"),
        data,
        BASE / "backend" / "parser.py",
        BASE / "backend" / "decode.py",
        BASE / "backend" / "xlsx_reader.py",
    ]:
        shutil.copyfile(src, target / src.name)
    (target / "python313._pth").write_text("python313.zip\nDLLs\n.\n")
    with zipfile.ZipFile(target / "python313.zip", "w") as z:
        for py in (home / "Lib").rglob("*.py"):
            rel = py.relative_to(home / "Lib")
            if rel.parts[0] not in {"test", "site-packages", "idlelib", "tkinter"}:
                z.write(py, str(rel))
    shutil.copytree(home / "DLLs", target / "DLLs", dirs_exist_ok=True)
    for pattern in [
        "PIL",
        "pillow.libs",
        "pdfplumber*",
        "pdfminer*",
        "pypdfium*",
        "tesserocr*",
        "cryptography*",
        "cffi",
        "_cffi_backend*.pyd",
        "charset_normalizer*",
        "typing_extensions.py",
    ]:
        for src in packages.glob(pattern):
            if src.is_dir():
                shutil.copytree(
                    src,
                    target / src.name,
                    dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns("__pycache__"),
                )
            else:
                shutil.copyfile(src, target / src.name)
    sid = container_sid()
    subprocess.run(
        ["icacls.exe", str(target), "/grant:r", "*" + sid_text(sid) + ":(OI)(CI)RX"],
        check=True,
    )


if __name__ == "__main__":
    prepare()
