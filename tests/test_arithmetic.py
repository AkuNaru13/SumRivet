from decimal import Decimal

import pytest

from backend.validation import check
from tests.test_layouts import proposed
from tests.test_validation import SAMPLE

BALANCED = SAMPLE.replace("1131.00", "1121.00")
RATED = BALANCED.replace("CGST: 85.50", "CGST @ 9%: 75.50").replace(
    "SGST: 85.50", "SGST (9%): 95.50"
)


def test_offsetting_tax_errors() -> None:
    fields = proposed(RATED.splitlines())
    result = check(fields)
    assert result["status"] == "Failed validation"
    errors = [c for c in result["checks"] if c["status"] == "failed"]
    assert [c["key"] for c in errors] == ["cgst", "sgst"]
    assert "-10.00" in errors[0]["detail"] and "+10.00" in errors[1]["detail"]
    assert all(c["page"] == 1 for c in errors)
    assert fields["cgstRate"]["raw"] == "9%"
    assert fields["sgstRate"]["raw"] == "9%"


def test_rate_boundaries() -> None:
    text = (
        BALANCED.replace("CGST: 85.50", "CGST: 0")
        .replace("SGST: 85.50", "SGST: 0")
        .replace("IGST: 0", "IGST @ 18%: 171.00")
    )
    fields = proposed(text.splitlines())
    assert check(fields)["status"] == "Validated"
    fields["igst"]["raw"] = "171.01"
    assert check(fields)["status"] == "Failed validation"
    assert check(fields, Decimal("0.01"))["status"] == "Validated"


@pytest.mark.parametrize(
    "extra",
    ["CGST @ 6%: 85.50", "CGST @ 9%: 85.50", "Item: Another | 4820 | 1 | 0 | 0 | 0"],
)
def test_unknown_rate_scope(extra: str) -> None:
    text = BALANCED.replace("CGST: 85.50", "CGST @ 9%: 85.50")
    fields = proposed([*text.splitlines(), extra])
    assert check(fields)["status"] == "Needs review"


def test_percentage_discount() -> None:
    text = BALANCED.replace("500 | 50", "500 | 5%")
    assert check(proposed(text.splitlines()))["status"] == "Validated"
    assert (
        check(proposed(text.replace("5%", "6%").splitlines()))["status"]
        == "Failed validation"
    )
    assert (
        check(proposed(text.replace("5%", "-6%").splitlines()))["status"]
        == "Needs review"
    )


def test_due_before_issue() -> None:
    assert (
        check(proposed([*BALANCED.splitlines(), "Due Date: 2026-12-01"]))["status"]
        == "Needs review"
    )


def test_half_paise_discount_rounds_before_subtraction() -> None:
    text = BALANCED.replace("2 | 500 | 50 | 950", "1 | 10.05 | 10% | 9.04")
    result = check(proposed(text.splitlines()))
    line = next(c for c in result["checks"] if c["key"] == "line.0.base")
    assert line["status"] == "passed"


def test_old_extraction_needs_review() -> None:
    fields = proposed(BALANCED.splitlines())
    del fields["total"]["rateCapture"]
    result = check(fields)
    assert result["status"] == "Needs review"
    assert any(c["label"] == "Rate evidence" for c in result["checks"])
    fields["total"]["rateCapture"] = 1
    assert check(fields)["status"] == "Needs review"


@pytest.mark.parametrize("discount", ["10%", "10 %", "10.0000%"])
def test_second_item_with_percent_cannot_disappear(discount: str) -> None:
    table = (
        "Description HSN Qty Rate Discount Amount\n"
        "Ledger 4820 2 500 50 950\n"
        f"Second 4820 1 100 {discount} 90"
    )
    fields = proposed(
        BALANCED.replace("Item: Ledger | 4820 | 2 | 500 | 50 | 950", table).splitlines()
    )
    assert fields["line.1.discount"]["raw"] == discount
    result = check(fields)
    assert result["status"] == "Failed validation"
    assert any(
        c["key"] == "base" and "1,040.00" in c["detail"] for c in result["checks"]
    )


@pytest.mark.parametrize(
    "bad",
    [
        "Second 4820 1 100 ? 90",
        "Second 4820 1% 100 10 90",
        "Second 4820 1 100 10.00001% 90",
    ],
)
def test_unreadable_item_blocks_validation(bad: str) -> None:
    table = f"Description HSN Qty Rate Discount Amount\n{bad}\nLedger 4820 2 500 50 950"
    fields = proposed(
        BALANCED.replace("Item: Ledger | 4820 | 2 | 500 | 50 | 950", table).splitlines()
    )
    assert fields["line.0.description"]["raw"] == "Ledger"
    assert fields["base"]["tableWarning"]
    assert check(fields)["status"] == "Needs review"


def test_dash_in_party_and_number_is_not_a_field() -> None:
    text = (
        BALANCED.replace("INV-004", "BILL - 004")
        .replace("Sample Books", "Premier Customer - Bengaluru")
        .replace("Buyer: Example Store\n", "")
    )
    fields = proposed(text.splitlines())
    assert fields["supplier"]["raw"] == "Premier Customer - Bengaluru"
    assert fields["number"]["raw"] == "BILL - 004"
    assert fields["buyer"]["raw"] is None
    assert check(fields)["status"] == "Needs review"
    fields = proposed(["Vendor - Premier Customer - Bengaluru | Billed to - Oak"])
    assert fields["supplier"]["raw"] == "Premier Customer - Bengaluru"
    assert fields["buyer"]["raw"] == "Oak"


def test_unsupported_tax_precision() -> None:
    assert (
        check(proposed(BALANCED.replace("85.50", "85.501").splitlines()))["status"]
        == "Needs review"
    )


@pytest.mark.integration
def test_offsetting_example_pdf() -> None:
    from backend.ingest import unpack
    from backend.isolation import run
    from backend.validation import values
    from scripts.rate_example import rate_example

    fields, _ = unpack(run(rate_example()))
    v = values(fields)
    assert (
        v["number"] == "JP-091"
        and v["date"] == "2026-11-10"
        and v["due"] == "2026-12-10"
    )
    assert v["buyer"] == "Oak Studio" and v["supplier"] == "Juniper Print Works"
    assert v["line.0.discount"] == "5%" and v["line.0.price"] == "500.00"
    assert v["total"] == "INR 1,121.00"
    assert fields["cgstRate"]["box"] and fields["sgstRate"]["box"]
    findings = check(fields)["checks"]
    assert {r["key"] for r in findings if r["status"] != "passed"} == {"cgst", "sgst"}


def test_mixed_printed_components_never_auto_pass() -> None:
    fields = proposed(
        BALANCED.replace("85.50", "75.50").replace("IGST: 0", "IGST: 20").splitlines()
    )
    result = check(fields)
    assert result["status"] == "Needs review"
    assert any(
        c["label"] == "Mixed GST components" and c["status"] == "review"
        for c in result["checks"]
    )
    fields["tax"]["raw"] = "174"
    fields["total"]["raw"] = "1124"
    assert any(
        c["key"] == "tax" and c["status"] == "failed" for c in check(fields)["checks"]
    )


def test_successive_percentages_round_each_step() -> None:
    fields = proposed(
        BALANCED.replace(
            "2 | 500 | 50 | 950", "2 | 500 | 5% then 0% | 950"
        ).splitlines()
    )
    assert check(fields)["status"] == "Needs review"
    fields["line.0.price"]["raw"] = "50.02"
    fields["line.0.discount"]["raw"] = "12.5% then 3%"
    fields["line.0.base"]["raw"] = "84.92"
    # 100.04 - 12.51 - 2.63 = 84.90
    result = check(fields)
    assert any(
        c["key"] == "line.0.base" and c["status"] == "failed" and "84.90" in c["detail"]
        for c in result["checks"]
    )
    fields["line.0.discount"]["raw"] = "12.5% then 3% then 5%"
    assert any(
        c["key"] == "line.0.base" and c["status"] == "review"
        for c in check(fields)["checks"]
    )
