import pytest

from backend.extraction import extract
from backend.validation import check
from tests.test_arithmetic import BALANCED
from tests.test_layouts import proposed


def test_packing_fee_extraction() -> None:
    text = BALANCED.replace(
        "Grand total:", "Packing fee (add to amount due): 17.00 | Grand total:"
    )
    fields = proposed(text.splitlines())
    fee = fields["fee"]
    assert fee["raw"] == "17.00" and fee["page"] == 1
    assert fee["status"] == "native" and fee["box"]
    assert "line.1.quantity" not in fields
    result = check(fields)
    assert result["status"] == "Failed validation"
    assert any(
        c["key"] == "fee" and "1,138.00" in c["detail"] for c in result["checks"]
    )
    fields["total"]["raw"] = "1138.00"
    assert check(fields)["status"] == "Validated"


@pytest.mark.parametrize(
    "label",
    [
        "Packing charges",
        "Handling fee",
        "Freight charge",
        "Shipping charges",
        "Delivery charge",
        "Packing & forwarding",
        "P & F",
        "Packing and forwarding",
    ],
)
def test_unclear_charge(label: str) -> None:
    fields = proposed([*BALANCED.splitlines(), f"{label}: ₹1,23,456.78"])
    assert fields["fee"]["raw"] == "₹1,23,456.78"
    assert check(fields)["status"] == "Needs review"


def test_charges_and_table_rows() -> None:
    fields = proposed(["Item | Qty | Rate | Amount", "Packing fee | 1 | 17 | 17"])
    assert "fee" not in fields and fields["line.0.base"]["raw"] == "17"
    fields = extract(
        [
            [
                {
                    "text": f"{name} (add to amount due): 17",
                    "source": "native",
                    "box": [0, 0, 1, 1],
                }
            ]
            for name in ("Packing fee", "Delivery charges")
        ]
    )
    assert fields["fee"]["page"] == 1 and fields["fee.2"]["page"] == 2


@pytest.mark.parametrize("value", ["", "-1", "12,34", "0", "1.001"])
def test_unsupported_fee(value: str) -> None:
    fields = proposed(
        [*BALANCED.splitlines(), "Packing fee (add to amount due): " + value]
    )
    assert check(fields)["status"] == "Needs review"


def test_rebate_and_stock_headers() -> None:
    fields = proposed(
        [
            "Stock particulars | Trade rebate | Qty | Rate | Amount",
            "Bolt | 5% | 2 | 100 | 190",
        ]
    )
    assert fields["line.0.description"]["raw"] == "Bolt"
    assert fields["line.0.discount"]["raw"] == "5%"


def test_multiple_fees_and_duplicate_review() -> None:
    fields = proposed(
        [
            *BALANCED.replace("1121.00", "2151.50").splitlines(),
            "P & F (add to amount due) | INR 1,000.50",
            "Handling charge (add to amount due) 30",
        ]
    )
    assert check(fields)["status"] == "Validated"
    fields["fee.2"]["corrected"] = "40"
    assert check(fields)["status"] == "Failed validation"
    repeated = "Packing fee (add to amount due): 17"
    fields = proposed([*BALANCED.splitlines(), repeated, repeated])
    assert check(fields)["status"] == "Needs review"


def test_plain_charge_row_is_not_counted_twice() -> None:
    fields = proposed(["Item Qty Rate Discount Amount", "Handling fee 1 50 0 50"])
    assert "fee" not in fields and fields["line.0.base"]["raw"] == "50"


def test_hsn_first_grid() -> None:
    heading = "HSN Stock particulars Qty Discount Rate Amount"
    fields = proposed([heading, "4820 Ledger pad 2 5% 100 190"])
    assert fields["line.0.description"]["raw"] == "Ledger pad"
    assert fields["line.0.price"]["raw"] == "100"
    assert fields["line.0.discount"]["raw"] == "5%"
    assert proposed([heading, "Unknown Ledger pad 2 5% 100 190"])["base"][
        "tableWarning"
    ]


@pytest.mark.parametrize("folio", [1, 2])
def test_only_adjacent_folio_can_continue(folio: int) -> None:
    fields = extract(
        [
            [{"text": text, "source": "native", "box": [0, 0, 1, 1]} for text in page]
            for page in [
                ["Item | Qty | Rate | Amount", "Pen | 2 | 10 | 20"],
                [f"Continued from folio {folio}", "Book | 1 | 75 | 75"],
            ]
        ]
    )
    assert ("line.1.base" in fields) == (folio == 1)
    assert fields["total"]["pageWarnings"][0]["page"] == 2


@pytest.mark.parametrize(
    ("fragment", "x", "expected"),
    [
        ("Heavy duty", 0.1, "Heavy duty pad"),
        ("Freight", 0.1, "pad"),
        ("Note", 0.1, "pad"),
        ("Second", 0.4, "pad"),
        ("10.00", 0.1, "pad"),
    ],
)
def test_wrap_evidence(fragment: str, x: float, expected: str) -> None:
    lines = [
        {
            "text": "Item | Qty | Rate | Amount",
            "source": "native",
            "box": [0.1, 0.01, 0.9, 0.04],
        },
        {"text": fragment, "source": "native", "box": [x, 0.08, 0.5, 0.12]},
        {
            "text": "pad | 2 | 50 | 100",
            "source": "native",
            "box": [0.1, 0.15, 0.9, 0.19],
        },
    ]
    fields = extract([lines])
    desc = fields["line.0.description"]
    assert desc["raw"] == expected
    assert desc["box"] == [0.1, 0.08 if expected != "pad" else 0.15, 0.9, 0.19]
    assert fields["line.0.base"]["box"] == lines[2]["box"]
    assert fields["base"]["tableWarning"]


@pytest.mark.parametrize("delimiter", [";", ";:"])
def test_ocr_header_does_not_rewrite_money(delimiter: str) -> None:
    lines = [
        "ltem HSN Oty Rate Discount Amount",
        "Pad 4820 2 10.00 0 20.00",
        f"Grand Total{delimiter} 20,00",
    ]
    fields = extract(
        [[{"text": t, "source": "ocr", "box": [0, 0, 1, 1]} for t in lines]]
    )
    assert fields["line.0.price"]["raw"] == "10.00"
    assert fields["total"]["raw"] == "20,00"
    assert check(fields)["status"] != "Validated"
    assert proposed(lines)["total"]["raw"] is None
