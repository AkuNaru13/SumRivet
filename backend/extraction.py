"""Conservative proposals from labelled fields and explicit line-table headers."""

import re
from typing import Any

LABELS = {
    "number": r"(?:(?:tax )?invoice|bill)(?: (?:no\.?|number))?",
    "date": r"invoice date|bill date|date of issue",
    "due": r"due date|payment due date",
    "currency": r"currency",
    "po": r"(?:purchase order|po)(?: (?:no\.?|number))?",
    "supplierAddress": r"(?:supplier|vendor|seller) address",
    "supplierGSTIN": r"(?:(?:supplier|vendor|seller) )?gstin",
    "pan": r"(?:supplier )?pan",
    "buyerAddress": r"(?:buyer|recipient) address",
    "buyerGSTIN": r"(?:buyer|recipient) gstin",
    "supplier": r"(?:supplier|vendor|seller)(?: name)?",
    "buyer": r"(?:buyer|recipient|customer)(?: name)?|bill(?:ed)? to",
    "base": r"taxable (?:amount|value)|sub ?total",
    "cgst": r"cgst",
    "sgst": r"sgst",
    "igst": r"igst",
    "tax": r"total (?:tax|gst)",
    "total": r"grand total|invoice total|total amount|total invoice value",
}
PRINTED_PERCENT = re.compile(r"[0-9]{1,3}(?:\.[0-9]{1,4})? *%")
RATE = rf"(?: *(?:@? *{PRINTED_PERCENT.pattern}|\( *{PRINTED_PERCENT.pattern} *\)))?"
TAX_KEYS = ("cgst", "sgst", "igst")
MAX_ITEMS = 100
EXTRACTION_VERSION = 7
PACKING_FEE_LABELS = (
    r"(?:packing|handling|freight|shipping|delivery)\s*(?:fees?|charges?)",
    r"packing\s*(?:&|and)?\s*forwarding(?:\s*(?:fees?|charges?))?",
    r"p\s*&\s*f",
)
CHARGE = r"(?P<fee>" + "|".join(PACKING_FEE_LABELS) + r")(?: *\(add to amount due\))?"
STANDALONE = re.compile(CHARGE + r"(?: *\| *| +)([^|]+)", re.I)
# Require an explicit delimiter. Never manufacture a currency or a rate from a label.
LABEL = re.compile(
    r"(?<![^\s|])(?:"
    + "|".join(
        f"(?P<{key}>{rule})" + (RATE if key in TAX_KEYS else "")
        for key, rule in LABELS.items()
    )
    + "|"
    + CHARGE
    + r")(?: *[:#] *| +- +)",
    re.I,
)
COLUMN = ["description", "hsn", "quantity", "price", "discount", "base"]
ALIASES = {
    "description": (
        "description",
        "item",
        "item name",
        "particulars",
        "stock particulars",
        "product",
        "item description",
        "material description",
        "material details",
        "product description",
        "description of goods",
        "goods description",
    ),
    "hsn": ("hsn", "hsn/sac", "sac"),
    "quantity": ("qty", "qty.", "quantity"),
    "price": ("rate", "price", "unit price", "unit rate"),
    "discount": ("discount", "disc", "disc.", "discount amount", "trade rebate"),
    "base": ("taxable value", "taxable amount", "amount"),
    "serial": ("no", "no.", "s.no", "s.no.", "sr no", "sr. no.", "#"),
}
BY_NAME = {alias: k for k, aliases in ALIASES.items() for alias in aliases}
PLAIN_HEADER = re.compile(
    "(?:" + "|".join(map(re.escape, ALIASES["description"])) + ") "
    r"(hsn(?:/sac)? |sac )?(?:qty\.?|quantity) (?:rate|price|unit (?:price|rate)) (discount |disc\.? )?(?:amount|taxable amount|taxable value)",
    re.I,
)
HSN_FIRST = re.compile(
    r"(?:hsn(?:/sac)?|sac) (?:"
    + "|".join(map(re.escape, ALIASES["description"]))
    + r") (?:qty\.?|quantity) (?:discount|disc\.?) (?:rate|price|unit (?:price|rate)) (?:amount|taxable amount|taxable value)",
    re.I,
)


def blank() -> dict[str, Any]:
    return {"raw": None, "status": "missing", "page": None, "box": None}


def add_line(fields: dict[str, Any], index: int) -> None:
    for name in COLUMN:
        fields[f"line.{index}.{name}"] = blank()


GRN_NAME = r"(?:grn|goods receipt note|goods received note|goods receipt|receipt)"
RECEIPT_LABEL = re.compile(
    rf"(?<![^\s|])(?:(?P<grnDate>{GRN_NAME} date)|(?P<grnNumber>{GRN_NAME}(?: (?:no\.?|number))?))(?: *[:#] *| +- +)|"
    + LABEL.pattern,
    re.I,
)


def header(text: str, receipt: bool = False) -> list[str]:
    if "|" in text:
        aliases = {**BY_NAME, "unit": "unit", "uom": "unit", "unit of measure": "unit"}
        if receipt:
            aliases.update(
                {
                    "received": "quantity",
                    "qty received": "quantity",
                    "received qty": "quantity",
                    "received quantity": "quantity",
                    "quantity received": "quantity",
                    "returned": "returned",
                    "returned qty": "returned",
                    "qty returned": "returned",
                    "returned quantity": "returned",
                    "quantity returned": "returned",
                }
            )
        names = [
            aliases.get(cell.strip().casefold(), "")
            for cell in text.strip("|").split("|")
        ]
        if (
            "" not in names
            and len(names) == len(set(names))
            and {"description", "quantity"} <= set(names)
            and (receipt or {"price", "base"} <= set(names))
        ):
            return names
    elif receipt and (
        plain := re.fullmatch(
            r"(?:item|description|particulars|material description) (hsn )?(?:qty|quantity|received(?: qty| quantity)?|qty received) (unit|uom)( returned(?: qty| quantity)?)?",
            text,
            re.I,
        )
    ):
        return [
            "description",
            *(["hsn"] if plain[1] else []),
            "quantity",
            "unit",
            *(["returned"] if plain[3] else []),
        ]
    elif HSN_FIRST.fullmatch(text):
        return ["hsn", "description", "quantity", "discount", "price", "base"]
    elif match := PLAIN_HEADER.fullmatch(text):
        return [
            name
            for name in COLUMN
            if (name != "hsn" or match[1]) and (name != "discount" or match[2])
        ]
    return []


def continuation_row(names: list[str], parts: list[str]) -> bool:
    """Only carry an explicit, delimited schema across adjacent native pages."""
    if len(parts) != len(names):
        return False
    for name, cell in zip(names, parts, strict=True):
        cell = cell.strip()
        if name == "description":
            if not any(c.isalpha() for c in cell):
                return False
        elif name == "unit":
            if not cell:
                return False
        elif name == "hsn":
            if not re.fullmatch("[0-9]{4,8}", cell):
                return False
        elif name == "serial":
            if not re.fullmatch(r"[0-9]{1,4}\.?", cell):
                return False
        elif name == "discount" and PRINTED_PERCENT.fullmatch(cell):
            continue
        elif not re.fullmatch(r"[0-9]+(?:,[0-9]+)*(?:\.[0-9]+)?", cell):
            return False
    return True


def grid_header(line: dict[str, Any]) -> list[str]:
    """Recognize explicit tax-amount columns and order totals, never rate columns."""
    text = " ".join(line["text"].lower().split())
    if line.get("unreadable"):
        text = " ".join(text.replace("/", " ").split())
        text = re.sub(r"\b([ics]) g s t\b", r"\1gst", text)
    tokens = text.replace("unit price", "price").split()
    aliases = {
        **BY_NAME,
        "unit": "price",
        "disc": "discount",
        "taxable": "base",
        "total": "base",
        **{k: k for k in TAX_KEYS},
    }
    names = [aliases.get(t, "") for t in tokens]
    if len(names) != len(set(names)) or not set(COLUMN) <= set(names):
        return []
    extra = set(names) - set(COLUMN)
    if extra in ({"cgst", "sgst"}, {"igst"}) or (not extra and "total" in tokens):
        return names
    return []


def grid_cells(raw: str, names: list[str]) -> list[str]:
    """Use spatial PDF gaps first. A flat OCR row may only expand its description."""
    cells = raw.strip().split("\t")
    if len(cells) == 1:
        words = raw.split()
        i = names.index("description")
        end = len(words) - len(names) + i + 1
        if end <= i:
            return []
        cells = [*words[:i], " ".join(words[i:end]), *words[end:]]
    if not continuation_row(names, cells):
        return []
    return cells


def extract(
    pages: list[list[dict[str, Any]]],
    *,
    mixed_pages: set[int] | None = None,
    receipt: bool = False,
) -> dict[str, Any]:
    fields = {k: blank() for k in LABELS}
    label_pattern = RECEIPT_LABEL if receipt else LABEL
    if receipt:
        fields["grnDate"] = blank()
        fields["grnNumber"] = blank()
    seen_tax: set[str] = set()
    repeated_tax: set[str] = set()
    items = 0
    fees = 0
    warning = ""
    coverage = []
    carry: list[str] = []
    bordered = False
    for page, lines in enumerate(pages, 1):
        matched = False
        unparsed = False
        columns, carry = carry, []
        inherited = separated = bool(columns)
        first_content = True
        continued = False
        prefix: dict[str, Any] | None = None
        grid: list[str] = []
        has_grid = any(grid_header(row) for row in lines)
        order = has_grid and any(
            row["text"].strip().lower() == "purchase order" for row in lines
        )
        party = "buyer" if order else "supplier"
        pending = ""
        for index, line in enumerate(lines):
            previous, prefix = prefix, None
            text = " ".join(line["text"].split())
            if not text:
                continue
            # A footer, blank page or malformed final row breaks the chain.
            carry = []
            at_top, first_content = first_content, False
            if (
                at_top
                and inherited
                and line["source"] == "native"
                and re.fullmatch(
                    rf"continued from (?:folio|page) {page - 1}", text, re.I
                )
            ):
                continued = True
                continue

            def put(
                key: str, value: str, line: dict[str, Any] = line, page: int = page
            ) -> None:
                nonlocal matched
                if not value:
                    return
                matched = True
                old = fields[key]
                candidate = {
                    "raw": value,
                    "status": line["source"],
                    "page": page,
                    "box": line["box"],
                }
                if old["status"] == "ambiguous":
                    return
                if old["raw"] and old["raw"] != value:
                    fields[key] = {
                        **blank(),
                        "status": "ambiguous",
                        "candidates": [old, candidate],
                    }
                elif not old["raw"] or line["source"] == "ocr":
                    fields[key] = candidate

            def charge(match: re.Match[str], value: str) -> None:
                nonlocal fees, warning
                if fees >= MAX_ITEMS:
                    warning = "Charge limit exceeded. Review all pages."
                    return
                fees += 1
                key = "fee" if fees == 1 else f"fee.{fees}"
                fields[key] = blank()
                put(key, value)
                fields[key]["chargeLabel"] = match["fee"]
                fields[key]["additive"] = (
                    "(add to amount due)" in match.group().casefold()
                )

            # Spatial PDF columns and explicit pipes carry the same field order.
            if "\t" in line["text"] and "|" not in text:
                tabbed = line["text"].replace("\t", "|").strip()
                if (columns and separated) or header(tabbed, receipt):
                    text = tabbed
            if has_grid:
                if heading := grid_header(line):
                    grid = heading
                    columns = []
                    inherited = False
                    continue
                if grid:
                    components = [k for k in grid if k in TAX_KEYS]
                    summary = re.fullmatch(
                        r"(sub ?total|total tax|total):\s*(.+)", text, re.I
                    )
                    if summary:
                        label = summary[1].lower()
                        amounts = summary[2].split()
                        if label == "total":
                            keys = ["total"]
                        elif label == "total tax":
                            keys = ["tax"] if len(amounts) == 1 else components
                        else:
                            keys = ["base", *components]
                        if len(keys) == len(amounts) and all(
                            re.fullmatch(r"[\d.,]+", v) for v in amounts
                        ):
                            for k, amt in zip(keys, amounts, strict=True):
                                put(k, amt)
                        else:
                            warning = (
                                "Unclear subtotal columns. Confirm amounts and taxes."
                            )
                        continue
                    cells = grid_cells(line["text"], grid)
                    if cells:
                        if items >= MAX_ITEMS:
                            warning = "Item limit exceeded. Review all pages."
                            continue
                        add_line(fields, items)
                        for k, cell in zip(grid, cells, strict=True):
                            key = f"line.{items}.{k}"
                            fields.setdefault(key, blank())
                            put(
                                key,
                                cell.rstrip(" /")
                                if k == "description" and line.get("unreadable")
                                else cell.strip(),
                            )
                        items += 1
                        continue
                    if re.fullmatch(r"continued on next page[. ]*", text, re.I):
                        continue
                    if not label_pattern.match(text):
                        warning = "Unrecognized table row. Check all amounts and items."
                        continue
                    grid = []
                elif pending:
                    if not label_pattern.search(text) and any(
                        c.isalpha() for c in text
                    ):
                        put(pending, text)
                        pending = ""
                        continue
                    pending = ""
                if re.fullmatch(r"(bill to|vendor):[ /:]*", text, re.I):
                    party = "buyer" if text.lower().startswith("bill") else "supplier"
                    pending = party
                    continue
                if (
                    page == 1
                    and index == 0
                    and (
                        len(lines) > 1
                        and lines[1]["text"].strip().lower()
                        in ("tax invoice", "purchase order")
                        or re.search(r" tax invoice[ /]*$", text, re.I)
                    )
                ):
                    title = re.sub(r" tax invoice[ /]*$", "", text, flags=re.I)
                    if not label_pattern.search(title):
                        put(party, title)
                        continue
                if ref := re.search(
                    r"\b(Invoice No\.?|PO No\.?|PO Ref|Date):\s*(\S+)(?: \(contd\.\))?$",
                    text,
                    re.I,
                ):
                    label = ref[1].lower()
                    left = text[: ref.start()].strip()
                    if label == "date":
                        if not left or (
                            not label_pattern.search(left)
                            and re.search(r"\b[1-9]\d{5}\b", left)
                        ):
                            put("date", ref[2])
                            if left:
                                put(party + "Address", left)
                            continue
                    elif not left or re.match(
                        r"^(?:GSTIN:|Phone:|GS\s*TIN)", left, re.I
                    ):
                        put("po" if label.startswith("po") else "number", ref[2])
                        if gst := re.fullmatch(r"GSTIN:\s*(\S+)", left, re.I):
                            put(party + "GSTIN", gst[1])
                        continue
                if (
                    not grid
                    and not label_pattern.search(text)
                    and re.fullmatch(r"[^:]+ - [1-9]\d{5}", text)
                ):
                    put(party + "Address", text)
                    continue
                if gst := re.fullmatch(r"GSTIN:\s*(\S+)", text, re.I):
                    put(party + "GSTIN", gst[1])
                    continue

            # A dash inside a value (e.g. BILL - 004) is not a label boundary.
            raw = line["text"]
            native_columns = (
                line["source"] == "native" and raw.replace("\t", " ") == text
            )
            if line["source"] == "ocr":
                # Only reinterpret a delimiter after an explicit label, never a value.
                left, sep, right = text.partition(";")
                if sep and label_pattern.fullmatch(left + ":"):
                    text = left + ":" + right.removeprefix(":")
            labels = [
                m
                for m in label_pattern.finditer(text)
                if not m.group().endswith("- ")
                or m.start() == 0
                or text[: m.start()].rstrip().endswith("|")
                or (native_columns and raw[m.start() - 1] == "\t")
            ]
            if labels and not text[: labels[0].start()].strip(" |"):
                columns = []
                inherited = False
                for i, m in enumerate(labels):
                    end = labels[i + 1].start() if i + 1 < len(labels) else len(text)
                    if m.lastgroup:
                        key = m.lastgroup
                        value = text[m.end() : end].strip(" |")
                        if key == "fee":
                            charge(m, value)
                            continue
                        put(key, value)
                        if key in TAX_KEYS:
                            if key in seen_tax:
                                repeated_tax.add(key)
                            seen_tax.add(key)
                            rate = PRINTED_PERCENT.search(m.group())
                            if rate:
                                fields.setdefault(key + "Rate", blank())
                                put(key + "Rate", rate.group())
                continue
            if (standalone := STANDALONE.fullmatch(text.strip(" |"))) and not (
                columns
                and not separated
                and continuation_row(columns, text.rsplit(" ", len(columns) - 1))
            ):
                charge(standalone, standalone[2].strip())
                continue
            names = header(text, receipt)
            if not names and line["source"] == "ocr":
                # Common glyph substitutions only count inside a full heading.
                candidate = re.sub(r"^ltem ", "Item ", text)
                names = header(candidate.replace(" Oty ", " Qty "), receipt)
            if names:
                columns = names
                inherited = False
                separated = "|" in text
                bordered = text.startswith("|") and text.endswith("|")
                continue
            if text.casefold().startswith("item:"):
                columns = []
                inherited = False
                names = COLUMN
                parts = text[5:].split("|")
            elif columns:
                names = columns
                if separated:
                    if bordered and not (text.startswith("|") and text.endswith("|")):
                        parts = []
                    else:
                        parts = (text[1:-1] if bordered else text).split("|")
                elif names[0] == "hsn":
                    code, _, rest = text.partition(" ")
                    parts = [code, *rest.rsplit(" ", len(names) - 2)]
                    if not continuation_row(names, parts):
                        parts = []
                else:
                    parts = text.rsplit(" ", len(names) - 1)
                    if "discount" in names and len(parts) >= 2 and parts[-2] == "%":
                        parts = text.rsplit(" ", len(names))
                        parts[-3:-1] = [" ".join(parts[-3:-1])]
                    if any(
                        not re.fullmatch(r"[0-9.,]+", value)
                        and not (
                            name == "unit"
                            and re.fullmatch(r"[a-zA-Z][a-zA-Z0-9.]*", value)
                        )
                        and not (
                            name == "discount" and PRINTED_PERCENT.fullmatch(value)
                        )
                        for name, value in zip(names[1:], parts[1:], strict=False)
                    ):
                        parts = []
            else:
                if re.search(
                    r"(?:^|[ |])(?:[0-9][0-9.,]*%?[ |]+){2}[0-9][0-9.,]*[ |]*$", text
                ):
                    unparsed = True
                continue
            eligible = (
                separated
                and bool(columns)
                and line["source"] == "native"
                and text.startswith("|") == text.endswith("|") == bordered
                and continuation_row(names, parts)
            )
            if inherited and not eligible:
                columns = []
                inherited = False
                unparsed = True
                continue
            if len(parts) != len(names):
                if (
                    separated
                    and not bordered
                    and columns
                    and columns[0] == "description"
                    and line["source"] == "native"
                    and re.fullmatch(r"[^\W\d_]+(?:[ -][^\W\d_]+){0,7}", text)
                    and not re.search(
                        r"\b(?:total|subtotal|page|continued|note|terms|charges?|fee|freight|tax|discount)\b",
                        text,
                        re.I,
                    )
                ):
                    prefix = line
                warning = "Unrecognized row. Verify the item list."
                continue
            if "serial" in names and not re.fullmatch(
                r"[0-9]{1,4}\.?", parts[names.index("serial")].strip()
            ):
                warning = "Unclear row number. Verify the item list."
                continue
            if items >= MAX_ITEMS:
                warning = "Item limit exceeded. Review all pages."
                continue
            if eligible:
                carry = columns
                continued |= inherited
            add_line(fields, items)
            for name, val in zip(names, parts, strict=True):
                if name != "serial":
                    fields.setdefault(f"line.{items}.{name}", blank())
                    if name == "returned":
                        fields[f"line.{items}.{name}"]["returnRequired"] = True
                    put(f"line.{items}.{name}", val.strip())
            if previous and eligible:
                top, bottom = previous["box"], line["box"]
                height = max(top[3] - top[1], bottom[3] - bottom[1])
                if (
                    0 <= bottom[1] - top[3] <= 2 * height
                    and abs(top[0] - bottom[0]) <= 0.02
                    and top[2] < bottom[2]
                ):
                    desc = fields[f"line.{items}.description"]
                    desc["raw"] = " ".join(previous["text"].split()) + " " + desc["raw"]
                    desc["box"] = [min(top[0], bottom[0]), top[1], bottom[2], bottom[3]]
                    warning = (
                        "Wrapped description. Confirm the joined text and item rows."
                    )
            items += 1
        reasons = []
        if (
            has_grid
            and not order
            and not any(k.endswith((".cgst", ".sgst", ".igst")) for k in fields)
        ):
            reasons.append("Confirm the item total column and applicable taxes.")
        if any(row.get("clipped") for row in lines):
            reasons.append(
                "Text extends beyond the visible PDF. Verify clipped values against a complete copy."
            )
        if any(row.get("unreadable") for row in lines):
            reasons.append(
                "Unsupported font glyphs omitted. Verify multilingual text and columns."
            )

        if continued:
            reasons.append(
                "Possible item rows use the previous page's column order. Verify the continuation."
            )
        if mixed_pages and page in mixed_pages:
            reasons.append("Embedded images alongside PDF text were not read.")
        if unparsed:
            reasons.append("Possible item row without a recognized table header.")
        elif not matched and any(line["text"].strip() for line in lines):
            reasons.append("No supported fields or items were extracted.")
        if reasons:
            coverage.append({"page": page, "detail": " ".join(reasons)})
    ocr_pages = [
        index
        for index, page_lines in enumerate(pages, 1)
        if any(line["source"] == "ocr" for line in page_lines)
    ]
    empty_pages = [
        index
        for index, page_lines in enumerate(pages, 1)
        if not any(line["text"].strip() for line in page_lines)
    ]
    for tax in repeated_tax:
        fields[tax]["repeated"] = True
    fields["total"]["rateCapture"] = EXTRACTION_VERSION
    if coverage:
        fields["total"]["pageWarnings"] = coverage
    if ocr_pages:
        fields["total"]["ocrPages"] = ocr_pages
    if empty_pages:
        fields["total"]["emptyPages"] = empty_pages
    if warning:
        fields["base"]["tableWarning"] = warning
    if not items:
        add_line(fields, 0)
    if receipt:
        fields["invoiceRef"] = fields["number"]
        fields["number"] = fields.pop("grnNumber")
        fields["date"] = fields.pop("grnDate")
        for i in range(max(items, 1)):
            fields.setdefault(f"line.{i}.returned", blank())
    return fields
