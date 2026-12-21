import string
from pathlib import Path
from typing import Any

import pytest

from backend.gst import CHECKSUM_VERSION, gstin_checksum
from backend.ingest import unpack
from backend.isolation import run
from backend.validation import check, compare_order, values
from tests.test_gst import invoice


@pytest.mark.parametrize(
    "value", ["27ABCDE1234F1Z0", "29AAAAA2222B1ZK", "19AAAAA0000A1ZZ"]
)
def test_synthetic_vectors_and_single_character_substitutions(value: str) -> None:
    assert gstin_checksum(value) is True
    for i, original in enumerate(value):
        for replacement in string.digits + string.ascii_uppercase:
            if replacement != original:
                changed = value[:i] + replacement + value[i + 1 :]
                assert gstin_checksum(changed) is not True


@pytest.mark.parametrize(
    "value",
    ["", "27ABCDE1234F1Z", "27ABCDE1234F0Z0", "27ABCDE1234F1Z０", "27ABCDE1234F1z0"],
)
def test_unsupported(value: str) -> None:
    assert gstin_checksum(value) is None


def test_opt_in_review_and_evidence() -> None:
    fields = invoice()
    assert check(fields)["status"] == "Validated"
    result = check(fields, checksum=True)
    assert result["status"] == "Needs review"
    findings = [c for c in result["checks"] if c.get("rule") == CHECKSUM_VERSION]
    assert [c["key"] for c in findings] == ["supplierGSTIN", "buyerGSTIN"]
    assert all(c["status"] == "review" and c["page"] == 1 for c in findings)
    fields["supplierGSTIN"]["raw"] = "27ABCDE1234F1Z0"
    fields["buyerGSTIN"]["raw"] = "29AAAAA2222B1ZK"
    assert check(fields, checksum=True)["status"] == "Validated"
    del fields["buyerGSTIN"]
    assert check(fields, checksum=True)["status"] == "Needs review"
    fields["total"]["raw"] = "1131"
    assert check(fields, checksum=True)["status"] == "Failed validation"


@pytest.mark.integration
def test_all_preview_examples() -> None:
    from decimal import Decimal

    def read(name: str) -> dict[str, Any]:
        data = (
            Path(__file__).resolve().parents[1] / "examples" / (name + ".pdf")
        ).read_bytes()
        return unpack(run(data))[0]

    demo = read("invoice")
    assert any(
        c["key"] == "total" and "+10.00" in c["detail"] for c in check(demo)["checks"]
    )
    rates = check(read("offsetting-errors"))["checks"]
    assert {c["label"] for c in rates if c["status"] == "failed"} == {
        "CGST rate",
        "SGST rate",
    }
    differences = compare_order(
        values(demo), values(read("purchase-order")), Decimal("0")
    )
    assert any(
        "quantity" in c["label"].lower() and Decimal(c["delta"]) == -1
        for c in differences
    )
