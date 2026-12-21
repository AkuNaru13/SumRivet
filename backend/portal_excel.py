"""Map literal portal sheet rows to reviewable B2B evidence."""

import json
import re
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from .reconciliation import MONEY, Entry, Invalid, day, gstin, identifier, money
from .xlsx_reader import LIMIT

ALIASES = {
    "supplier": ["gstin of supplier", "supplier gstin", "gstin of the supplier"],
    "number": [
        "invoice number",
        "invoice no",
        "invoice num",
        "revised invoice number",
        "document number",
    ],
    "original": [
        "original invoice number",
        "original invoice no",
        "original document number",
    ],
    "date": ["invoice date", "revised invoice date", "document date"],
    "value": ["invoice value", "total invoice value", "document value"],
    "taxable": ["taxable value", "total taxable value"],
    "igst": ["integrated tax", "integrated tax amount", "igst", "igst amount"],
    "cgst": ["central tax", "central tax amount", "cgst", "cgst amount"],
    "sgst": [
        "state ut tax",
        "state ut tax amount",
        "state tax",
        "sgst",
        "sgst utgst",
        "state union territory tax",
    ],
    "cess": ["cess", "cess amount"],
    "rate": ["rate", "tax rate", "gst rate"],
    "type": ["invoice type", "document type"],
    "reverse": [
        "supply attract reverse charge",
        "supply attracts reverse charge",
        "supply attract reverse charge y n",
        "whether supply attracts reverse charge",
        "reverse charge",
        "whether supply is eligible for reverse charge",
    ],
    "itc": ["itc availability", "availability of itc", "itc available"],
    "filed": [
        "gstr 1 5 filing status",
        "gstr 1 iff 5 filing status",
        "gstr 1 1a iff 5 filing status",
        "gstr 1 1a iff gstr 5 filing status",
        "gstr 1 filing status",
    ],
    "ims": ["ims status", "action taken in ims"],
    "reason": ["reason", "reason for itc unavailability"],
    "amend": ["amendment made if any", "amendment made", "amended in"],
}


def norm(s: str) -> str:
    return re.sub("[^a-z0-9]+", " ", s.lower()).strip()


LOOKUP = {alias: key for key, aliases in ALIASES.items() for alias in aliases}


def header(
    rows: list[tuple[int, list[str]]], amended: bool
) -> tuple[dict[str, int], int]:
    mapping: dict[str, int] = {}
    required = {"supplier", "number", "date", *MONEY}
    if amended:
        required.add("original")
    original_col = None
    for i, cells in rows:
        if i > 30:
            break
        if mapping and any(
            re.fullmatch("[A-Z0-9]{15}", x.strip().upper()) for x in cells
        ):
            break
        for j, text in enumerate(cells):
            token = norm(text)
            if amended and token in (
                "original details",
                "original invoice details",
                "original document details",
            ):
                original_col = j
            key = LOOKUP.get(token)
            if not key:
                continue
            if amended and original_col is not None:
                if j == original_col and key == "number":
                    key = "original"
                elif j == original_col + 1 and key == "date":
                    continue
            if (key in mapping and mapping[key] != j) or (
                key not in mapping and j in mapping.values()
            ):
                raise Invalid(
                    "Ambiguous portal columns. Check original and revised invoice headings."
                )
            mapping[key] = j
        if required <= mapping.keys():
            if not amended and "original" in mapping:
                raise Invalid("Unexpected original invoice column in B2B.")
            return mapping, i
    raise Invalid(
        "Unsupported portal headings. Check supplier, invoice, original reference and all six amount columns."
    )


PERIOD_LABEL = re.compile(r"\b(?:TAX|RETURN|STATEMENT)\s+PERIOD\b\s*:?\s*")
MONTHS = "JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split()


def month_year(value: str) -> str | None:
    value = value.lstrip("\0").strip()
    if match := re.search(r"\b(20\d\d)[-/ ](0?[1-9]|1[0-2])\b", value):
        return match[2].zfill(2) + match[1]
    if match := re.search(r"\b(0?[1-9]|1[0-2])[-/ ]?(20\d\d)\b", value):
        return match[1].zfill(2) + match[2]
    if match := re.search(r"\b([A-Z]{3})[A-Z]*[-/ ]+(20\d\d)\b", value):
        if match[1] in MONTHS:
            return f"{MONTHS.index(match[1]) + 1:02}{match[2]}"
    return None


def check_metadata(
    rows: list[tuple[int, list[str]]], end: int, recipient: str, period: str, form: str
) -> None:
    pending: set[int] = set()
    for i, cells in rows:
        if i > end:
            break
        values = [c.strip().upper() for c in cells]
        text = " ".join(values)
        for letter in re.findall(r"\bGSTR[\s-]*2\s*([AB])\b", text):
            if not form.endswith(letter):
                raise Invalid("Portal form differs from selection.")
        for found in re.findall(r"\b[0-9]{2}[A-Z0-9]{13}\b", text):
            if found != recipient:
                raise Invalid("Portal recipient differs from confirmation.")
        below: set[int] = set()
        for j, c in enumerate(values):
            if j in pending and month_year(c) not in (None, period):
                raise Invalid("Portal period differs from confirmation.")
            if label := PERIOD_LABEL.search(c):
                raw = c[label.end() :] or next((v for v in values[j + 1 :] if v), "")
                actual = month_year(raw)
                if actual is None:
                    below.add(j)
                elif actual != period:
                    raise Invalid("Portal period differs from confirmation.")
        pending = below


def parse_row(
    cells: list[str],
    cols: dict[str, int],
    modern: bool,
    source: str,
    form: str,
    amended: bool,
) -> tuple[Entry, Decimal | None]:
    def get(key: str) -> str:
        j = cols.get(key, len(cells))
        if j >= len(cells):
            return ""
        if "\n" in cells[j] or "\r" in cells[j]:
            raise Invalid("Unexpected line break in portal data.")
        return cells[j].strip()

    raw = get("date")
    if raw.startswith("\0"):
        serial = int(re.sub(r"\.0+$", "", raw[1:]))
        if not modern and serial <= 60:
            raise Invalid("Unsupported Excel date.")
        issued = (date(1904, 1, 1) if modern else date(1899, 12, 30)) + timedelta(
            days=serial
        )
    else:
        issued = day(raw)
    flags = (
        get("type").upper() not in ("R", "REGULAR")
        or get("reverse").upper() not in ("N", "NO")
        or get("ims").upper() not in ("", "ACCEPTED", "A", "NO ACTION")
        or get("reason") not in ("", "-", "--")
        or get("amend") not in ("", "-", "--")
        or (form == "GSTR-2B" and get("itc").upper() not in ("Y", "YES", "AVAILABLE"))
        or (form == "GSTR-2A" and get("filed").upper() not in ("Y", "YES", "FILED"))
    )
    return Entry(
        gstin(get("supplier")),
        identifier(get("number"), "invoice number"),
        issued,
        {k: money(get(k).lstrip("\0")) for k in MONEY},
        source,
        identifier(get("original"), "original invoice number") if amended else "",
        "Check portal flags or missing status columns." if flags else "",
    ), money(get("rate").lstrip("\0").removesuffix("%").strip())


def combine(items: list[tuple[Entry, Decimal | None]]) -> list[Entry]:
    groups: dict[tuple[str, str], list[tuple[Entry, Decimal | None]]] = defaultdict(
        list
    )
    for entry, rate in items:
        groups[entry.key].append((entry, rate))
    result: list[Entry] = []
    for group in groups.values():
        first = group[0][0]
        rates = {r for _, r in group}
        if (
            not 1 < len(group) <= 50
            or None in rates
            or len(rates) != len(group)
            or first.amounts["value"] is None
            or any(
                e.original
                or e.issued != first.issued
                or e.number != first.number
                or e.amounts["value"] != first.amounts["value"]
                for e, _ in group
            )
        ):
            result.extend(e for e, _ in group)
            continue
        for k in MONEY[1:]:
            values = [e.amounts[k] for e, _ in group]
            first.amounts[k] = (
                None
                if None in values
                else sum((v for v in values if v is not None), Decimal(0))
            )
        first.source = ", ".join(f"{e.source} ({rate}%)" for e, rate in group)
        first.warning = (
            "Distinct rate rows combined for review. Verify rates, flags and amounts."
        )
        result.append(first)
    return result


def native_statement(
    text: str, recipient: str, period: str, form: str
) -> tuple[list[Entry], list[str]]:
    lines = iter(text.splitlines())
    modern, names = json.loads(next(lines))
    tables: dict[str, list[tuple[int, list[str]]]] = defaultdict(list)
    merges: dict[str, int] = defaultdict(int)
    for line in lines:
        name, i, cells = json.loads(line)
        if i == 0:
            merges[name] = cells[0]
        else:
            tables[name].append((i, cells))
    excluded = []
    items: list[tuple[Entry, Decimal | None]] = []
    for name in names:
        kind = re.sub(r"[\s_-]", "", name.upper())
        rows = tables[name]
        if kind not in ("B2B", "B2BA"):
            excluded.append(name)
            check_metadata(rows, 20, recipient, period, form)
            continue
        if not rows:
            continue
        amended = kind == "B2BA"
        cols, end = header(rows, amended)
        if merges[name] > end:
            raise Invalid("Merged portal data rows are unsupported.")
        check_metadata(rows, end, recipient, period, form)
        for i, cells in rows:
            if i <= end:
                continue
            if (
                i == end + 1
                and len(cells) > 6
                and all(c.lstrip("\0") == str(j + 1) for j, c in enumerate(cells))
            ):
                continue
            if len(items) >= LIMIT:
                raise Invalid("Portal exceeds 25,000 B2B rows.")
            try:
                items.append(
                    parse_row(cells, cols, modern, f"{name} row {i}", form, amended)
                )
            except (ValueError, OverflowError) as exc:
                raise Invalid(
                    f"{kind} row {i}. Check dates, references, GSTIN and amounts."
                ) from exc
    if not items:
        raise Invalid("No supported B2B invoices found.")
    return combine(items), excluded
