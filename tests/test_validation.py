from decimal import Decimal

import pytest

from backend.extraction import extract
from backend.validation import amount, check, similar

SAMPLE = """Invoice No: INV-004
Invoice Date: 2026-12-02
Currency: INR
Supplier: Sample Books
Supplier GSTIN: 27ABCDE1234F1Z5
Buyer: Example Store
Item: Ledger | 4820 | 2 | 500 | 50 | 950
Taxable amount: 950
CGST: 85.50
SGST: 85.50
IGST: 0
Total tax: 171
Grand total: 1131.00"""


def test_invoice() -> None:
    fields = extract(
        [
            [
                {"text": s, "box": [0, 0, 1, 1], "source": "native"}
                for s in SAMPLE.splitlines()
            ]
        ]
    )
    result = check(fields)
    assert result["status"] == "Failed validation"
    assert "+10.00" in result["checks"][-1]["detail"]
    fields["total"]["corrected"] = "1121.00"
    assert check(fields)["status"] == "Validated"
    fields["igst"]["corrected"] = "1"
    assert check(fields)["status"] == "Needs review"
    assert fields["total"]["raw"] == "1131.00"


@pytest.mark.parametrize("value", ["", "NaN", "1e3", "-1.01", "1,23", "15%", "2.00120"])
def test_bad_decimal(value: str) -> None:
    assert amount(value) is None


def test_missing() -> None:
    assert amount("1,23,456.00") == Decimal("123456.00")
    assert check(extract([]))["status"] == "Needs review"
    assert (
        similar({"number": "001", "supplier": "X"}, {"number": "001", "supplier": "Y"})
        == "Weak"
    )
    assert similar({"number": "001"}, {"number": "1"}) is None


def test_purchase_order() -> None:
    from backend.validation import compare_order

    order = {
        "currency": "INR",
        "line.0.description": "Ledger",
        "line.0.quantity": "10",
        "line.0.price": "70.01",
        "total": "700",
    }
    invoice = {**order, "line.0.quantity": "6", "line.0.price": "70.00"}
    rows = compare_order(invoice, order, Decimal("0.01"))
    assert any(row["delta"] == "-4" and row["status"] == "review" for row in rows)
    assert any(row["delta"] == "-0.01" and row["status"] == "passed" for row in rows)


def test_duplicate_ambiguity() -> None:
    fields = extract(
        [
            [
                {"text": text, "box": [0, 0, 1, 1], "source": "ocr"}
                for text in ["Grand Total: 120.00", "Grand Total: 12.00"]
            ]
        ]
    )
    assert fields["total"]["status"] == "ambiguous" and fields["total"]["raw"] is None


def test_decimal_boundaries() -> None:
    from backend.validation import money

    assert money(Decimal("1.005")) == Decimal("1.01")
    assert (
        check({"currency": {"raw": "INR"}, "total": {"raw": "0.00"}})["status"]
        == "Needs review"
    )


def test_table_no_invented_discount() -> None:
    fields = extract(
        [
            [
                {"text": text, "box": [0, 0, 1, 1], "source": "native"}
                for text in [
                    "Description HSN/SAC Qty Rate Amount",
                    "Cotton book 4820 2 20.00 40.00",
                    "Taxable Amount: 40.00",
                ]
            ]
        ]
    )
    assert fields["line.0.description"]["raw"] == "Cotton book"
    assert fields["line.0.discount"]["raw"] is None
    assert fields["line.0.price"]["raw"] == "20.00"
