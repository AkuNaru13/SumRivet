"""Materialize the fixed synthetic challenge, never overwriting existing files."""

import argparse
import hashlib
import json
from pathlib import Path

from tests.unseen_100 import LAYOUTS, SCANS, generate


def filename(i: int) -> str:
    layout = LAYOUTS[i // 5]
    ext = "jpg" if layout in SCANS else "pdf"
    return f"{i + 1:03}-{layout}.{ext}"


def write_cases(folder: Path, count: int, *, fresh: int = 0) -> None:
    if not 1 <= count <= 100:
        raise ValueError("The frozen challenge contains 100 cases.")
    folder.mkdir(parents=True, exist_ok=False)
    manifest = {}
    for i in range(count):
        data, truth = generate(i, fresh=fresh)
        name = filename(i)
        with (folder / name).open("xb") as output:
            output.write(data)
        manifest[name] = {"sha256": hashlib.sha256(data).hexdigest(), "truth": truth}
    with (folder / "manifest.json").open("x", encoding="utf8") as out:
        json.dump(manifest, out, indent=2)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--count", type=int, default=100)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--fresh",
        type=int,
        nargs="?",
        const=1,
        default=0,
        choices=range(1, 101),
        help="Generate or verify a numbered variation of the 20 layouts",
    )
    args = parser.parse_args()
    write_cases(args.output, args.count, fresh=args.fresh)
    print(f"Generated {args.count} synthetic documents in {args.output}")
