"""Synthetic coverage for component tables and cropped page evidence."""

from io import BytesIO

import pytest
from reportlab.pdfgen.canvas import Canvas

from backend.extraction import extract
from backend.ingest import unpack
from backend.isolation import run
from backend.validation import check
from tests.test_layouts import proposed

HEADER = "Description HSN Qty Unit Disc Taxable CGST SGST"
PARTIES = [
    "Pine Paper",
    "TAX INVOICE",
    "GSTIN: 27ABCDE1234F1Z0 Invoice No: QA-001",
    "Hill Road - 400001 Date: 17/12/2026",
    "PO Ref: P-9",
    "Bill To:",
    "Delta Store",
    "GSTIN: 29AAAAA2222B1Z0",
]
ROW = "Packing Charges 4820 2 60.00 20.00 100.00 9.00 9.00"


@pytest.mark.parametrize(
    ("components", "total", "failures"),
    [
        ("9.00 9.00", "118.00", set()),
        ("8.00 10.00", "118.00", {"cgst", "sgst"}),
        ("9.00 9.00", "48.00", {"total"}),
    ],
)
def test_printed_components_without_currency(
    components: str, total: str, failures: set[str]
) -> None:
    fields = proposed(
        [
            *PARTIES,
            HEADER,
            ROW,
            "Subtotal: 100.00 " + components,
            "Grand Total: " + total,
        ]
    )
    assert fields["supplier"]["raw"] == "Pine Paper"
    assert fields["buyer"]["raw"] == "Delta Store"
    assert fields["supplierGSTIN"]["raw"] == "27ABCDE1234F1Z0"
    assert fields["buyerGSTIN"]["raw"] == "29AAAAA2222B1Z0"
    assert fields["date"]["raw"] == "17/12/2026"
    assert fields["po"]["raw"] == "P-9"
    assert fields["line.0.cgst"]["raw"] == "9.00"
    assert fields["line.0.description"]["raw"] == "Packing Charges"
    assert "fee" not in fields
    result = check(fields)
    assert result["status"] == ("Failed validation" if failures else "Needs review")
    assert {c["key"] for c in result["checks"] if c["status"] == "failed"} == failures
    assert all(fields[k]["raw"] is None for k in ("igst", "tax", "currency"))


def test_grid_requires_explicit_numeric_cells() -> None:
    fields = proposed(
        [HEADER, "Desk 4820 2 60 20 100 9", "Subtotal: 100 9", "Grand Total: 109"]
    )
    assert fields["base"]["tableWarning"]
    assert fields["line.0.description"]["raw"] is None
    assert fields["sgst"]["raw"] is None
    assert check(fields)["status"] == "Needs review"


def test_reordered_integrated_tax_and_continuation() -> None:
    heading = "Qty Unit Disc Description HSN Taxable IGST"
    row = "3 10 0 Paper clips 4820 30 5.40"
    fields = extract(
        [
            [{"text": v, "box": [0, 0, 1, 1], "source": "native"} for v in lines]
            for lines in [
                [*PARTIES, heading, row, "Continued on next page..."],
                [
                    "Invoice No: QA-001 (contd.)",
                    heading,
                    row,
                    "Subtotal: 60 10.80",
                    "Grand Total: 70.80",
                ],
            ]
        ]
    )
    assert fields["number"]["raw"] == "QA-001"
    assert fields["line.1.description"]["raw"] == "Paper clips"
    assert fields["line.1.igst"]["page"] == 2
    assert fields["line.1.quantity"]["raw"] == "3"
    assert fields["cgst"]["raw"] is None
    assert check(fields)["status"] == "Needs review"
    assert any(
        c["label"] == "Grand total" and c["status"] == "passed"
        for c in check(fields)["checks"]
    )


def test_order_total_and_vendor() -> None:
    fields = proposed(
        [
            "Pine Paper",
            "PURCHASE ORDER",
            "GSTIN: 27ABCDE1234F1Z0 PO No: PO-123",
            "Vendor:",
            "Oak Books",
            "GSTIN: 29AAAAA2222B1Z0",
            "Description HSN Qty Unit Price Disc Total",
            "Packing & Forwarding 4820 1 50 0 50",
            "Total: 50",
        ]
    )
    assert fields["po"]["raw"] == "PO-123"
    assert fields["supplier"]["raw"] == "Oak Books"
    assert fields["supplierGSTIN"]["raw"] == "29AAAAA2222B1Z0"
    assert fields["buyer"]["raw"] == "Pine Paper"
    assert fields["total"]["raw"] == "50"
    assert "fee" not in fields


@pytest.mark.integration
@pytest.mark.parametrize("outside", [False, True])
def test_pdf_boundary_evidence(outside: bool) -> None:
    buf = BytesIO()
    doc = Canvas(buf, pagesize=(300, 400))
    doc.drawString(310 if outside else 210, 300, "Grand Total: 12345.00")
    doc.save()
    if outside:
        with pytest.raises(RuntimeError):
            run(buf.getvalue())
    else:
        fields, _ = unpack(run(buf.getvalue()))
        assert fields["total"]["raw"] == "12345.00"
        assert fields["total"]["box"][2] == 1
        assert "clipped" in fields["total"]["pageWarnings"][0]["detail"]
        assert check(fields)["status"] == "Needs review"
