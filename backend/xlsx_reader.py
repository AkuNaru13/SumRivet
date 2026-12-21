"""Restricted OOXML tables. Parse untrusted bytes only in the isolated worker."""

import csv
import io
import json
import re
import sys
import zipfile
from collections.abc import Iterable
from datetime import date, timedelta
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape

LIMIT = 25_000
NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG = "http://schemas.openxmlformats.org/package/2006/relationships"
M = "{" + NS + "}"
LETTERS = "ABCDEFGHIJKLMNO"


def workbook(rows: Iterable[Iterable[str]]) -> bytes:
    """Create plain inline-text templates and synthetic fixtures."""
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(
            "[Content_Types].xml",
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>',
        )
        for path, kind, target in [
            ("_rels/.rels", "officeDocument", "xl/workbook.xml"),
            ("xl/_rels/workbook.xml.rels", "worksheet", "worksheets/sheet1.xml"),
        ]:
            z.writestr(
                path,
                f'<Relationships xmlns="{PKG}"><Relationship Id="rId1" Type="{REL}/{kind}" Target="{target}"/></Relationships>',
            )
        z.writestr(
            "xl/workbook.xml",
            f'<workbook xmlns="{NS}" xmlns:r="{REL}"><sheets><sheet name="B2B" sheetId="1" r:id="rId1"/></sheets></workbook>',
        )
        with z.open("xl/worksheets/sheet1.xml", "w") as sheet:
            sheet.write(
                f'<worksheet xmlns="{NS}"><sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" state="frozen"/></sheetView></sheetViews><cols><col min="1" max="15" width="22" customWidth="1"/></cols><sheetData>'.encode()
            )
            for i, row in enumerate(rows, 1):
                cells = "".join(
                    f'<c r="{LETTERS[j]}{i}" t="inlineStr"><is><t>{escape(v)}</t></is></c>'
                    for j, v in enumerate(row)
                )
                sheet.write(f'<row r="{i}">{cells}</row>'.encode())
            sheet.write(b"</sheetData></worksheet>")
    return out.getvalue()


def check(ok: bool) -> None:
    if not ok:
        raise ValueError("Unsupported workbook")


def xml(z: zipfile.ZipFile, name: str) -> bytes:
    data = z.read(name)
    data.decode("utf-8-sig")
    check(
        b"<!" not in data
        and b"\0" not in data
        and not re.search(rb"""encoding\s*=\s*['"](?!utf-8['"])""", data[:512], re.I)
    )
    return data


def string(node: ET.Element, native: bool = False) -> str:
    check(all(child.tag in (M + "t", M + "r") for child in node))
    value = "".join(t.text or "" for t in node.iter(M + "t"))
    check(
        len(value) <= (512 if native else 100)
        and (
            value.isprintable()
            or (native and value.replace("\n", "").replace("\r", "").isprintable())
        )
        and not re.search(r"_x[0-9a-fA-F]{4}_", value)
    )
    return value


def value(cell: ET.Element, shared: list[str], key: str, modern: bool) -> str:
    kind = cell.get("t", "n")
    check(len(cell) <= 1)
    if not len(cell):
        return ""
    if kind == "inlineStr":
        check(cell[0].tag == M + "is")
        return string(cell[0], key == "portal")
    check(cell[0].tag == M + "v" and not len(cell[0]))
    raw = cell[0].text or ""
    if kind == "s":
        check(raw.isdigit())
        return shared[int(raw)]
    check(kind == "n" and bool(re.fullmatch(r"[0-9]{1,14}(?:\.[0-9]{1,8})?", raw)))
    if key == "portal":
        return "\0" + raw
    check(key not in ("invoice_number", "original_number"))
    if key == "invoice_date":
        serial = int(raw)
        check(modern or serial > 60)
        return (
            (date(1904, 1, 1) if modern else date(1899, 12, 30))
            + timedelta(days=serial)
        ).isoformat()
    if key == "period":
        return raw.zfill(6)
    return raw


def extract(payload: bytes, native: bool = False) -> bytes:
    with zipfile.ZipFile(io.BytesIO(payload)) as z:
        names = z.namelist()
        check(len(names) <= 64 and len({n.casefold() for n in names}) == len(names))
        check(sum(i.file_size for i in z.infolist()) <= 48 * 1024**2)
        for info in z.infolist():
            name = info.filename
            check(not info.flag_bits & 1 and info.compress_type in (0, 8))
            check(
                name == "_rels/.rels"
                or bool(
                    re.fullmatch(r"[\w\[\].-]+(?:/[\w\[\].-]+)*\.(?:xml|rels)", name)
                )
                and ".." not in name
            )
            check(
                not name.startswith(
                    (
                        "xl/externalLinks/",
                        "xl/embeddings/",
                        "xl/connections",
                        "xl/queryTables/",
                    )
                )
            )
            if name.endswith(".rels"):
                for link in ET.fromstring(xml(z, name)):
                    check(
                        link.get("TargetMode", "Internal") == "Internal"
                        and ":" not in link.get("Target", "")
                    )
        check(b"macroEnabled" not in xml(z, "[Content_Types].xml"))
        book = ET.fromstring(xml(z, "xl/workbook.xml"))
        sheets = book.findall(M + "sheets/" + M + "sheet")
        check(
            1 <= len(sheets) <= (24 if native else 1)
            and book.find(M + "externalReferences") is None
        )
        props = book.find(M + "workbookPr")
        system = props.get("date1904", "0") if props is not None else "0"
        check(system in ("0", "1", "true", "false"))
        links = ET.fromstring(xml(z, "xl/_rels/workbook.xml.rels"))
        paths: dict[str, str] = {}
        for sheet in sheets:
            name = sheet.attrib["name"].strip()
            check(
                sheet.get("state", "visible") == "visible"
                and 0 < len(name) <= 31
                and name.isprintable()
            )
            (target,) = [
                link.attrib["Target"]
                for link in links
                if link.get("Id") == sheet.attrib["{" + REL + "}id"]
                and link.get("Type") == REL + "/worksheet"
            ]
            path = target[1:] if target.startswith("/") else "xl/" + target
            check(
                name.casefold() not in {n.casefold() for n in paths}
                and path not in paths.values()
            )
            paths[name] = path
        check(
            sorted(n for n in names if re.fullmatch(r"xl/worksheets/[^/]+\.xml", n))
            == sorted(paths.values())
        )
        shared = []
        if "xl/sharedStrings.xml" in names:
            for _, node in ET.iterparse(io.BytesIO(xml(z, "xl/sharedStrings.xml"))):
                if node.tag == M + "si":
                    shared.append(string(node, native))
                    node.clear()
        if native:
            return portal_tables(z, paths, shared, system in ("1", "true"))
        data = xml(z, path)
    out = io.StringIO(newline="")
    writer = csv.writer(out)
    keys: list[str] = []
    previous = 0
    row_count = 0
    for _, node in ET.iterparse(io.BytesIO(data)):
        check(
            node.tag
            not in (M + "f", M + "mergeCell", M + "hyperlink", M + "sheetProtection")
        )
        if node.tag in (M + "col", M + "sheetFormatPr"):
            check(
                node.get("hidden", "0") in ("0", "false")
                and node.get("zeroHeight", "0") in ("0", "false")
            )
        if node.tag == M + "sheetData":
            check(len(node) == row_count and all(r.tag == M + "row" for r in node))
        if node.tag != M + "row":
            continue
        row_count += 1
        i = int(node.attrib["r"])
        check(previous < i <= LIMIT + 1 and node.get("hidden", "0") in ("0", "false"))
        check(i == 1 or bool(keys))
        cells = [""] * (len(keys) or len(LETTERS))
        used: set[int] = set()
        for cell in node:
            ref = cell.attrib["r"]
            check(cell.tag == M + "c" and ref[1:] == str(i))
            j = LETTERS.index(ref[0])
            check(j < len(cells) and j not in used)
            used.add(j)
            cells[j] = value(
                cell, shared, keys[j] if keys else "", system in ("1", "true")
            )
        if i == 1:
            cells = cells[: max(used) + 1]
            keys = [s.strip().lower() for s in cells]
        for _gap in range(previous + 1, i):
            writer.writerow([])
        writer.writerow(cells if any(cells) else [])
        previous = i
        node.clear()
        check(out.tell() <= 12 * 1024**2)
    check(
        bool(keys)
        and node.tag == M + "worksheet"
        and len(node.findall(M + "sheetData")) == 1
    )
    return out.getvalue().encode()


def column(ref: str) -> int:
    check(bool(re.fullmatch("[A-Z]{1,2}[1-9][0-9]{0,5}", ref)))
    letters = ref.rstrip("0123456789")
    return (
        (26 * (ord(letters[0]) - 64) if len(letters) == 2 else 0)
        + ord(letters[-1])
        - 65
    )


def portal_tables(
    z: zipfile.ZipFile, paths: dict[str, str], shared: list[str], modern: bool
) -> bytes:
    # Transfer only cell literals. Numeric origins use a reserved non-printable prefix.
    out = io.BytesIO()
    out.write(json.dumps([modern, list(paths)]).encode() + b"\n")
    count = 0
    found = set()
    for name, path in paths.items():
        kind = re.sub(r"[\s_-]", "", name.upper())
        if kind not in (
            "B2B",
            "B2BA",
            "SUMMARY",
            "ITCSUMMARY",
            "README",
            "INSTRUCTIONS",
        ):
            check("B2B" not in kind)
            continue
        invoices = kind in ("B2B", "B2BA")
        if invoices:
            check(kind not in found)
            found.add(kind)
        previous = 0
        merged_through = 0
        rows = 0
        for _, node in ET.iterparse(io.BytesIO(xml(z, path))):
            if node.tag in (M + "f", M + "hyperlink"):
                check(not invoices)
            if invoices and node.tag in (M + "col", M + "sheetFormatPr"):
                check(
                    node.get("hidden", "0") in ("0", "false")
                    and node.get("zeroHeight", "0") in ("0", "false")
                )
            if node.tag == M + "mergeCell" and invoices:
                start, end = node.attrib["ref"].split(":")
                check(column(start) <= column(end))
                last = int(end.lstrip("ABCDEFGHIJKLMNOPQRSTUVWXYZ"))
                check(int(start.lstrip("ABCDEFGHIJKLMNOPQRSTUVWXYZ")) <= last <= 30)
                merged_through = max(merged_through, last)
            if node.tag == M + "sheetData":
                check(rows == len(node) and all(x.tag == M + "row" for x in node))
            if node.tag != M + "row":
                continue
            rows += 1
            i = int(node.attrib["r"])
            check(previous < i <= LIMIT + 32)
            previous = i
            if not invoices and i > 20:
                node.clear()
                continue
            check(not invoices or node.get("hidden", "0") in ("0", "false"))
            cells: list[str] = []
            for cell in node:
                ref = cell.attrib["r"]
                j = column(ref)
                check(
                    cell.tag == M + "c"
                    and ref.lstrip("ABCDEFGHIJKLMNOPQRSTUVWXYZ") == str(i)
                    and len(cells) <= j < 52
                )
                if not invoices and cell.find(M + "f") is not None:
                    continue
                cells.extend([""] * (j - len(cells)))
                if (
                    not invoices
                    and cell.get("t", "n") == "n"
                    and (cell.findtext(M + "v") or "").startswith("-")
                ):
                    cells.append("")
                else:
                    cells.append(value(cell, shared, "portal", modern))
            if any(cells):
                count += 1
                out.write(
                    json.dumps([name, i, cells], ensure_ascii=False).encode() + b"\n"
                )
            node.clear()
            check(count <= LIMIT + 256 and out.tell() <= 24 * 1024**2)
        if merged_through:
            out.write(json.dumps([name, 0, [merged_through]]).encode() + b"\n")
        check(node.tag == M + "worksheet" and len(node.findall(M + "sheetData")) == 1)
    check(bool(found))
    return out.getvalue()


if __name__ == "__main__":
    try:
        payload = sys.stdin.buffer.read()
        result = extract(
            payload.removeprefix(b"PORTAL\n"), payload.startswith(b"PORTAL\n")
        )
    except Exception:  # noqa: BLE001 - never send workbook contents in errors
        sys.stdout.buffer.write(b"!")
    else:
        sys.stdout.buffer.write(b"OK\n" + result)
