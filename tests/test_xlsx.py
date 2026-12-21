import base64
import hashlib
import io
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.isolation import verify
from backend.main import API, create
from backend.reconciliation import COLUMNS, STATEMENT, Invalid, books
from backend.xlsx_reader import NS, extract, workbook
from tests.test_base import URL
from tests.test_reconciliation import REGISTER, ROOT, ROW, TWO_B


def modified(old: str, new: str, extra: str = "") -> bytes:
    raw = workbook([COLUMNS, ROW.split(",")])
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(raw)) as z, zipfile.ZipFile(out, "w") as dest:
        assert any(old.encode() in z.read(n) for n in z.namelist())
        for n in z.namelist():
            dest.writestr(n, z.read(n).replace(old.encode(), new.encode()))
        if extra:
            dest.writestr(extra, f'<sst xmlns="{NS}"><si><t>0012</t></si></sst>')
    return out.getvalue()


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ('<row r="2">', '<row r="2" hidden="1">'),
        ('<row r="2">', '<row r="25002">'),
        ('r="D2"', 'r="B2"'),
        ('r="D2"', 'r="D3"'),
        ('r="D2"', 'r="P2"'),
        ("<sheet name", '<sheet state="hidden" name'),
        ("<worksheet ", "<!DOCTYPE foo><worksheet "),
        ("<sheetData>", '<mergeCell ref="A1:B1"/><sheetData>'),
        ('Id="rId1"', 'TargetMode="External" Id="rId1"'),
        ('t="inlineStr"><is><t>SR-101</t></is>', 't="n"><v>123</v>'),
        ('t="inlineStr"><is><t>1180.00</t></is>', 't="n"><f>1+1</f><v>2</v>'),
        ('t="inlineStr"><is><t>1180.00</t></is>', 't="e"><v>1</v>'),
    ],
)
def test_reject(old: str, new: str) -> None:
    with pytest.raises(ValueError):
        extract(modified(old, new))


@pytest.mark.parametrize(
    "name",
    [
        "../oops.xml",
        "xl/vbaProject.bin",
        "xl/worksheets/sheet2.xml",
        "xl/externalLinks/link.xml",
    ],
)
def test_parts(name: str) -> None:
    with pytest.raises(ValueError):
        extract(modified("B2B", "B2B", name))


def test_strings_and_serial() -> None:
    data = modified(
        't="inlineStr"><is><t>SR-101</t></is>', 't="s"><v>0</v>', "xl/sharedStrings.xml"
    )
    assert b",0012," in extract(data)
    data = modified('t="inlineStr"><is><t>18-11-2026</t></is>', "><v>45292</v>")
    assert b",2024-01-01," in extract(data)
    assert b",2028-01-02," in extract(modified_date(data))


def modified_date(raw: bytes) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(raw)) as src, zipfile.ZipFile(out, "w") as dest:
        for n in src.namelist():
            dest.writestr(
                n,
                src.read(n).replace(b"<sheets>", b'<workbookPr date1904="1"/><sheets>'),
            )
    return out.getvalue()


def test_statement_flags() -> None:
    def parse(tail: str) -> str:
        text = ",".join(STATEMENT) + "\n\n" + ROW + ",GSTR-2A," + tail
        (entry,) = books(text, "27ABCDE1234F1Z0", "112026", excel=True, form="GSTR-2A")
        assert entry.source == "XLSX row 3"
        return entry.warning

    assert parse("B2B,,Y")
    for bad in ["B2BA,,N", "B2B,101,N", "B2B,,", "CDNR,,Y"]:
        with pytest.raises(Invalid):
            parse(bad)


def test_excel_api(tmp_path: Path) -> None:
    app = create(tmp_path, 8181, "once")
    url = API + "/reconcile"
    register = (ROOT / "register.xlsx").read_bytes()
    statement = (ROOT / "gstr2b.xlsx").read_bytes()
    payload = {
        "form": "GSTR-2B",
        "registerFormat": "xlsx",
        "statementFormat": "xlsx",
        "register": base64.b64encode(register).decode(),
        "statement": base64.b64encode(statement).decode(),
    }
    with TestClient(app, base_url=URL, headers={"origin": URL}) as client:
        assert client.get(url + "/template/register").status_code == 401
        client.headers["X-CSRF-Token"] = client.post(
            API + "/session", json={"token": "once"}
        ).json()["csrf"]
        assert client.post(url, json=payload).status_code == 503
        app.state.verified = verify()
        for kind, headers in [("register", COLUMNS), ("statement", STATEMENT)]:
            template = client.get(url + "/template/" + kind)
            assert extract(template.content).decode().strip() == ",".join(headers)
        expected = client.post(
            url, json={"form": "GSTR-2B", "register": REGISTER, "statement": TWO_B}
        ).json()["counts"]
        for variant in [
            payload,
            payload | {"statement": TWO_B, "statementFormat": "json"},
            payload | {"register": REGISTER, "registerFormat": "csv"},
        ]:
            result = client.post(url, json=variant).json()
            assert result["counts"] == expected
            if variant == payload:
                assert result["registerHash"] == hashlib.sha256(register).hexdigest()
                assert result["statementHash"] == hashlib.sha256(statement).hexdigest()
                assert all(
                    (r["book"] or r["portal"])["source"].startswith("XLSX row ")
                    for r in result["rows"]
                )
        for bad in [
            "bad!",
            base64.b64encode(b"secret").decode(),
            base64.b64encode(b"x" * (8 * 1024**2 + 1)).decode(),
        ]:
            response = client.post(url, json=payload | {"statement": bad})
            assert response.status_code == 422 and "secret" not in response.text
        assert client.get(API + "/documents").json()["items"] == []
