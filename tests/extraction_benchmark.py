"""Synthetic PDF extraction baseline. Run locally, without user files or downloads."""

import argparse
import json
import time
from collections import Counter
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas

from backend.ingest import unpack
from backend.isolation import run, verify
from backend.validation import check

LAYOUTS = (
    "plain",
    "pipes",
    "compact",
    "reordered",
    "continuation",
    "repeat",
    "serial",
    "unfamiliar",
    "scan",
    "tilted",
)
VARIANTS = ("clean", "total", "tax", "line", "missing")


def fixture(layout: str, variant: str) -> tuple[bytes, dict[str, str]]:
    """Render labelled truth independently of the extractor and validation math."""
    qty = VARIANTS.index(variant) + 1
    base = Decimal(950 + qty * 50)
    component = base * Decimal("0.09")
    number = f"RB-{LAYOUTS.index(layout):02d}-{qty:03d}"
    expected = {
        "number": number,
        "base": str(base),
        "cgst": str(component + (10 if variant == "tax" else 0)),
        "sgst": str(component),
        "igst": "0",
        "tax": str(component * 2),
        "total": str(base + component * 2 + (10 if variant == "total" else 0)),
    }
    rows = [
        ["Paper pad", "4820", "2", "500", "50", "950"],
        [
            "Blue file",
            "4819",
            str(qty),
            "50",
            "0",
            str(qty * 50 + (10 if variant == "line" else 0)),
        ],
    ]
    columns = ["description", "hsn", "quantity", "price", "discount", "base"]
    for i, row in enumerate(rows):
        expected.update(
            {f"line.{i}.{key}": cell for key, cell in zip(columns, row, strict=True)}
        )
    party = [
        f"Invoice No: {number}",
        "Invoice Date: 2026-12-01",
        "Supplier: River Books",
        "Supplier GSTIN: 27ABCDE1234F1Z0",
        "Buyer: Paper Mill",
        "Currency: INR",
    ]
    if layout == "compact":
        party = [" | ".join(party[:2]), " | ".join(party[2:4]), " | ".join(party[4:])]
    labels = ["Description", "HSN", "Qty", "Rate", "Discount", "Amount"]
    if layout == "reordered":
        for cells in [labels, *rows]:
            cells[1], cells[3] = cells[3], cells[1]
    if layout == "unfamiliar":
        labels[0] = "Material details"
    if layout == "serial":
        labels.insert(0, "S.No")
        for i, cells in enumerate(rows, 1):
            cells.insert(0, str(i))
    separator = " " if layout in ("plain", "scan", "tilted") else " | "
    header, first, second = [separator.join(line) for line in [labels, *rows]]
    if variant == "missing":
        del expected["igst"]
    totals = [
        label + ": " + expected[key]
        for key, label in (
            ("base", "Subtotal"),
            ("cgst", "CGST"),
            ("sgst", "SGST"),
            ("igst", "IGST"),
            ("tax", "Total tax"),
            ("total", "Grand total"),
        )
        if key in expected
    ]
    pages = [[*party, header, first, second, *totals]]
    if layout in ("repeat", "continuation"):
        pages = [
            [*party, header, first],
            ([header] if layout == "repeat" else []) + [second, *totals],
        ]
    buf = BytesIO()
    pdf = Canvas(buf, pagesize=(600, 660), invariant=1)
    for lines in pages:
        if layout in ("scan", "tilted"):
            image = Image.new("L", (1200, 1320), 255)
            ImageDraw.Draw(image).multiline_text(
                (60, 55),
                "\n".join(lines),
                font=ImageFont.truetype("arial.ttf", 32),
                fill=0,
                spacing=28,
            )
            if layout == "tilted":
                image = image.rotate(2, fillcolor=255)
            pdf.drawImage(ImageReader(image), 0, 0, 600, 660)
        else:
            for i, text in enumerate(lines):
                pdf.drawString(20, 620 - 27 * i, text)
        pdf.showPage()
    pdf.save()
    return buf.getvalue(), expected


def score(
    layout: str, variant: str, expected: dict[str, str], fields: dict[str, Any]
) -> Counter[str]:
    """Match by printed row position. Missing predictions stay in denominators."""
    exact = set()
    for key, value in expected.items():
        f = fields.get(key, {})
        second = (
            layout in ("repeat", "continuation")
            and key != "number"
            and not key.startswith("line.0.")
        )
        method = "ocr" if layout in ("scan", "tilted") else "native"
        if (
            f.get("raw") == value
            and f.get("page") == (2 if second else 1)
            and f.get("status") == method
            and f.get("box")
        ):
            exact.add(key)
    amounts = {
        k
        for k in expected
        if k.split(".")[-1]
        in ("price", "discount", "base", "cgst", "sgst", "igst", "tax", "total")
    }
    lines = sum(
        all(k in exact for k in expected if k.startswith(f"line.{i}."))
        for i in range(2)
    )
    result = check(fields)
    status = result["status"]
    error = variant in ("line", "tax", "total")
    error_key = "line.1.base" if variant == "line" else variant
    must_review = variant != "clean" or layout in ("scan", "tilted")
    return Counter(
        documents=1,
        expected_lines=2,
        correct_lines=lines,
        proposed_lines=sum(
            k.endswith(".description") and bool(f.get("raw")) for k, f in fields.items()
        ),
        amounts=len(amounts),
        correct_amounts=len(amounts & exact),
        exact=len(exact),
        expected=len(expected),
        errors=int(error),
        detected=int(
            error
            and any(
                c["key"] == error_key and c["status"] == "failed"
                for c in result["checks"]
            )
        ),
        false_pass=int(must_review and status == "Validated"),
        unexpected_igst=int(
            variant == "missing" and fields.get("igst", {}).get("raw") is not None
        ),
        review=int(status == "Needs review"),
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--smoke", action="store_true", help="20 installation cases")
    parser.add_argument(
        "--gate", action="store_true", help="Require both M13 accuracy thresholds"
    )
    parser.add_argument(
        "--input", type=Path, help="Generated diverse benchmark directory"
    )
    parser.add_argument("--output", type=Path, help="New per-invoice CSV")
    args = parser.parse_args()
    if args.input or args.output:
        if not args.input or not args.output or args.smoke or args.gate:
            parser.error("Use --input and --output together without --smoke or --gate.")
        from tests.diverse_csv import benchmark

        benchmark(args.input, args.output)
        return
    if args.gate and args.smoke:
        parser.error("Use the full corpus to evaluate M13 thresholds.")
    if not verify():
        raise RuntimeError("Worker isolation unavailable")
    total: Counter[str] = Counter()
    for variant in VARIANTS[:2] if args.smoke else VARIANTS:
        for layout in LAYOUTS:
            data, truth = fixture(layout, variant)
            start = time.monotonic()
            fields, previews = unpack(run(data))
            if len(previews) != (2 if layout in ("continuation", "repeat") else 1):
                raise RuntimeError("Missing preview page")
            result = score(layout, variant, truth, fields)
            print(
                json.dumps(
                    dict(
                        layout=layout,
                        variant=variant,
                        seconds=round(time.monotonic() - start, 3),
                        **result,
                    )
                ),
                flush=True,
            )
            total.update(result)
    print(json.dumps({"summary": total}), flush=True)
    if total["false_pass"] or total["unexpected_igst"]:
        raise SystemExit("Unsafe automatic pass or invented component")
    if args.gate and (
        100 * total["correct_lines"] < 85 * total["expected_lines"]
        or 100 * total["correct_amounts"] < 95 * total["amounts"]
    ):
        raise SystemExit("M13 extraction targets unmet")


if __name__ == "__main__":
    main()
