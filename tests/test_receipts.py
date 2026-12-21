from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from backend.extraction import extract
from backend.isolation import verify
from backend.main import API, create
from backend.matching import Match, compare
from backend.validation import values
from tests.test_base import URL
from tests.test_flow import wait
from tests.test_page_coverage import render

ORDER = [
    "PO No: PO-27",
    "Supplier: Stone Paper",
    "Currency: INR",
    "Description | HSN | Qty | UOM | Rate | Discount | Amount",
    "Notebook | 4820 | 10 | pcs | 25 | 0 | 250",
]
BILL = [
    "Invoice No: INV-9",
    *ORDER,
    "Taxable amount: 250",
    "Total tax: 0",
    "Grand total: 250",
]
GOODS = [
    "GRN No: G-1",
    "GRN Date: 2026-12-18",
    "PO No: PO-27",
    "Supplier: Stone Paper",
    "Item | HSN | Received Qty | Unit | Returned",
    "Notebook | 4820 | 8 | pcs | 1",
]


def pdf(kind: str) -> bytes:
    return render([{"invoice": BILL, "po": ORDER, "grn": GOODS}[kind]])


def fields(lines: list[str], receipt: bool = False) -> dict[str, Any]:
    return extract(
        [
            [
                {
                    "text": line,
                    "source": "native",
                    "box": [0.1, i / 20, 0.8, i / 20 + 0.03],
                }
                for i, line in enumerate(lines)
            ]
        ],
        receipt=receipt,
    )


@pytest.mark.parametrize("delimiter", ["|", "\t"])
def test_receipt_fields(delimiter: str) -> None:
    data = fields([s.replace("|", delimiter) for s in GOODS], True)
    v = values(data)
    assert v["number"] == "G-1" and v["date"] == "2026-12-18" and v["po"] == "PO-27"
    assert v["line.0.unit"] == "pcs" and v["line.0.quantity"] == "8"
    assert v["line.0.returned"] == "1" and v["line.0.price"] == ""
    assert (
        data["line.0.quantity"]["page"] == 1
        and data["line.0.quantity"]["box"][1] == 0.25
    )
    assert not values(fields(GOODS))["number"]
    assert values(fields(ORDER))["line.0.unit"] == "pcs"


def test_ambiguous_grn_and_unsupported_row() -> None:
    data = fields(["Goods Receipt Note: G-2", *GOODS, "extra | 3"], True)
    assert data["number"]["status"] == "ambiguous"
    assert data["base"]["tableWarning"]


def source(key: str, lines: list[str]) -> dict[str, Any]:
    return {
        "id": key,
        "revision": 1,
        "digest": key,
        "fields": fields(lines, key.startswith("g")),
    }


def request_body() -> dict[str, Any]:
    return {
        "revision": 1,
        "order": {"id": "p", "revision": 1},
        "receipts": [{"id": "g", "revision": 1}],
    }


def match(
    q: str = "10",
    price: str = "25",
    qty_limit: str = "0",
    price_limit: str = "0",
    **overrides: str,
) -> dict[str, Any]:
    invoice = source("i", BILL)
    invoice["fields"]["line.0.quantity"]["raw"] = q
    invoice["fields"]["line.0.price"]["raw"] = price
    receipt = source("g", GOODS)
    receipt["fields"]["line.0.quantity"]["raw"] = "11"
    for k, v in overrides.items():
        receipt["fields"][k]["raw"] = v
    return compare(
        invoice,
        source("p", ORDER),
        [receipt],
        Match.model_validate(
            request_body() | {"quantityPercent": qty_limit, "priceINR": price_limit}
        ),
    )


@pytest.mark.parametrize(
    "value", ["NaN", "1e3", "0.001", "-1", "100.01", "", None, 0.1, True]
)
@pytest.mark.parametrize("key", ["priceINR", "quantityPercent"])
def test_invalid_tolerances(key: str, value: Any) -> None:
    with pytest.raises(ValidationError):
        Match.model_validate(request_body() | {key: value})


def test_decimal_limits() -> None:
    assert match()["reviews"] == 0
    assert match("10.2", "25.05", "2", "0.05")["reviews"] == 0
    assert match("9.8", "24.95", "2", "0.05")["reviews"] == 0
    assert match("10.2001", "25.051", "2", "0.05")["reviews"] == 2
    assert match("9.7999", "24.9499", "2", "0.05")["reviews"] == 2
    assert match("0")["reviews"] == 1
    assert match(price="missing")["reviews"] == 1


@pytest.mark.parametrize(
    "key,value,issue",
    [
        ("supplier", "Other", "Supplier"),
        ("po", "X", "PO reference"),
        ("number", "", "Receipt identity"),
        ("line.0.unit", "kg", "Unit"),
        ("line.0.unit", "", "Unit"),
        ("line.0.hsn", "1234", "HSN"),
        ("line.0.description", "Pen", "Notebook"),
        ("line.0.returned", "12", "Quantity"),
        ("line.0.returned", "", "Quantity"),
        ("line.0.quantity", "-1", "Quantity"),
    ],
)
def test_unreliable_input(key: str, value: str, issue: str) -> None:
    result = match(**{key: value})
    assert result["reviews"] and issue in result["findings"][0]["label"]


def test_partial_receipts_and_repeats() -> None:
    bill = source("i", BILL)
    order = source("p", ORDER)
    first = source("g", GOODS)
    second = source("g2", GOODS)

    def run() -> dict[str, Any]:
        return compare(
            bill, order, [first, second], Match.model_validate(request_body())
        )

    assert run()["findings"][0]["label"] == "Receipt identity"
    second["fields"]["number"]["raw"] = "G-2"
    assert "Over-received by 4" in run()["findings"][0]["detail"]
    second["fields"]["line.0.quantity"]["raw"] = "4"
    result = run()
    assert result["reviews"] == 0
    assert len(result["findings"][1]["evidence"]) == 6
    second["digest"] = "g"
    assert run()["findings"][0]["label"] == "Repeated document"
    second["digest"] = "g2"
    second["fields"] = fields(["GRN No: G-2", *GOODS[1:], GOODS[-1]], True)
    assert "repeated description" in run()["findings"][0]["detail"]
    second["fields"] = fields(["GRN No: G-2", *GOODS[1:]], True)
    second["fields"]["line.0.quantity"]["corrected"] = "4"
    assert run()["reviews"] == 1
    order["fields"]["currency"]["raw"] = "USD"
    assert run()["findings"][0]["label"] == "Currency"


@pytest.mark.integration
def test_grn_api(tmp_path: Path) -> None:
    app = create(tmp_path, 8181, "once", True, password="test-only-workspace")
    app.state.verified = verify()
    path = API + "/documents"
    with TestClient(app, base_url=URL, headers={"origin": URL}) as client:
        assert (
            client.post(path + "/demo/three-way", json=request_body()).status_code
            == 401
        )
        client.headers["X-CSRF-Token"] = client.post(
            API + "/session", json={"token": "once"}
        ).json()["csrf"]

        def upload(kind: str) -> str:
            res = client.post(
                path,
                files={"file": ("test.pdf", pdf(kind), "application/pdf")},
                data={"kind": kind},
                headers={"Idempotency-Key": kind},
            )
            assert res.status_code == 202
            assert wait(client, res.json()["jobId"]) == "review"
            return str(res.json()["id"])

        po = upload("po")
        invoice = upload("invoice")
        doc = path + "/" + invoice
        run = client.post(
            doc + "/validate", json={"revision": 1, "profileVersion": "INR-1"}
        ).json()
        grn = upload("grn")
        assert grn == upload("grn")
        receipt = path + "/" + grn
        assert client.get(receipt).json()["kind"] == "grn"
        assert client.get(path).json()["items"][0]["kind"] == "grn"
        assert (
            client.post(
                receipt + "/validate", json={"revision": 1, "profileVersion": "INR-1"}
            ).status_code
            == 422
        )
        assert (
            client.post(
                doc + "/compare", json={"poId": grn, "poRevision": 1, "revision": 1}
            ).status_code
            == 404
        )
        ref = {"id": grn, "revision": 1}
        body = {"revision": 1, "order": {"id": po, "revision": 1}, "receipts": [ref]}
        endpoint = doc + "/three-way"
        invalid: list[tuple[dict[str, Any], int]] = [
            ({"receipts": []}, 422),
            ({"receipts": [ref, ref]}, 422),
            ({"receipts": [{"id": "missing", "revision": 1}]}, 404),
            ({"revision": 2}, 409),
            ({"order": {"id": po, "revision": 2}}, 409),
            ({"order": ref, "receipts": [body["order"]]}, 404),
        ]
        for update, status in invalid:
            assert client.post(endpoint, json=body | update).status_code == status
        result = client.post(endpoint, json=body).json()
        assert result["reviews"] == 1
        finding = result["findings"][0]
        assert (
            "Billed above receipts by 3" in finding["detail"]
            and "Partial delivery" in finding["detail"]
        )
        assert {e["id"] for e in finding["evidence"]} == {grn, po, invoice}
        for e in finding["evidence"]:
            assert e["box"] and e["page"] == 1
            assert client.get(path + "/" + e["id"] + "/pages/1").status_code == 200
        assert (
            client.patch(
                receipt, json={"revision": 1, "changes": {"line.0.quantity": "11"}}
            ).status_code
            == 200
        )
        assert client.post(endpoint, json=body).status_code == 409
        ref["revision"] = 2
        assert (
            client.post(endpoint, json=body).json()["findings"][0]["label"]
            == "GRN 1 evidence"
        )
        assert client.get(doc).json()["result"]["runId"] == run["runId"]
        with app.state.engine.begin() as c:
            payload = c.exec_driver_sql(
                "SELECT fields FROM revision WHERE document=? AND sequence=1", (grn,)
            ).scalar_one()
            assert isinstance(payload, bytes) and b"Stone Paper" not in payload
        assert client.delete(receipt, headers={"If-Match": "2"}).status_code == 204
        assert client.post(endpoint, json=body).status_code == 404
        assert client.get(doc).json()["result"]["runId"] == run["runId"]


def test_receipt_invoice_reference_is_not_a_grn_number() -> None:
    missing = fields(["Invoice No: INV-9", *GOODS[1:]], True)
    assert missing["number"]["raw"] is None
    data = fields(["GRN No: G-1 | PO No: PO-27", "Invoice No: INV-9", *GOODS[3:]], True)
    assert values(data)["invoiceRef"] == "INV-9"
    assert values(data)["number"] == "G-1" and values(data)["po"] == "PO-27"
    assert match(invoiceRef="INV-99")["findings"][0]["label"] == "Invoice reference"


def test_plain_receipt_and_absent_return_column() -> None:
    lines = [*GOODS[:4], "Description HSN Received Qty UOM", "Notebook 4820 10 pcs"]
    data = fields(lines, True)
    assert values(data)["line.0.quantity"] == "10"
    assert data["line.0.returned"]["raw"] is None
    result = compare(
        source("i", BILL),
        source("p", ORDER),
        [source("g", lines)],
        Match.model_validate(request_body()),
    )
    assert result["reviews"] == 0
    assert "No returns shown" in result["findings"][1]["detail"]


def test_unallocated_and_mixed_pages() -> None:
    receipt = source("g", [*GOODS, "Pen | 1234 | 1 | pcs | 0"])
    receipt["fields"]["total"]["pageWarnings"] = [
        {"page": 2, "detail": "Check mixed content."}
    ]
    result = compare(
        source("i", BILL),
        source("p", ORDER),
        [receipt],
        Match.model_validate(request_body()),
    )
    assert result["findings"][0]["evidence"][0]["page"] == 2
    assert any("Unallocated item" in r["detail"] for r in result["findings"])
