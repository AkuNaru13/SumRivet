"""Synthetic labelled layouts with explicit reference values, not an accuracy survey."""

import io
from typing import Any

import pytest
from reportlab.pdfgen.canvas import Canvas

from backend.extraction import extract
from backend.ingest import unpack
from backend.isolation import run
from backend.validation import check

CASES: list[tuple[list[str], dict[str, str]]] = [
    (
        [
            "Invoice No.: 00021   Invoice Date: 2026-12-01",
            "Due Date: 2026-12-25   PO No: B-34",
            "Supplier: Cedar Paper | Buyer: Riverside Store",
            "Taxable value: 950   Total Tax: 171   Grand Total: 1121.00",
        ],
        {
            "number": "00021",
            "date": "2026-12-01",
            "due": "2026-12-25",
            "po": "B-34",
            "supplier": "Cedar Paper",
            "buyer": "Riverside Store",
            "base": "950",
            "tax": "171",
            "total": "1121.00",
        },
    ),
    (
        [
            "Tax Invoice # AB/2026/071",
            "Vendor Name: Blue Stationery",
            "Bill To: Green Store",
            "Currency: INR",
            "CGST @ 9%: 85.50 | SGST @ 9%: 85.50 | IGST: 0",
            "Invoice Total: INR 1,121.00",
        ],
        {
            "number": "AB/2026/071",
            "supplier": "Blue Stationery",
            "buyer": "Green Store",
            "currency": "INR",
            "cgst": "85.50",
            "sgst": "85.50",
            "igst": "0",
            "total": "INR 1,121.00",
        },
    ),
    (
        [
            "Bill Number: 00004",
            "Bill Date: 2026-10-20",
            "S.No | Description | Qty | Unit Price | HSN/SAC | Discount | Taxable Value",
            "1 | File set | 2 | 110.00 | 4819 | 20 | 200.00",
            "2 | Index tabs | 3 | 50 | 4820 | 0 | 150",
            "Sub Total: 350",
        ],
        {
            "number": "00004",
            "date": "2026-10-20",
            "line.0.description": "File set",
            "line.0.quantity": "2",
            "line.0.price": "110.00",
            "line.0.hsn": "4819",
            "line.0.discount": "20",
            "line.0.base": "200.00",
            "line.1.description": "Index tabs",
            "line.1.base": "150",
            "base": "350",
        },
    ),
    (
        [
            "PO Number: PO-42",
            "Description HSN Qty Rate Discount Amount",
            "Cotton ledger 4820 3 500 50 1450",
            "Grand total: 1711.00",
        ],
        {
            "po": "PO-42",
            "line.0.description": "Cotton ledger",
            "line.0.hsn": "4820",
            "line.0.price": "500",
            "line.0.base": "1450",
            "total": "1711.00",
        },
    ),
    (
        [
            "Invoice Number: INV-203",
            "Seller Name: Orchard",
            "Recipient Name: Corner Cafe",
            "Item Name | Unit Price | Quantity | Amount",
            "Coffee beans | 1,200 | 4 | 4,800",
            "Total GST: 240",
            "Total Amount: 5,040",
        ],
        {
            "number": "INV-203",
            "supplier": "Orchard",
            "buyer": "Corner Cafe",
            "line.0.description": "Coffee beans",
            "line.0.quantity": "4",
            "line.0.price": "1,200",
            "line.0.base": "4,800",
            "tax": "240",
            "total": "5,040",
        },
    ),
]


def proposed(lines: list[str]) -> dict[str, Any]:
    return extract(
        [[{"text": line, "source": "native", "box": [0, 0, 1, 1]} for line in lines]]
    )


def score() -> tuple[int, int]:
    correct = total = 0
    for lines, expected in CASES:
        fields = proposed(lines)
        for k, v in expected.items():
            total += 1
            correct += fields.get(k, {}).get("raw") == v
    return correct, total


@pytest.mark.parametrize(("lines", "expected"), CASES)
def test_fields(lines: list[str], expected: dict[str, str]) -> None:
    fields = proposed(lines)
    for key, value in expected.items():
        assert fields[key]["raw"] == value
        assert fields[key]["page"] == 1 and fields[key]["box"]
    if "discount" not in " ".join(lines).lower():
        assert fields["line.0.discount"]["raw"] is None


@pytest.mark.integration
@pytest.mark.parametrize(("lines", "expected"), CASES)
def test_layout_pdf(lines: list[str], expected: dict[str, str]) -> None:
    data = io.BytesIO()
    doc = Canvas(data, pagesize=(640, 400))
    doc.setFont("Helvetica", 11)
    for i, line in enumerate(lines):
        doc.drawString(20, 365 - 30 * i, line)
    doc.save()
    fields, _ = unpack(run(data.getvalue()))
    for k, value in expected.items():
        assert fields[k]["raw"] == value and fields[k]["box"]


def test_unsure_values() -> None:
    fields = proposed(
        [
            "Invoice No: | Invoice Date: 2026-02-01",
            "Buyer: First",
            "Buyer: Other",
            "Currency: INR",
            "Item Name | Quantity | Amount",
            "ABC | 2 | 30",
        ]
    )
    assert fields["number"]["raw"] is None
    assert fields["buyer"]["status"] == "ambiguous"
    assert fields["line.0.price"]["raw"] is None
    assert check(fields)["status"] == "Needs review"


def test_amount_prefix_scope() -> None:
    from decimal import Decimal

    from backend.validation import amount, monetary

    assert monetary("₹1,23,456.78") == Decimal("123456.78")
    assert monetary("INR 1,121.00") == Decimal("1121.00")
    assert monetary("Rs. 22") == Decimal("22")
    assert monetary("USD 12") is None
    assert amount("INR 2") is None
    assert proposed(["Invoice Total: INR 123"])["currency"]["raw"] is None


def test_conflict_preserves_first_two_sources() -> None:
    fields = extract(
        [
            [{"text": "Grand total: " + v, "source": "native", "box": [0, 0, 1, 1]}]
            for v in ("12", "14")
        ]
    )
    assert fields["total"]["raw"] is None
    assert [(f["raw"], f["page"]) for f in fields["total"]["candidates"]] == [
        ("12", 1),
        ("14", 2),
    ]


def test_malformed_row_needs_review() -> None:
    fields = proposed(
        [
            "Item | Quantity | Price | Amount",
            "First | 2 | 50 | 100",
            "Broken | 22 | 33",
            "Taxable Amount: 100",
            "Currency: INR",
        ]
    )
    assert any(
        c["label"] == "Item table" and c["status"] == "review"
        for c in check(fields)["checks"]
    )


def test_serial_heading_requires_row_numbers() -> None:
    fields = proposed(
        [
            "No | Description | Qty | Rate | Amount",
            "1 | Ledger | 3 | 5 | 15",
            "X | Extra | 1 | 2 | 2",
        ]
    )
    assert fields["line.0.description"]["raw"] == "Ledger"
    assert "line.1.description" not in fields
    assert "tableWarning" in fields["base"]


def test_unreadable_and_unlabelled_ocr_pages() -> None:
    from tests.test_validation import SAMPLE

    native = [
        {"text": s, "box": [0, 0, 1, 1], "source": "native"}
        for s in SAMPLE.replace("1131.00", "1121.00").splitlines()
    ]
    assert check(extract([native]))["status"] == "Validated"
    for page in [[], [{"text": "Unclear OCR", "box": [0, 0, 1, 1], "source": "ocr"}]]:
        assert check(extract([native, page]))["status"] == "Needs review"
