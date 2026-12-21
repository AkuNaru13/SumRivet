import base64
import hashlib
import io
import zipfile
from decimal import Decimal
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

import pytest
from fastapi.testclient import TestClient

from backend.gst_report import report, sheets
from backend.isolation import verify
from backend.main import API, create
from backend.portal_excel import native_statement
from backend.reconciliation import Invalid, Reconcile, reconcile
from backend.xlsx_reader import M, extract
from scripts.gst_portal_examples import HEAD, RECIPIENT, ROW, example
from tests.test_base import URL
from tests.test_reconciliation import REGISTER, ROOT, TWO_B


def parse(data: bytes, form: str = "GSTR-2B") -> Any:
    return native_statement(extract(data, True).decode(), RECIPIENT, "112026", form)


def table(*rows: list[str]) -> bytes:
    return sheets([("B2B", [23] * len(HEAD), rows)])


def changed(data: bytes, old: str, new: str) -> bytes:
    out = io.BytesIO()
    with (
        zipfile.ZipFile(io.BytesIO(data)) as src,
        zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as dest,
    ):
        assert any(old.encode() in src.read(n) for n in src.namelist())
        for n in src.namelist():
            dest.writestr(n, src.read(n).replace(old.encode(), new.encode()))
    return out.getvalue()


@pytest.mark.parametrize("form", ["GSTR-2A", "GSTR-2B"])
def test_native(form: str) -> None:
    rows, excluded = parse(example(form), form)
    assert excluded == ["Summary", "CDNR"]
    assert len(rows) == 5 and rows[0].source == "B2B row 4"
    assert not rows[0].warning and rows[3].warning
    assert rows[-1].original == "SR-105"
    rate = rows[2]
    assert "row 6" in rate.source and "row 7" in rate.source
    assert rate.warning and rate.amounts["value"] == Decimal("1180")
    assert rate.amounts["taxable"] == Decimal("1000") and rate.amounts[
        "igst"
    ] == Decimal("154")


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("November 2026", "October 2026"),
        ("GSTR-2B", "GSTR-2A"),
        (RECIPIENT, "28ABCDE1234F1Z0"),
        ("Invoice Value", "Unknown"),
        ("Cess (", "Integrated Tax ("),
        ("SR-105</t>", "</t>"),
        ('name="B2B"', 'name="B2B-1"'),
        ('name="B2B"', 'name="B2B" state="hidden"'),
        ('<row r="4"', '<row hidden="1" r="4"'),
        ('<is><t xml:space="preserve">1180</t></is>', "<f>1+1</f><v>1180</v>"),
        (
            "</sheetData>",
            '</sheetData><mergeCells><mergeCell ref="A4:B4"/></mergeCells>',
        ),
        (
            'Target="worksheets/sheet2.xml"',
            'TargetMode="External" Target="worksheets/sheet2.xml"',
        ),
    ],
)
def test_invalid(old: str, new: str) -> None:
    with pytest.raises(ValueError):
        parse(changed(example("GSTR-2B"), old, new))


def test_sparse_numeric_serial_and_merged_header() -> None:
    raw = changed(
        table(HEAD, ROW),
        "</sheetData>",
        '</sheetData><mergeCells><mergeCell ref="A1:B1"/></mergeCells>',
    )
    raw = changed(
        raw,
        't="inlineStr" s="2"><is><t xml:space="preserve">18-11-2026</t></is>',
        't="n"><v>45292</v>',
    )
    assert parse(raw)[0][0].issued.isoformat() == "2024-01-01"
    with pytest.raises(Invalid):
        parse(
            changed(
                raw,
                't="inlineStr" s="2"><is><t xml:space="preserve">SR-101</t></is>',
                't="n"><v>101</v>',
            )
        )


def test_ambiguity_and_blanks() -> None:
    assert len(parse(table(HEAD, ROW, ROW))[0]) == 2
    different = ROW.copy()
    different[8] = "5"
    different[5] = "1180.01"
    assert len(parse(table(HEAD, ROW, different))[0]) == 2
    different[5] = "1180"
    different[11] = ""
    combined = parse(table(HEAD, ROW, different))[0][0]
    assert combined.warning and combined.amounts["cgst"] is None
    assert parse(table(HEAD[:-1], ROW[:-1]))[0][0].warning
    with pytest.raises(Invalid):
        parse(table(HEAD, ROW, ["bad"]))


def test_report_contents() -> None:
    payload = {
        "form": "GSTR-2B",
        "statement": TWO_B,
        "register": REGISTER.replace("SR-104", "=1+2"),
    }
    result = reconcile(Reconcile.model_validate(payload))
    with zipfile.ZipFile(io.BytesIO(report(result))) as book:
        assert book.testzip() is None
        for name in book.namelist():
            assert ET.fromstring(book.read(name)).find(".//" + M + "f") is None
        summary = book.read("xl/worksheets/sheet1.xml")
        assert hashlib.sha256(TWO_B.encode()).hexdigest().encode() in summary
        for i in (2, 3):
            sheet = ET.fromstring(book.read(f"xl/worksheets/sheet{i}.xml"))
            assert sheet.find(M + "autoFilter") is not None
            assert sheet.find(".//" + M + "pane") is not None
            rows = sheet.findall(M + "sheetData/" + M + "row")
            assert len(rows) == (8 if i == 2 else 9)
            assert any(c.text == "=1+2" for c in sheet.iter(M + "t"))
            assert any(c.text == "20.00" for c in sheet.iter(M + "v"))
            assert any(c.get("r") == "AC1" for c in rows[0])


def test_native_api(tmp_path: Path) -> None:
    app = create(tmp_path, 8181, "once")
    url = API + "/reconcile"
    raw = (ROOT / "portal-2b.xlsx").read_bytes()
    payload = {
        "form": "GSTR-2B",
        "statementFormat": "portal",
        "register": REGISTER,
        "statement": base64.b64encode(raw).decode(),
        "portalRecipient": RECIPIENT,
        "portalPeriod": "112026",
    }
    with TestClient(app, base_url=URL, headers={"origin": URL}) as client:
        assert client.post(url, json=payload | {"exportExcel": True}).status_code == 401
        client.headers["X-CSRF-Token"] = client.post(
            API + "/session", json={"token": "once"}
        ).json()["csrf"]
        assert client.post(url, json=payload).status_code == 503
        app.state.verified = verify()
        result = client.post(url, json=payload).json()
        assert result["counts"] == {"Exact": 1, "Mismatch": 1, "Review": 4}
        assert result["statementHash"] == hashlib.sha256(raw).hexdigest()
        assert result["excluded"] == ["Summary", "CDNR"]
        for change in [
            {"portalPeriod": "102026"},
            {"portalRecipient": ""},
            {"form": "GSTR-2A"},
        ]:
            res = client.post(url, json=payload | change)
            assert res.status_code == 422 and RECIPIENT not in res.text
        export = payload | {
            "exportExcel": True,
            "expectedHashes": [result["registerHash"], result["statementHash"]],
        }
        assert (
            client.post(url, json=export | {"register": REGISTER + "\n"}).status_code
            == 409
        )
        res = client.post(url, json=export)
        assert res.status_code == 200 and res.headers["cache-control"] == "no-store"
        assert ".xlsx" in res.headers["content-disposition"]
        assert zipfile.is_zipfile(io.BytesIO(res.content))
        assert client.get(API + "/documents").json()["items"] == []


def test_two_headings_cannot_share_one_amount_cell() -> None:
    headings = HEAD.copy()
    headings[12] = ""
    sub = [""] * 12
    sub[11] = "State/UT Tax"
    with pytest.raises(Invalid):
        parse(table(headings, sub, ROW))


def test_wrapped_header_preserves_data_identity() -> None:
    raw = changed(table(HEAD, ROW), "Invoice number", "Invoice\nnumber")
    assert parse(raw)[0][0].number == "SR-101"
    with pytest.raises(Invalid):
        parse(changed(raw, "SR-101", "SR\n101"))


@pytest.mark.parametrize("period", ["102026", "Oct-2026", "2026-10"])
def test_conflicting_period_below_label(period: str) -> None:
    raw = sheets(
        [
            ("Summary", [22], [["Tax period"], [period]]),
            ("B2B", [22] * len(HEAD), [HEAD, ROW]),
        ]
    )
    with pytest.raises(Invalid):
        parse(raw)


@pytest.mark.parametrize("count", [49, 50, 51])
def test_group_size_boundary(count: int) -> None:
    rows = []
    for i in range(count):
        row = ROW.copy()
        row[8] = str(i)
        rows.append(row)
    entries, _ = parse(table(HEAD, *rows))
    if count <= 50:
        assert len(entries) == 1 and entries[0].warning
        assert entries[0].source.count("B2B row") == count
    else:
        assert len(entries) == count


def test_reject_data_hidden_by_reversed_merge() -> None:
    with pytest.raises(ValueError):
        parse(
            changed(
                table(HEAD, ROW),
                "</sheetData>",
                '</sheetData><mergeCells><mergeCell ref="B2:A1"/></mergeCells>',
            )
        )


def test_invalid_invoice_row_cannot_be_skipped_as_heading() -> None:
    # Incomplete heading, then an invoice followed by another full heading.
    partial = HEAD.copy()
    partial[13] = ""
    with pytest.raises(Invalid):
        parse(table(partial, [ROW[0].lower(), *ROW[1:]], HEAD, ROW))


@pytest.mark.parametrize("n", [29, 30, 31])
def test_header_limit(n: int) -> None:
    raw = table(*([[]] * (n - 1)), HEAD, ROW)
    if n <= 30:
        assert parse(raw)[0][0].source == f"B2B row {n + 1}"
    else:
        with pytest.raises(Invalid):
            parse(raw)


@pytest.mark.parametrize("n", [23, 24, 25])
def test_sheet_limit(n: int) -> None:
    data = sheets(
        [
            ("B2B", [22] * len(HEAD), [HEAD, ROW]),
            *[(f"Other{i}", [22], [["Excluded"]]) for i in range(n - 1)],
        ]
    )
    if n <= 24:
        assert len(parse(data)[1]) == n - 1
    else:
        with pytest.raises(ValueError):
            parse(data)


def test_period_column_and_unrelated_date() -> None:
    raw = sheets(
        [
            (
                "Summary",
                [22, 22],
                [["Tax period", "Generated"], ["112026", "2026-12-03"]],
            ),
            ("B2B", [22] * len(HEAD), [HEAD, ROW]),
        ]
    )
    assert parse(raw)[0][0].number == "SR-101"
    with pytest.raises(Invalid):
        parse(changed(raw, "112026", "102026"))


def test_inline_period_with_surrounding_text() -> None:
    raw = table(["Statement period: October 2026 (monthly)"], HEAD, ROW)
    with pytest.raises(Invalid):
        parse(raw)
