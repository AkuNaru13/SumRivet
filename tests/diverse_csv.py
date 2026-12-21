"""Run the existing challenge scorer against the materialized synthetic inputs."""

import argparse
import csv
import hashlib
import json
from decimal import Decimal
from pathlib import Path
from typing import Any

from backend.extraction import EXTRACTION_VERSION
from backend.ingest import unpack
from backend.isolation import run, verify
from backend.validation import check
from scripts.generate_diverse_benchmark import filename
from tests.unseen_100 import generate, score


def evaluate(
    i: int, truth: dict[str, tuple[str, int]], fields: dict[str, Any]
) -> dict[str, Any]:
    row = score(i, truth, fields, check(fields))
    unsupported = sorted(
        k
        for k, f in fields.items()
        if f.get("raw") not in (None, "")
        and (
            k not in truth
            or not f.get("page")
            or not f.get("box")
            or f.get("status") not in ("native", "ocr")
        )
    )
    row.update(
        extraction_version=EXTRACTION_VERSION,
        amount_correct=Decimal(row["amount_hits"]) / row["amounts"],
        line_items_found=row["line_hits"],
        line_items_expected=row["lines"],
        validated=row["status"] == "Validated",
        correct=row["case"] == "balanced",
        invented_values=len(unsupported),
        unsupported_keys=" ".join(unsupported),
    )
    return row


def load_cases(
    folder: Path, *, fresh: int = 0
) -> list[tuple[bytes, dict[str, tuple[str, int]], str]]:
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf8"))
    if not isinstance(manifest, dict) or not 1 <= len(manifest) <= 100:
        raise ValueError("Invalid challenge manifest")
    cases = []
    for i in range(len(manifest)):
        name = filename(i)
        expected, truth = generate(i, fresh=fresh)
        data = (folder / name).read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        if data != expected or manifest.get(name) != {
            "sha256": digest,
            "truth": {k: list(v) for k, v in truth.items()},
        }:
            raise ValueError(f"Changed synthetic case or answers: {name}")
        cases.append((data, truth, digest))
    return cases


def benchmark(folder: Path, output: Path, *, fresh: int = 0) -> None:
    cases = load_cases(folder, fresh=fresh)
    if not verify():
        raise RuntimeError("Worker isolation unavailable")
    with output.open("x", encoding="utf8", newline="") as out:
        for i, (data, truth, digest) in enumerate(cases):
            fields, _ = unpack(run(data))
            row = evaluate(i, truth, fields)
            row["sha256"] = digest
            if i == 0:
                writer = csv.DictWriter(out, fieldnames=list(row))
                writer.writeheader()
            writer.writerow(row)
            out.flush()
            if (i + 1) % 10 == 0:
                print(f"{i + 1}/{len(cases)}", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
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
    benchmark(args.input, args.output, fresh=args.fresh)
