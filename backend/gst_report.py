"""Formula-free Excel reports generated from server-computed reconciliation results."""

import io
import re
import zipfile
from collections.abc import Iterable, Iterator, Sequence
from typing import Any
from xml.sax.saxutils import escape, quoteattr

from .xlsx_reader import NS, PKG, REL

Sheet = tuple[str, Sequence[int], Iterable[Sequence[str | None]]]
MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml."
STYLES = f"""<styleSheet xmlns="{NS}">
<fonts count="3"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><color rgb="FFFFFFFF"/><name val="Calibri"/></font><font><b/><color rgb="FF9E3415"/><name val="Calibri"/></font></fonts>
<fills count="5"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill><fill><patternFill patternType="solid"><fgColor rgb="FF12334A"/></patternFill></fill><fill><patternFill patternType="solid"><fgColor rgb="FFEAF5F3"/></patternFill></fill><fill><patternFill patternType="solid"><fgColor rgb="FFFFEBDD"/></patternFill></fill></fills>
<borders count="1"><border/></borders><cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>
<cellXfs count="6"><xf xfId="0"/><xf xfId="0" fontId="1" fillId="2" applyFont="1" applyFill="1"><alignment vertical="center"/></xf><xf xfId="0" fillId="3" applyFill="1"/><xf xfId="0" fontId="2" fillId="4" applyFill="1" applyFont="1"/><xf xfId="0" numFmtId="4" applyNumberFormat="1"/><xf xfId="0" numFmtId="4" fillId="3" applyFill="1" applyNumberFormat="1"/></cellXfs>
<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>"""


def col(j: int) -> str:
    return (chr(64 + j // 26) if j >= 26 else "") + chr(65 + j % 26)


def cell(ref: str, text: str, i: int, j: int, numeric: bool) -> str:
    style = 1 if i == 1 else 2 if i % 2 == 0 else 0
    if (
        i > 1
        and j == 0
        and text in ("Mismatch", "Review", "Register only", "Statement only")
    ):
        style = 3
    if numeric and i > 1 and re.fullmatch(r"[0-9]{1,15}", text):
        return f'<c r="{ref}" s="{style}"><v>{text}</v></c>'
    if numeric and i > 1 and re.fullmatch(r"-?[0-9]{1,13}\.[0-9]{2}", text):
        return f'<c r="{ref}" s="{4 + int(i % 2 == 0)}"><v>{text}</v></c>'
    # Excel interprets _xHHHH_ escape sequences even in literal strings.
    safe = re.sub(r"_(?=x[0-9a-fA-F]{4}_)", "_x005F_", text)
    return f'<c r="{ref}" t="inlineStr" s="{style}"><is><t xml:space="preserve">{escape(safe)}</t></is></c>'


def sheets(tables: Sequence[Sheet]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED, compresslevel=3) as z:
        types = f'<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="{MIME}sheet.main+xml"/><Override PartName="/xl/styles.xml" ContentType="{MIME}styles+xml"/>'
        rels = f'<Relationships xmlns="{PKG}"><Relationship Id="style" Type="{REL}/styles" Target="styles.xml"/>'
        book = f'<workbook xmlns="{NS}" xmlns:r="{REL}"><sheets>'
        z.writestr(
            "_rels/.rels",
            f'<Relationships xmlns="{PKG}"><Relationship Id="rId1" Type="{REL}/officeDocument" Target="xl/workbook.xml"/></Relationships>',
        )
        z.writestr("xl/styles.xml", STYLES)
        for index, (name, widths, rows) in enumerate(tables, 1):
            path = f"worksheets/sheet{index}.xml"
            types += (
                f'<Override PartName="/xl/{path}" ContentType="{MIME}worksheet+xml"/>'
            )
            rels += f'<Relationship Id="rId{index}" Type="{REL}/worksheet" Target="{path}"/>'
            book += (
                f'<sheet name={quoteattr(name)} sheetId="{index}" r:id="rId{index}"/>'
            )
            columns = "".join(
                f'<col min="{j}" max="{j}" width="{width}" customWidth="1"/>'
                for j, width in enumerate(widths, 1)
            )
            with z.open("xl/" + path, "w") as f:
                f.write(
                    f'<worksheet xmlns="{NS}"><sheetPr><tabColor rgb="FF087865"/></sheetPr><sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" state="frozen"/></sheetView></sheetViews><cols>{columns}</cols><sheetData>'.encode()
                )
                i = 0
                for i, row in enumerate(rows, 1):
                    cells = "".join(
                        cell(
                            f"{col(j)}{i}",
                            v,
                            i,
                            j,
                            (name in ("Discrepancies", "Evidence") and j >= 11)
                            or (name in ("Reviewer workload", "Priority") and j > 0),
                        )
                        for j, v in enumerate(row)
                        if v is not None and v != ""
                    )
                    f.write(
                        f'<row r="{i}" ht="{28 if i == 1 else 19}" customHeight="1">{cells}</row>'.encode()
                    )
                end = (
                    f'<autoFilter ref="A1:{col(len(widths) - 1)}{i}"/>'
                    if i > 1 and name != "Summary"
                    else ""
                )
                f.write(
                    f'</sheetData>{end}<pageSetup orientation="landscape" fitToWidth="1"/></worksheet>'.encode()
                )
        z.writestr("[Content_Types].xml", types + "</Types>")
        z.writestr("xl/workbook.xml", book + "</sheets></workbook>")
        z.writestr("xl/_rels/workbook.xml.rels", rels + "</Relationships>")
    return buffer.getvalue()


def follow_up_supplier(row: dict[str, Any]) -> str | None:
    """Keep ambiguous supplier identities inside the review workspace."""
    if row["status"] not in ("Mismatch", "Review", "Register only", "Statement only"):
        return None
    if row["reason"] == "Ambiguous supplier candidates.":
        return None
    suppliers = {entry["supplier"] for entry in (row["book"], row["portal"]) if entry}
    return suppliers.pop() if len(suppliers) == 1 else None


def report(result: dict[str, Any], supplier: str | None = None) -> bytes:
    from .reconciliation import MONEY

    summary = [
        [
            "SumRivet  /  GST reconciliation",
            result["form"] + "  ·  " + result["period"],
        ],
        ["Recipient GSTIN", result["recipient"]],
        ["Comparison engine", result["engine"]],
        ["Statement format", result["statementFormat"]],
        ["Register invoices", str(result["registerCount"])],
        ["Statement invoices", str(result["statementCount"])],
        ["Value tolerance (INR)", result["valueTolerance"]],
        ["Tax tolerance (INR)", result["taxTolerance"]],
        *[
            [k, str(result["counts"].get(k, 0))]
            for k in (
                "Exact",
                "Within tolerance",
                "Mismatch",
                "Review",
                "Register only",
                "Statement only",
            )
        ],
        ["Excluded sheets / sections", ", ".join(result["excluded"]) or "None listed"],
        ["Register SHA-256", result["registerHash"]],
        ["Statement SHA-256", result["statementHash"]],
        [
            "Basis",
            "INR differences are register minus statement. Blank amounts are unknown.",
        ],
        [
            "Scope",
            "B2B review only. Confirm recipient, form and period. No credit eligibility decision.",
        ],
        ["Privacy", "Unencrypted local export. Keep private."],
    ]

    def details(exceptions: bool) -> Iterator[list[str | None]]:
        yield [
            "Status",
            "Reason",
            "Register source",
            "Statement source",
            "Register GSTIN",
            "Statement GSTIN",
            "Register invoice",
            "Statement invoice",
            "Original invoice",
            "Register date",
            "Statement date",
            *[
                f"{k.upper()} · {label}"
                for k in MONEY
                for label in ("Books", "Statement", "Delta")
            ],
        ]
        for row in result["rows"]:
            if exceptions and row["status"] in ("Exact", "Within tolerance"):
                continue
            a, b = row["book"] or {}, row["portal"] or {}
            yield [
                row["status"],
                row["reason"],
                a.get("source"),
                b.get("source"),
                a.get("supplier"),
                b.get("supplier"),
                a.get("number"),
                b.get("number"),
                b.get("original"),
                a.get("date"),
                b.get("date"),
                *[
                    v
                    for k in MONEY
                    for v in (
                        a.get("amounts", {}).get(k),
                        b.get("amounts", {}).get(k),
                        row["delta"].get(k),
                    )
                ],
            ]

    widths = [22, 72, 24, 38, 23, 23, 25, 25, 25, 19, 19] + [24] * 18
    if supplier is not None:
        rows = [r for r in result["rows"] if follow_up_supplier(r) == supplier]
        if not rows:
            raise LookupError("No supplier discrepancies")
        result = {**result, "rows": rows}
        cover = [
            [
                "SumRivet  /  Vendor follow-up",
                result["form"] + "  ·  " + result["period"],
            ],
            ["Supplier GSTIN", supplier],
            ["Recipient GSTIN", result["recipient"]],
            ["Discrepancy rows", str(len(rows))],
            [
                "Request",
                "Please check each reference and confirm the amounts or provide corrections.",
            ],
            ["Register only", "Confirm the reference and reporting period."],
            [
                "Statement only",
                "Please provide the corresponding invoice or amendment.",
            ],
            [
                "Review",
                "Check source details and any related amendments or repeated references.",
            ],
            ["Mismatch", "Confirm dates and the INR amounts marked outside tolerance."],
            [
                "Basis",
                "INR differences are register minus statement. Blank amounts are unknown.",
            ],
            [
                "Scope",
                "For review only. No filing or credit determination. Keep this export private.",
            ],
            ["Comparison engine", result["engine"]],
            ["Value tolerance (INR)", result["valueTolerance"]],
            ["Tax tolerance (INR)", result["taxTolerance"]],
        ]
        return sheets(
            [("Summary", [36, 105], cover), ("Discrepancies", widths, details(True))]
        )
    return sheets(
        [
            ("Summary", [36, 96], summary),
            ("Discrepancies", widths, details(True)),
            ("Evidence", widths, details(False)),
        ]
    )
