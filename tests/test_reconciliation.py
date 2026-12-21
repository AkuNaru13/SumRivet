import json
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from backend import reconciliation
from backend.main import API, create
from backend.reconciliation import Invalid, Reconcile, reconcile
from tests.test_base import URL

ROOT = Path(__file__).resolve().parents[1] / "examples/gst"
REGISTER = (ROOT / "register.csv").read_text()
HEADER, ROW, *_ = REGISTER.splitlines()
TWO_A = (ROOT / "gstr2a.json").read_text()
TWO_B = (ROOT / "gstr2b.json").read_text()


def run(data: dict[str, Any], register: str = ROW, **options: Any) -> dict[str, Any]:
    return reconcile(
        Reconcile.model_validate(
            {
                "statement": json.dumps(data),
                "register": HEADER + "\n" + register,
                "form": "GSTR-2B",
                **options,
            }
        )
    )


def single() -> tuple[dict[str, Any], dict[str, Any]]:
    data = json.loads(TWO_B)["data"]
    group = data["docdata"]["b2b"][0]
    del data["docdata"]["b2ba"]
    group["inv"] = group["inv"][:1]
    return data, group["inv"][0]


@pytest.mark.parametrize("form,text", [("GSTR-2A", TWO_A), ("GSTR-2B", TWO_B)])
def test_examples(form: str, text: str) -> None:
    result = reconcile(
        Reconcile.model_validate(
            {
                "form": form,
                "statement": text,
                "register": REGISTER,
                "valueTolerance": "0.50",
            }
        )
    )
    assert result["counts"] == {
        "Exact": 1,
        "Within tolerance": 1,
        "Mismatch": 1,
        "Review": 3,
        "Register only": 1,
        "Statement only": 1,
    }
    assert result["period"] == "112026"
    assert sum(bool(r["book"]) for r in result["rows"]) == result["registerCount"] == 5
    assert (
        sum(bool(r["portal"]) for r in result["rows"]) == result["statementCount"] == 6
    )
    delta = next(r["delta"] for r in result["rows"] if r["status"] == "Mismatch")
    assert delta["igst"] == delta["value"] == "20.00"
    assert [
        r["portal"]["original"]
        for r in result["rows"]
        if r["portal"] and r["portal"]["original"]
    ] == ["SR-105"]


@pytest.mark.parametrize(
    "diff,status",
    [
        ("180.01", "Within tolerance"),
        ("179.99", "Within tolerance"),
        ("180.02", "Mismatch"),
        ("180", "Exact"),
    ],
)
def test_threshold(diff: str, status: str) -> None:
    data, inv = single()
    inv["igst"] = diff
    assert run(data, taxTolerance="0.01")["counts"] == {status: 1}
    inv["val"] = "1180.01"
    assert run(data, taxTolerance="100")["counts"] == {"Mismatch": 1}


def test_independent_components_and_missing() -> None:
    data, inv = single()
    inv.update(igst=0, cgst=90, sgst=90)
    assert run(data)["counts"] == {"Mismatch": 1}
    del inv["cess"]
    row = run(data)["rows"][0]
    assert row["status"] == "Review" and row["portal"]["amounts"]["cess"] is None
    assert "cess" not in row["delta"]


@pytest.mark.parametrize(
    "key,value", [("itcavl", "N"), ("imsStatus", "R"), ("typ", "SEWP"), ("rev", "Y")]
)
def test_manual_flags(key: str, value: str) -> None:
    data, inv = single()
    inv[key] = value
    assert run(data)["counts"] == {"Review": 1}


def test_identity_and_duplicates() -> None:
    data, inv = single()
    assert run(data, ROW + "\n" + ROW)["counts"] == {"Review": 3}
    assert run(data, ROW.replace("29ABCDE1234F1ZW", "07ABCDE1234F1Z2"))["counts"] == {
        "Review": 1
    }
    inv["inum"] = "sr-101"
    assert run(data)["counts"] == {"Exact": 1}
    inv["dt"] = "21-10-2026"
    assert run(data)["counts"] == {"Mismatch": 1}
    assert run(data, ROW.replace("18-11-2026", "2026-10-21"))["counts"] == {"Exact": 1}
    inv["inum"] = "SR-0101"
    assert run(data)["counts"] == {"Register only": 1, "Statement only": 1}
    group = data["docdata"]["b2b"][0]
    group["inv"].append(inv)
    assert run(data)["counts"] == {"Register only": 1, "Review": 2}


@pytest.mark.parametrize(
    "key,bad",
    [
        ("val", "NaN"),
        ("val", "1e5"),
        ("val", "12.123"),
        ("igst", -9),
        ("val", True),
        ("dt", "31-02-2026"),
        ("inum", ""),
    ],
)
def test_bad_cells(key: str, bad: Any) -> None:
    data, inv = single()
    inv[key] = bad
    with pytest.raises(Invalid):
        run(data)


@pytest.mark.parametrize("bad", ["-1", "100.01", "0.001", "1e-3", None, 1.0, True])
def test_bad_tolerances(bad: Any) -> None:
    data, _ = single()
    with pytest.raises(ValidationError):
        run(data, valueTolerance=bad)


def test_legacy_rate_items() -> None:
    data, inv = single()
    part = {"txval": 500, "igst": 90, "cgst": 0, "sgst": 0, "cess": 0}
    inv["items"] = [part, part]
    assert run({"data": {"data": data}})["counts"] == {"Exact": 1}
    part["igst"] = 89
    with pytest.raises(Invalid):
        run(data)
    a = json.loads(TWO_A)["data"]
    del a["b2ba"]
    group = a["b2b"][0]
    record = group["inv"][0]
    group["inv"] = [record]
    record["itms"] = [
        {"itm_det": {"txval": 500, "iamt": 90, "camt": 0, "samt": 0, "csamt": 0}}
    ] * 2
    assert run(a, form="GSTR-2A")["counts"] == {"Exact": 1}


def test_empty_sections_and_coverage() -> None:
    data, _ = single()
    data["docdata"] = {"b2b": [], "cdnr": [{"nt": []}]}
    result = run(data)
    assert result["excluded"] == ["cdnr"] and result["counts"] == {"Register only": 1}
    with pytest.raises(Invalid):
        run(data, "")
    data["docdata"] = {}
    with pytest.raises(Invalid):
        run(data)


@pytest.mark.parametrize(
    "change", ["period", "recipient", "columns", "row", "wrong form", "oversize"]
)
def test_scope(change: str) -> None:
    data, _ = single()
    text = ROW
    if change == "period":
        text = text.replace("112026", "102026")
    if change == "recipient":
        text = text.replace("27ABCDE1234F1Z0", "07ABCDE1234F1Z2")
    if change == "columns":
        text += ",extra"
    if change == "row":
        text += "\ninvalid"
    if change == "oversize":
        text = "\n".join([ROW] * 25001)
    with pytest.raises(Invalid):
        run(data, text, form="GSTR-2A" if change == "wrong form" else "GSTR-2B")


def test_api_private_and_redacted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = create(tmp_path, 8181, "once")
    url = API + "/reconcile"
    payload = {"statement": TWO_B, "register": REGISTER, "form": "GSTR-2B"}
    with TestClient(app, base_url=URL, headers={"origin": URL}) as client:
        assert client.post(url, json=payload).status_code == 401
        csrf = client.post(API + "/session", json={"token": "once"}).json()["csrf"]
        assert client.post(url, json=payload).status_code == 403
        client.headers["X-CSRF-Token"] = csrf
        for bad in [
            '{"secret":NaN}',
            '{"key":1,"key":2}',
            "[]",
            "{}",
            "[[" * 1500,
            TWO_B.replace("112026", "private-text"),
        ]:
            r = client.post(url, json=payload | {"statement": bad})
            assert r.status_code == 422 and "private-text" not in r.text
        assert (
            client.post(url, json=payload | {"register": "x" * 11184813}).status_code
            == 422
        )
        response = client.post(url, json=payload)
        assert (
            response.status_code == 200
            and response.headers["cache-control"] == "no-store"
        )
        assert response.json()["counts"]["Exact"] == 1
        assert client.get(API + "/documents").json()["items"] == []
        assert (
            client.post(url, json=payload | {"unexpected": "secret"}).status_code == 422
        )

        def fail_import(body: Reconcile) -> None:
            raise Invalid("synthetic-private-exception")

        monkeypatch.setattr(reconciliation, "reconcile", fail_import)
        rejected = client.post(url, json=payload)
        assert rejected.status_code == 422
        assert rejected.json()["code"] == "import"
        assert "synthetic-private-exception" not in rejected.text


def test_capacity_and_limits(tmp_path: Path) -> None:
    data, inv = single()
    invoices = [
        {**inv, "inum": f"N-{i}", "val": 1180 if i % 2 == 0 else 1179}
        for i in range(25000)
    ]
    data["docdata"]["b2b"][0]["inv"] = invoices
    rows = [ROW.replace("SR-101", f"N-{i}") for i in reversed(range(25000))]
    app = create(tmp_path, 8181, "once")
    with TestClient(app, base_url=URL, headers={"origin": URL}) as client:
        client.headers["X-CSRF-Token"] = client.post(
            API + "/session", json={"token": "once"}
        ).json()["csrf"]
        payload = {
            "form": "GSTR-2B",
            "statement": json.dumps(data),
            "register": "\n".join([HEADER, *rows]),
        }
        response = client.post(API + "/reconcile", json=payload)
        assert response.status_code == 200
        assert response.json()["counts"] == {"Exact": 12500, "Mismatch": 12500}
        invoices.append(inv)
        payload["statement"] = json.dumps(data)
        assert client.post(API + "/reconcile", json=payload).status_code == 422


def test_multiple_supplier_candidates_and_blank_cells() -> None:
    data, inv = single()
    inv["val"] = None
    assert run(data)["counts"] == {"Review": 1}
    inv["val"] = 1180
    assert run(data, ROW.replace("1180.00", ""))["counts"] == {"Review": 1}
    other = ROW.replace("29ABCDE1234F1ZW", "07ABCDE1234F1Z2")
    third = ROW.replace("29ABCDE1234F1ZW", "27ABCDE1234F1Z0")
    assert run(data, other + "\n" + third)["counts"] == {"Review": 3}
    inv["inum"] = "SR101"
    assert run(data)["counts"] == {"Register only": 1, "Statement only": 1}


def test_bom_split_and_duplicate_columns() -> None:
    data, _ = single()
    data["fc"] = 2
    with pytest.raises(Invalid):
        run(data)
    payload = {
        "form": "GSTR-2B",
        "statement": "\ufeff" + TWO_B,
        "register": "\ufeff" + REGISTER,
    }
    assert reconcile(Reconcile.model_validate(payload))["registerCount"] == 5
    payload["register"] = REGISTER.replace("cgst", "igst")
    with pytest.raises(Invalid):
        reconcile(Reconcile.model_validate(payload))


def test_single_flight(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    started = threading.Event()
    release = threading.Event()

    def blocked(body: Reconcile) -> dict[str, Any]:
        started.set()
        assert release.wait(10)
        return reconcile(body)

    monkeypatch.setattr(reconciliation, "reconcile", blocked)
    with (
        TestClient(
            create(tmp_path, 8181, "once"), base_url=URL, headers={"origin": URL}
        ) as client,
        ThreadPoolExecutor(max_workers=1) as pool,
    ):
        client.headers["X-CSRF-Token"] = client.post(
            API + "/session", json={"token": "once"}
        ).json()["csrf"]
        payload = {"statement": TWO_B, "register": REGISTER, "form": "GSTR-2B"}
        url = API + "/reconcile"
        pending = pool.submit(client.post, url, json=payload)
        try:
            assert started.wait(10)
            assert client.post(url, json=payload).status_code == 429
            assert client.get(API + "/health").status_code == 200
        finally:
            release.set()
        assert pending.result().status_code == 200
        assert client.post(url, json=payload).status_code == 200
