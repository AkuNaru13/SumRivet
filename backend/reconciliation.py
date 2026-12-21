"""Local B2B book-to-statement comparisons. No filing or credit decisions."""

import base64
import csv
import hashlib
import io
import json
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from functools import lru_cache
from typing import Any, Literal

from fastapi import FastAPI
from fastapi.responses import JSONResponse, Response
from pydantic import Field

from . import isolation
from .gst import GSTIN_FORMAT
from .main import API, Body, failure
from .xlsx_reader import LIMIT, workbook

VERSION = "GSTR-B2B-1"

MONEY = ("value", "taxable", "igst", "cgst", "sgst", "cess")
COLUMNS = (
    "recipient_gstin",
    "period",
    "supplier_gstin",
    "invoice_number",
    "invoice_date",
    *MONEY,
)
STATEMENT = (*COLUMNS, "form", "section", "original_number", "review_flag")
TOLERANCE = r"^(?:[0-9]{1,2}(?:\.[0-9]{1,2})?|100(?:\.00?)?)$"


class Reconcile(Body):
    form: Literal["GSTR-2A", "GSTR-2B"]
    statement: str = Field(min_length=1, max_length=16777216)
    register_csv: str = Field(alias="register", min_length=1, max_length=11184812)
    statementFormat: Literal["json", "xlsx", "portal"] = "json"
    portalRecipient: str = Field(default="", max_length=15)
    portalPeriod: str = Field(default="", max_length=6)
    exportExcel: bool = False
    saveHistory: bool = False
    expectedHashes: list[str] | None = Field(default=None, min_length=2, max_length=2)
    registerFormat: Literal["csv", "xlsx"] = "csv"
    valueTolerance: str = Field(default="0", pattern=TOLERANCE)
    taxTolerance: str = Field(default="0", pattern=TOLERANCE)


class Invalid(ValueError):
    """Safe diagnostics, never echo file contents."""


def identifier(raw: Any, field: str) -> str:
    if (
        not isinstance(raw, str)
        or not raw.strip()
        or not raw.isprintable()
        or len(raw) > 100
    ):
        raise Invalid(f"Check {field}. A short text value is required.")
    return raw.strip()


def gstin(raw: Any) -> str:
    text = identifier(raw, "GSTIN")
    if not text.isascii():
        raise Invalid("Check the GSTIN characters.")
    text = text.upper()
    if not re.fullmatch(GSTIN_FORMAT, text):
        raise Invalid("Check recipient and supplier GSTIN formats.")
    return text


def day(raw: Any) -> date:
    text = identifier(raw, "invoice date")
    if len(text) == 10 and text.isascii():
        try:
            if text[4] == text[7] == "-":
                return date.fromisoformat(text)
            if text[2] == text[5] and text[2] in "-/":
                return date.fromisoformat(text[6:] + "-" + text[3:5] + "-" + text[:2])
        except ValueError:
            pass
    for fmt in ("%d-%m-%Y", "%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise Invalid("Check invoice dates. Use DD-MM-YYYY or YYYY-MM-DD.")


def money(raw: Any) -> Decimal | None:
    if raw is None or raw == "":
        return None
    if not re.fullmatch(r"[0-9]{1,14}(?:\.[0-9]{1,2})?", str(raw)):
        raise Invalid(
            "Use non-negative INR amounts with up to two decimals, without commas."
        )
    return raw if isinstance(raw, Decimal) else Decimal(str(raw))


@dataclass(slots=True)
class Entry:
    supplier: str
    number: str
    issued: date
    amounts: dict[str, Decimal | None]
    source: str
    original: str = ""
    warning: str = ""

    @property
    def key(self) -> tuple[str, str]:
        return self.supplier, self.number.casefold()

    def evidence(self) -> dict[str, Any]:
        return {
            "supplier": self.supplier,
            "number": self.number,
            "date": self.issued.isoformat(),
            "source": self.source,
            "original": self.original,
            "amounts": {
                k: format(v, ".2f") if v is not None else None
                for k, v in self.amounts.items()
            },
        }


def books(
    text: str, recipient: str, period: str, *, excel: bool = False, form: str = ""
) -> list[Entry]:
    reader = csv.reader(
        io.StringIO(text.removeprefix("\ufeff"), newline=""), strict=True
    )
    keys = [k.strip().lower() for k in next(reader, [])]
    label = "Statement" if form else "Register"
    if sorted(keys) != sorted(STATEMENT if form else COLUMNS):
        raise Invalid("Use the correct template headers, once each.")
    rows: list[Entry] = []
    for cells in reader:
        if not cells:
            continue
        if len(rows) >= LIMIT:
            raise Invalid(f"{label} exceeds 25,000 invoices.")
        if len(cells) != len(keys):
            raise Invalid(f"Check column count on {label} line {reader.line_num}.")
        item = dict(zip(keys, cells, strict=True))
        try:
            if (
                gstin(item["recipient_gstin"]) != recipient
                or item["period"].strip() != period
            ):
                raise Invalid("Recipient or MMYYYY period differs from the statement.")
            warning = original = ""
            if form:
                section = item["section"]
                if (
                    item["form"] != form
                    or section not in ("B2B", "B2BA")
                    or item["review_flag"] not in ("Y", "N")
                ):
                    raise Invalid("Check form, section and review flag.")
                if section == "B2BA":
                    original = identifier(item["original_number"], "original number")
                elif item["original_number"]:
                    raise Invalid("Only amendments can have original numbers.")
                if item["review_flag"] == "Y":
                    warning = "Statement flag requires manual review."
            rows.append(
                Entry(
                    gstin(item["supplier_gstin"]),
                    identifier(item["invoice_number"], "invoice number"),
                    day(item["invoice_date"]),
                    {k: money(item[k].strip()) for k in MONEY},
                    f"XLSX row {reader.line_num}"
                    if excel
                    else f"CSV line {reader.line_num}",
                    original,
                    warning,
                )
            )
        except Invalid as exc:
            raise Invalid(f"{label} line {reader.line_num}. {exc}") from exc
    return rows


def unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise Invalid("Duplicate JSON keys. Export the statement again.")
    return obj


def number(value: str) -> Decimal:
    if not re.fullmatch(r"-?[0-9]{1,18}(?:\.[0-9]{1,8})?", value):
        raise Invalid("Unsupported numeric format in statement.")
    return Decimal(value)


def obj(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise Invalid("Expected a JSON object in the statement.")
    return value


def array(value: Any) -> list[Any]:
    if not isinstance(value, list):
        raise Invalid("Expected a B2B invoice or item array.")
    return value


def amounts(inv: dict[str, Any], two_b: bool) -> dict[str, Decimal | None]:
    fields = (
        ("txval", "igst", "cgst", "sgst", "cess")
        if two_b
        else ("txval", "iamt", "camt", "samt", "csamt")
    )
    items = "items" if two_b else "itms"
    if items in inv:
        parts = [obj(i) for i in array(inv[items])]
        if not two_b:
            parts = [obj(i.get("itm_det")) for i in parts]
        if not parts or len(parts) > 1000:
            raise Invalid("Check the number of tax items.")
    else:
        return {
            "value": money(inv.get("val")),
            **{
                name: money(inv.get(field))
                for name, field in zip(MONEY[1:], fields, strict=True)
            },
        }
    result = {"value": money(inv.get("val"))}
    for name, field in zip(MONEY[1:], fields, strict=True):
        values = [money(i.get(field)) for i in parts]
        total = (
            None
            if None in values
            else sum((v for v in values if v is not None), Decimal(0))
        )
        if items in inv and field in inv and total != money(inv[field]):
            raise Invalid("Invoice and item-level tax values disagree.")
        result[name] = total
    return result


def portal(text: str) -> tuple[str, str, str, list[Entry], list[str]]:
    data = obj(
        json.loads(
            text.removeprefix("\ufeff"),
            object_pairs_hook=unique,
            parse_int=number,
            parse_float=number,
            parse_constant=number,
        )
    )
    for _ in range(3):
        if "data" not in data or "docdata" in data or "b2b" in data:
            break
        data = obj(data["data"])
    recipient = gstin(data.get("gstin"))
    two_b = "docdata" in data
    period = identifier(data.get("rtnprd" if two_b else "fp"), "statement period")
    if not re.fullmatch(r"(?:0[1-9]|1[0-2])20[0-9]{2}", period):
        raise Invalid("Statement period must be MMYYYY.")
    sections = obj(data["docdata"]) if two_b else data
    if not ("b2b" in sections or "b2ba" in sections) or (
        two_b and ("b2b" in data or "b2ba" in data)
    ):
        raise Invalid("Select a statement with a B2B section in a supported format.")
    if any(str(data.get(k, 1)) != "1" for k in ("fc", "filecnt")):
        raise Invalid(
            "Split statements are unsupported. Select one complete statement."
        )
    excluded = [
        k
        for k, v in sections.items()
        if k not in ("b2b", "b2ba") and isinstance(v, (dict, list)) and v
    ]
    if len(excluded) > 100 or any(
        not re.fullmatch("[A-Za-z0-9_-]{1,50}", k) for k in excluded
    ):
        raise Invalid("Unsupported statement section names.")
    rows: list[Entry] = []
    for section in ("b2b", "b2ba"):
        for index, group in enumerate(array(sections.get(section, []))):
            supplier = gstin(obj(group).get("ctin"))
            for i, record in enumerate(array(group.get("inv"))):
                if len(rows) >= LIMIT:
                    raise Invalid("Statement exceeds 25,000 B2B invoices.")
                path = f"{section}[{index}].inv[{i}]"
                inv = obj(record)
                try:
                    original = (
                        identifier(
                            inv.get("oinum", inv.get("oinvnum")),
                            "original invoice number",
                        )
                        if section == "b2ba"
                        else ""
                    )
                    warning = ""
                    if (
                        inv.get("typ" if two_b else "inv_typ", "R") != "R"
                        or inv.get("rev" if two_b else "rchrg", "N") != "N"
                    ):
                        warning = "Special supply or reverse charge. Check manually."
                    if (
                        inv.get("itcavl", "Y") != "Y"
                        or inv.get("imsStatus", "N") not in ("N", "A")
                        or group.get("cfs", "Y") != "Y"
                    ):
                        warning = "Statement flag requires manual review."
                    rows.append(
                        Entry(
                            supplier,
                            identifier(inv.get("inum"), "invoice number"),
                            day(inv.get("dt" if two_b else "idt")),
                            amounts(inv, two_b),
                            path,
                            original,
                            warning,
                        )
                    )
                except Invalid as exc:
                    raise Invalid(f"{path}. {exc}") from exc
    return ("GSTR-2B" if two_b else "GSTR-2A", recipient, period, rows, excluded)


def source(text: str, excel: bool, limit: int, native: bool = False) -> tuple[str, str]:
    raw = base64.b64decode(text, validate=True) if excel else text.encode()
    if len(raw) > limit * 1024**2:
        raise Invalid(f"File exceeds {limit} MiB.")
    if excel:
        result = isolation.run(b"PORTAL\n" + raw if native else raw, xlsx=True)
        if not result.startswith(b"OK\n"):
            raise Invalid(
                "Use an unmodified supported portal workbook with visible B2B or B2BA sheets and no invoice formulas."
                if native
                else "Use a single visible XLSX template sheet with plain values, text invoice numbers and no formulas."
            )
        text = result[3:].decode()
    return text, hashlib.sha256(raw).hexdigest()


def reconcile(body: Reconcile) -> dict[str, Any]:
    native = body.statementFormat == "portal"
    excel = body.statementFormat != "json"
    text, statement_hash = source(body.statement, excel, 8 if excel else 16, native)
    if native:
        from .portal_excel import native_statement

        recipient = gstin(body.portalRecipient)
        period = body.portalPeriod
        if not re.fullmatch(r"(?:0[1-9]|1[0-2])20[0-9]{2}", period):
            raise Invalid("Confirm the portal MMYYYY period.")
        statement, excluded = native_statement(text, recipient, period, body.form)
    elif excel:
        reader = csv.reader(io.StringIO(text))
        header = [k.strip().lower() for k in next(reader, [])]
        first = next((row for row in reader if row), [])
        if sorted(header) != sorted(STATEMENT) or len(first) != len(header):
            raise Invalid("Use the statement template with at least one invoice.")
        recipient = gstin(first[header.index("recipient_gstin")])
        period = first[header.index("period")].strip()
        if not re.fullmatch(r"(?:0[1-9]|1[0-2])20[0-9]{2}", period):
            raise Invalid("Statement period must be MMYYYY.")
        statement = books(text, recipient, period, excel=True, form=body.form)
        excluded = []
    else:
        form, recipient, period, statement, excluded = portal(text)
        if form != body.form:
            raise Invalid("The selected form does not match the statement layout.")
    register_text, register_hash = source(
        body.register_csv, body.registerFormat == "xlsx", 8
    )
    register = books(
        register_text, recipient, period, excel=body.registerFormat == "xlsx"
    )
    if not register and not statement:
        raise Invalid("Neither file contains B2B invoices.")
    value_limit, tax_limit = Decimal(body.valueTolerance), Decimal(body.taxTolerance)
    groups: dict[tuple[str, str], tuple[list[Entry], list[Entry]]] = defaultdict(
        lambda: ([], [])
    )
    amended: set[tuple[str, str]] = set()
    for side, entries in enumerate((register, statement)):
        for entry in entries:
            groups[entry.key][side].append(entry)
            if entry.original:
                amended.update((entry.key, (entry.supplier, entry.original.casefold())))
    results = []

    def emit(
        status: str,
        reason: str,
        left: Entry | None,
        right: Entry | None,
        deltas: dict[str, str] | None = None,
    ) -> None:
        results.append(
            {
                "status": status,
                "reason": reason,
                "book": left.evidence() if left else None,
                "portal": right.evidence() if right else None,
                "delta": deltas or {},
            }
        )

    missing: dict[tuple[str, date], tuple[list[Entry], list[Entry]]] = defaultdict(
        lambda: ([], [])
    )
    for key, (local, remote) in groups.items():
        if key in amended or len(local) > 1 or len(remote) > 1:
            reason = (
                "Amendment chain. Check original and revised entries."
                if key in amended
                else "Duplicate reference. No automatic pairing."
            )
            for item in local:
                emit("Review", reason, item, None)
            for item in remote:
                emit("Review", reason, None, item)
            continue
        if not local or not remote:
            single = (local or remote)[0]
            missing[(key[1], single.issued)][0 if local else 1].append(single)
            continue
        a, b = local[0], remote[0]
        issues = []
        if a.issued != b.issued:
            issues.append("Invoice date differs")
        unknown = []
        deltas = {}
        changed = False
        for field in MONEY:
            x, y = a.amounts[field], b.amounts[field]
            if x is None or y is None:
                unknown.append(field)
                continue
            diff = x - y
            deltas[field] = format(diff, ".2f")
            changed |= bool(diff)
            if abs(diff) > (
                value_limit if field in ("value", "taxable") else tax_limit
            ):
                issues.append(field.upper() + " outside tolerance")
        if unknown:
            issues.append("Missing amounts: " + ", ".join(unknown))
        if b.warning:
            issues.append(b.warning)
        status = (
            "Review"
            if unknown or b.warning
            else "Mismatch"
            if issues
            else "Within tolerance"
            if changed
            else "Exact"
        )
        emit(
            status,
            ". ".join(issues)
            or ("Differences within limits." if changed else "Compared fields agree."),
            a,
            b,
            deltas,
        )

    for local, remote in missing.values():
        if len(local) == len(remote) == 1:
            emit(
                "Review",
                "Possible supplier GSTIN mismatch. Number and date agree.",
                local[0],
                remote[0],
            )
        elif local and remote:
            for item in local:
                emit("Review", "Ambiguous supplier candidates.", item, None)
            for item in remote:
                emit("Review", "Ambiguous supplier candidates.", None, item)
        else:
            for item in local:
                emit("Register only", "No counterpart in this statement.", item, None)
            for item in remote:
                emit("Statement only", "No counterpart in this register.", None, item)

    return {
        "engine": VERSION,
        "statementFormat": body.statementFormat,
        "registerFormat": body.registerFormat,
        "form": body.form,
        "recipient": recipient,
        "period": period,
        "valueTolerance": body.valueTolerance,
        "taxTolerance": body.taxTolerance,
        "statementHash": statement_hash,
        "registerHash": register_hash,
        "statementCount": len(statement),
        "registerCount": len(register),
        "excluded": excluded,
        "counts": dict(Counter(item["status"] for item in results)),
        "rows": sorted(
            results, key=lambda r: r["status"] in ("Exact", "Within tolerance")
        ),
    }


@lru_cache(maxsize=2)
def blank_template(kind: Literal["register", "statement"]) -> bytes:
    return workbook([COLUMNS if kind == "register" else STATEMENT])


def attach(app: FastAPI, persistent: bool) -> None:
    from . import gst_history

    gst_history.attach(app, app.state.engine, persistent)

    @app.get(API + "/reconcile/template/{kind}")
    def template(kind: Literal["register", "statement"]) -> Response:
        return Response(
            blank_template(kind),
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={
                "Content-Disposition": f'attachment; filename="SumRivet-{kind}.xlsx"'
            },
        )

    @app.post(API + "/reconcile")
    def compare(body: Reconcile) -> Any:
        if (
            body.registerFormat == "xlsx" or body.statementFormat != "json"
        ) and not app.state.verified:
            return failure(
                503, "worker", "Verify the isolated parser before importing Excel."
            )
        try:
            if body.saveHistory and (body.exportExcel or body.expectedHashes is None):
                return failure(
                    422, "save", "Save separately with both source fingerprints."
                )
            result = reconcile(body)
            if body.exportExcel or body.saveHistory:
                if body.expectedHashes is not None and body.expectedHashes != [
                    result["registerHash"],
                    result["statementHash"],
                ]:
                    return failure(409, "changed", "Inputs changed. Reconcile again.")

                if body.saveHistory:
                    return gst_history.save(app.state.engine, result, persistent)
                from .gst_report import report

                return Response(
                    report(result),
                    media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={
                        "Content-Disposition": f'attachment; filename="SumRivet-{body.form}-{result["period"]}.xlsx"'
                    },
                )
            return JSONResponse(result)
        except Invalid:
            return failure(
                422,
                "import",
                "Check the GST form, period, template headers and invoice values.",
            )
        except (ValueError, csv.Error, RecursionError):
            return failure(422, "import", "Check input file formats and encoding.")
        except (RuntimeError, OSError):
            return failure(503, "worker", "Excel worker unavailable or limit exceeded.")
