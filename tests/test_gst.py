"""Notification 78/2020 general invoice digit-count profile only."""

from decimal import Decimal
from typing import Any

import pytest
from pydantic import ValidationError

from backend.gst import SOURCE, VERSION, Mode
from backend.review import Validate, report
from backend.validation import check
from tests.test_layouts import proposed
from tests.test_validation import SAMPLE


def invoice(code: str = "4820", issued: str = "2021-04-01") -> dict[str, Any]:
    return proposed(
        SAMPLE.replace("1131.00", "1121.00")
        .replace("2026-12-02", issued)
        .replace("4820", code)
        .splitlines()
        + ["Buyer GSTIN: 29AAAAA2222B1Z0"]
    )


@pytest.mark.parametrize(
    ("mode", "code", "expected"),
    [
        ("upTo5Cr", "0101", "passed"),
        ("upTo5Cr", "010101", "passed"),
        ("over5Cr", "0101", "review"),
        ("over5Cr", "010101", "passed"),
        ("over5Cr", "01010100", "passed"),
        ("upTo5Cr", "", "review"),
        ("upTo5Cr", "01234", "review"),
        ("over5Cr", "ABC123", "review"),
        ("over5Cr", "１２３４５６", "review"),
        ("upTo5Cr", "123456789", "review"),
    ],
)
def test_digits(mode: Mode, code: str, expected: str) -> None:
    r = check(invoice(code), hsn=mode)
    code_check = next(c for c in r["checks"] if c["key"] == "line.0.hsn")
    assert code_check["status"] == expected
    assert code_check["page"] == (1 if code else None)
    assert r["hsn"]["version"] == VERSION and r["hsn"]["source"] == SOURCE
    assert r["status"] == ("Validated" if expected == "passed" else "Needs review")


@pytest.mark.parametrize(
    "issued", ["2021-03-31", "2026-12-17", "02/10/2023", "2025-02-29", ""]
)
def test_dates(issued: str) -> None:
    result = check(invoice(issued=issued), hsn="upTo5Cr")
    assert result["status"] == "Needs review"
    assert [r["key"] for r in result["checks"] if "rule" in r] == ["date"]


def test_optional_scope_and_manual_review() -> None:
    assert check(invoice())["hsn"]["mode"] == "off"
    result = check(invoice(), hsn="unknown")
    assert result["hsn"]["minimumDigits"] is None
    assert result["status"] == "Needs review"
    fields = invoice()
    fields["buyerGSTIN"]["raw"] = None
    result = check(fields, hsn="upTo5Cr")
    assert result["status"] == "Needs review"
    fields["total"]["raw"] = "100.00"
    assert (
        check(fields, Decimal("1.00"), hsn="over5Cr")["status"] == "Failed validation"
    )
    with pytest.raises(ValidationError):
        Validate(revision=1, profileVersion="INR-1", hsnMode="auto")  # type: ignore[arg-type]


def test_report_profile() -> None:
    fields = invoice()
    result = check(fields, hsn="over5Cr")
    result.update(
        revision=1, tolerance="0.00", fields=fields, runId="demo", created="2026-12-16"
    )
    csv = bytes(report(result, "csv").body)
    assert VERSION.encode() in csv and SOURCE.encode() in csv
    assert b"Item 1 HSN" in csv and b"2021-04-01" in csv
    assert bytes(report(result, "pdf").body).startswith(b"%PDF-")
