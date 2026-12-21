"""Frozen synthetic challenge for ae279ab. No development fixtures or customer input."""

import csv
import hashlib
import sys
from decimal import ROUND_HALF_UP, Decimal
from io import BytesIO
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFilter, ImageFont
from reportlab.pdfgen.canvas import Canvas

LAYOUTS = (
    "letterhead",
    "two_column",
    "plain_text",
    "bordered",
    "fractional",
    "successive",
    "mixed_discount",
    "tier_rebate",
    "local_slabs",
    "integrated_slabs",
    "combined_components",
    "tax_breakdown",
    "blur",
    "tilt",
    "low_contrast",
    "compressed",
    "wrapped",
    "grid",
    "carried_forward",
    "repeated_heading",
)
NAMES = ("Amber Mill", "Harbor Tools", "Birch Print", "Olive Lab", "Sunset Metal")
ITEMS = ("Cable ties", "Label roll", "Seal tape", "Steel hooks")
COLS = ("description", "hsn", "quantity", "price", "discount", "base")
TITLES = ("Item", "HSN", "Qty", "Rate", "Discount", "Amount")
SCANS = set(LAYOUTS[12:16])


def scenario(i: int) -> str:
    return ("balanced", "grand", "line", "tax", "fee" if (i // 5) % 2 else "missing")[
        i % 5
    ]


def cents(n: Decimal) -> Decimal:
    return n.quantize(Decimal(".01"), rounding=ROUND_HALF_UP)


def generate(i: int, *, fresh: int = 0) -> tuple[bytes, dict[str, tuple[str, int]]]:
    """Build printed truth before parsing. Page numbers are one-based."""
    group = i // 5
    layout, case = LAYOUTS[group], scenario(i)
    truth: dict[str, tuple[str, int]] = {}
    pages: list[list[str]] = [[]]

    def record(key: str, value: str) -> str:
        truth[key] = value, len(pages)
        return value

    supplier = NAMES[group % 5] + " " + chr(65 + group)
    number = f"Q{group + 1:02d}/{1083 + i * 7}"
    if fresh:
        supplier = (
            (
                "Maple Works",
                "Lake Office",
                "Signal Press",
                "Orchid Tools",
                "Delta Mart",
            )[group % 5]
            + " "
            + chr(65 + group)
        )
        number = f"R{group + 10:02d}/{3421 + i * 13 + (fresh - 1) * 3001}"
    header = [
        ("number", "Bill No." if group % 2 else "Invoice Number", number),
        ("date", "Date of Issue", f"2026-11-{1 + i % 28:02d}"),
        ("supplier", "Supplier", supplier),
        ("buyer", "Buyer", "Summit Depot"),
        ("supplierGSTIN", "Supplier GSTIN", "27ABCDE1234F1Z0"),
        ("currency", "Currency", "INR"),
    ]
    if fresh:
        header[1] = ("date", "Invoice Date", f"2026-10-{1 + (i * 3) % 28:02d}")
        header[3] = ("buyer", "Recipient", "Port Warehouse")
        header[0] = ("number", "Invoice No.", number)
    lines = [f"{label}: {record(k, v)}" for k, label, v in header]
    pages[0].extend(["SYNTHETIC   /   TRADE COPY", *lines])
    if layout == "two_column":
        pages[0] = ["      ".join(lines[j : j + 2]) for j in range(0, 6, 2)]

    order = [(0, 1, 2, 3, 4, 5), (0, 3, 2, 1, 4, 5), (1, 0, 2, 4, 3, 5)][group % 3]
    plain = layout in SCANS or layout == "plain_text"
    if plain:
        order = (0, 1, 2, 3, 4, 5)

    def table(cells: tuple[str, ...]) -> str:
        text = (" " if plain else " | ").join(cells[k] for k in order)
        return "| " + text + " |" if layout == "bordered" else text

    titles = list(TITLES)
    if layout == "tier_rebate":
        titles[4] = "Trade rebate"
    if layout == "grid":
        titles[0] = "Stock particulars"
    if fresh and not plain:
        titles[0] = "Product description" if layout != "grid" else "Item name"
        titles[3] = "Unit price"
    heading = table(tuple(titles))
    pages[0].append(heading)
    subtotal = cg = sg = ig = Decimal(0)
    count = 2 + (group + i % 5) % 3
    if fresh:
        count = 2 + (count + fresh - 2) % 3
    for j in range(count):
        if j == 1 and layout in ("carried_forward", "repeated_heading"):
            pages.append(
                ["Continued from folio 1" if layout == "carried_forward" else heading]
            )
        qty = Decimal(1 + (i + j * 3) % 7)
        price = Decimal(1975 + i * 137 + j * 859) / 100
        if fresh:
            price = Decimal(3351 + i * 93 + j * 571 + 283 * (fresh - 1)) / 100
            qty = Decimal(2 + (i * 5 + j + fresh - 1) % 6)
        gross = price * qty
        discount = Decimal(j + 1)
        printed = f"{discount:.2f}"
        if group in (4, 5, 6, 7) and (group != 6 or j % 2 == 0):
            rate = Decimal("7.25") if group == 4 else Decimal("12.5")
            discount = cents(gross * rate / 100)
            printed = f"{rate}%"
            if group == 5:
                discount += cents((gross - discount) * Decimal("0.03"))
                printed += " then 3%"
        net = gross - discount
        subtotal += net
        pct = (5, 12, 18, 28)[j] if 8 <= group <= 11 else 18
        if (
            group == 9
            or (group == 10 and j % 2)
            or (group % 2 and group not in (5, 11))
        ):
            ig += cents(net * pct / 100)
        else:
            cg += cents(net * pct / 200)
            sg += cents(net * pct / 200)
        amount = net + (7 if case == "line" and j == 1 else 0)
        cells = (
            ("Blue folders", "Paper clips", "Steel pen", "Tape roll")[j]
            if fresh
            else ITEMS[j],
            str(3900 + j * 11),
            str(qty),
            f"{price:.2f}",
            printed,
            f"{amount:.2f}",
        )
        for key, value in zip(COLS, cells, strict=True):
            record(f"line.{j}.{key}", value)
        row = table(cells)
        if layout == "wrapped":
            first, rest = row.split(" ", 1)
            pages[-1].append(first)
            row = rest
        pages[-1].append(row)
    tax = cg + sg + ig
    if layout == "tax_breakdown":
        pages[-1].append(
            "Tax bands by line: " + " / ".join(["5%", "12%", "18%", "28%"][:count])
        )
    totals = [
        ("base", "Sub Total", subtotal),
        ("cgst", "CGST", cg),
        ("sgst", "SGST", sg),
        ("igst", "IGST", ig),
        ("tax", "Total GST", tax + (3 if case == "tax" else 0)),
        (
            "total",
            "Grand Total",
            subtotal + tax + (11 if case == "grand" else 3 if case == "tax" else 0),
        ),
    ]
    for key, label, n in totals:
        if case == "fee" and key == "total":
            pages[-1].append(
                "Packing fee (add to amount due): " + record("fee", "17.00")
            )
        if case == "missing" and key == "igst":
            continue
        pages[-1].append(label + ": " + record(key, f"{n:.2f}"))
    return render(layout, pages, fresh=fresh), truth


def render(layout: str, pages: list[list[str]], *, fresh: int = 0) -> bytes:
    buf = BytesIO()
    if layout in SCANS:
        im = Image.new("L", (1400, 1700), 245)
        ImageDraw.Draw(im).multiline_text(
            (75, 85),
            "\n".join(pages[0]),
            font=ImageFont.truetype("arial.ttf", 34),
            spacing=29,
            fill=177 if layout == "low_contrast" else 24,
        )
        if layout == "tilt":
            im = im.rotate(
                (3.0 if fresh % 2 else -2.5) if fresh else -3.5,
                resample=Image.Resampling.BICUBIC,
                fillcolor=245,
            )
        if layout in ("blur", "low_contrast"):
            im = im.filter(ImageFilter.GaussianBlur(1.6))
        width = 560 if layout == "compressed" else 980
        im.resize((width, width * 17 // 14)).save(
            buf,
            "JPEG",
            quality=(19 + fresh % 5 if fresh else 18) if layout == "compressed" else 57,
        )
    else:
        doc = Canvas(buf, pagesize=(612, 760), invariant=1)
        for page in pages:
            doc.setFont(
                "Courier" if layout in ("plain_text", "bordered") else "Helvetica", 11
            )
            for j, line in enumerate(page):
                y = 716 - j * 28
                if layout == "grid" and "|" in line:
                    for k, cell in enumerate(line.split("|")):
                        doc.rect(26 + k * 94, y - 7, 94, 28)
                        doc.drawString(29 + k * 94, y, cell.strip())
                else:
                    doc.drawString(
                        38 if ":" not in line or layout != "letterhead" else 94, y, line
                    )
            doc.showPage()
        doc.save()
    return buf.getvalue()


def score(
    i: int,
    truth: dict[str, tuple[str, int]],
    fields: dict[str, Any],
    result: dict[str, Any],
) -> dict[str, Any]:
    layout, case = LAYOUTS[i // 5], scenario(i)
    exact = set()
    for k, (v, page) in truth.items():
        f = fields.get(k, {})
        if (
            f.get("raw") == v
            and f.get("page") == page
            and f.get("box")
            and f.get("status") == ("ocr" if layout in SCANS else "native")
        ):
            exact.add(k)
    amounts = {
        k
        for k in truth
        if k.split(".")[-1]
        in {"price", "discount", "base", "cgst", "sgst", "igst", "tax", "total", "fee"}
    }
    rows = {k.rsplit(".", 1)[0] for k in truth if k.endswith(".description")}
    complete = sum(all(f"{prefix}.{key}" in exact for key in COLS) for prefix in rows)
    status = result["status"]
    target = {"grand": "total", "tax": "tax", "line": "line.1.base", "fee": "fee"}.get(
        case
    )
    failed = {c["key"] for c in result["checks"] if c["status"] == "failed"}
    required = (
        case != "balanced"
        or layout in SCANS
        or layout in ("combined_components", "carried_forward")
    )
    return {
        "id": i + 1,
        "layout": layout,
        "case": case,
        "status": status,
        "fields": len(truth),
        "exact": len(exact),
        "amounts": len(amounts),
        "amount_hits": len(amounts & exact),
        "lines": len(rows),
        "line_hits": complete,
        "seeded": int(target is not None),
        "direct": int(target is not None and target in failed and target in exact),
        "must_flag": int(required),
        "false_pass": int(required and status == "Validated"),
        "misses": " ".join(sorted(truth.keys() - exact)),
        "failures": " ".join(sorted(failed)),
    }


def main() -> None:
    from backend.ingest import unpack
    from backend.isolation import run, verify
    from backend.validation import check

    if not verify():
        raise RuntimeError("Worker isolation unavailable")
    with Path(sys.argv[1]).open("x", encoding="utf8", newline="") as out:
        for i in range(100):
            data, truth = generate(i)
            fields, _ = unpack(run(data))
            row = score(i, truth, fields, check(fields))
            row["sha256"] = hashlib.sha256(data).hexdigest()
            if not i:
                writer = csv.DictWriter(out, fieldnames=list(row))
                writer.writeheader()
            writer.writerow(row)
            out.flush()
            if i % 10 == 9:
                print(i + 1, flush=True)


if __name__ == "__main__":
    main()
