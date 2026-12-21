"""Conservative INR arithmetic. No statutory rate inference."""

import re
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from .extraction import EXTRACTION_VERSION, PRINTED_PERCENT
from .gst import (
    CHECKSUM_VERSION,
    GSTIN_FORMAT,
    Mode,
    context,
    gstin_checksum,
    inspect_hsn,
)

ENGINE_VERSION = "INR-1.7"
PAISE = Decimal("0.01")


def amount(value: str) -> Decimal | None:
    if not re.fullmatch(
        r"(?:[0-9]{1,12}|[0-9]{1,3}(?:,[0-9]{3}){1,3}|[0-9]{1,2}(?:,[0-9]{2}){1,3},[0-9]{3})(?:\.[0-9]{1,4})?",
        value,
    ):
        return None
    return Decimal(value.replace(",", ""))


def monetary(value: str) -> Decimal | None:
    """Accept explicit rupee prefixes only in monetary cells. Preserve raw evidence."""
    return amount(re.sub(r"^(?:INR\s+|Rs\.?\s+|₹\s*)", "", value, flags=re.I))


def fraction(text: str) -> Decimal | None:
    """Parse an explicit printed percentage, never a presumed tax rate."""
    if not PRINTED_PERCENT.fullmatch(text):
        return None
    percent = Decimal(text[:-1].strip())
    return percent / 100 if percent <= 100 else None


def money(value: Decimal) -> Decimal:
    return value.quantize(PAISE, rounding=ROUND_HALF_UP)


def values(fields: dict[str, Any]) -> dict[str, str]:
    return {
        k: (v.get("corrected", v.get("raw")) or "").strip() for k, v in fields.items()
    }


def check(
    fields: dict[str, Any],
    tolerance: Decimal = Decimal("0.00"),
    *,
    hsn: Mode = "off",
    checksum: bool = False,
) -> dict[str, Any]:
    v = values(fields)
    checks = inspect_hsn(hsn, fields, v)

    def add(label: str, status: str, detail: str, key: str) -> None:
        checks.append(
            {
                "label": label,
                "status": status,
                "detail": detail,
                "key": key,
                "page": fields.get(key, {}).get("page"),
            }
        )

    def compare(label: str, key: str, expected: Decimal | None) -> None:
        printed = monetary(v.get(key, ""))
        if printed is None or expected is None or printed != money(printed):
            add(label, "review", "Check missing inputs or unsupported precision.", key)
            return
        delta = printed - money(expected)
        add(
            label,
            "failed" if abs(delta) > tolerance else "passed",
            f"Expected {money(expected):,.2f} · Reviewed {printed:,.2f} · Difference {delta:+,.2f}",
            key,
        )

    if warning := fields.get("base", {}).get("tableWarning"):
        add("Item table", "review", warning, "base")
    for issue in fields.get("total", {}).get("pageWarnings", []):
        add(
            "Page coverage",
            "review",
            f"Page {issue['page']}. {issue['detail']} Check the original before posting.",
            "total",
        )
        checks[-1]["page"] = issue["page"]
    if unread := fields.get("total", {}).get("emptyPages"):
        add(
            "Page coverage",
            "review",
            "No readable text on page(s) "
            + ", ".join(map(str, unread))
            + ". Check the original.",
            "total",
        )
        checks[-1]["page"] = unread[0]
    if fields.get("total", {}).get("ocrPages") or any(
        f.get("status") == "ocr" for f in fields.values()
    ):
        add(
            "OCR source",
            "review",
            "Confirm scanned values against the source image.",
            "total",
        )
    if any(f.get("status") == "ambiguous" for f in fields.values()):
        add(
            "Conflicting values",
            "review",
            "Resolve repeated labels against the original pages.",
            "number",
        )
    for key in ("number", "supplier", "buyer", "date", "supplierGSTIN", "currency"):
        if not v.get(key):
            add(key, "review", "Required field missing.", key)
    for key, rule in [
        ("supplierGSTIN", GSTIN_FORMAT),
        ("buyerGSTIN", GSTIN_FORMAT),
        ("pan", r"[A-Z]{5}[0-9]{4}[A-Z]"),
    ]:
        if v.get(key):
            valid = re.fullmatch(rule, v[key])
            add(
                {
                    "supplierGSTIN": "Supplier GSTIN",
                    "buyerGSTIN": "Buyer GSTIN",
                    "pan": "PAN",
                }[key],
                "passed" if valid else "review",
                "Format only. Registration unverified."
                if valid
                else "Check identifier format.",
                key,
            )
    if checksum:
        for key, party in (("supplierGSTIN", "Supplier"), ("buyerGSTIN", "Buyer")):
            matches = gstin_checksum(v.get(key, ""))
            detail = {
                True: "Check digit matches. Registration unverified.",
                False: "Check digit mismatch. Compare the identifier with the original.",
                None: "Missing or unsupported identifier. Check the source manually.",
            }[matches]
            add(
                f"{party} GSTIN checksum",
                "passed" if matches else "review",
                detail,
                key,
            )
            checks[-1]["rule"] = CHECKSUM_VERSION
    dates: dict[str, date] = {}
    for key in ("date", "due"):
        if v.get(key):
            try:
                if not re.fullmatch("[0-9]{4}-[0-9]{2}-[0-9]{2}", v[key]):
                    raise ValueError
                dates[key] = date.fromisoformat(v[key])
            except ValueError:
                add(key, "review", "Use an unambiguous YYYY-MM-DD date.", key)
    if "date" in dates and "due" in dates and dates["due"] < dates["date"]:
        add(
            "Date order",
            "review",
            "Due date precedes invoice date. Verify both dates.",
            "due",
        )
    keys = {key.rsplit(".", 1)[0] for key in v if key.startswith("line.")}
    components = [
        name
        for name in ("cgst", "sgst", "igst")
        if any(f"{prefix}.{name}" in fields for prefix in keys)
    ]
    if components:
        add(
            "Printed tax columns",
            "review",
            "Check the printed tax amounts and column alignment. No rates or currency are inferred.",
            "base",
        )
    if not v.get("currency") and components:
        add(
            "Currency",
            "review",
            "Currency is missing. Numeric comparisons only. Confirm the currency before posting.",
            "currency",
        )
    elif v.get("currency") != "INR":
        add("Currency", "review", "Arithmetic requires INR.", "currency")
        return summarize(checks, hsn)
    total = Decimal(0)
    complete = bool(keys)
    for prefix in sorted(keys):
        if not v.get(prefix + ".description"):
            add(
                "Item description",
                "review",
                "Confirm the line description.",
                prefix + ".description",
            )
        qty, price, discount = [
            (amount if k == "quantity" else monetary)(v.get(prefix + "." + k, ""))
            for k in ("quantity", "price", "discount")
        ]
        percent = fraction(v.get(prefix + ".discount", ""))
        if percent is not None and qty is not None and price is not None:
            discount = money(qty * price * percent)
        steps = re.split(r" +then +", v.get(prefix + ".discount", ""), flags=re.I)
        if (
            len(steps) == 2
            and qty is not None
            and price is not None
            and "corrected" not in fields[prefix + ".discount"]
        ):
            first, second = map(fraction, steps)
            if first is not None and second is not None:
                gross = qty * price
                initial = money(gross * first)
                discount = initial + money((gross - initial) * second)
                add(
                    "Successive discounts",
                    "review",
                    "Confirm discount order and per-step rounding.",
                    prefix + ".discount",
                )
        expected = None
        if (
            qty is not None
            and price is not None
            and discount is not None
            and qty
            and qty <= 999999
            and price <= 999999999
            and discount <= qty * price
        ):
            expected = money(qty * price - discount)
            total += expected
        else:
            complete = False
        compare(f"Line {int(prefix.split('.')[1]) + 1}", prefix + ".base", expected)
    compare("Taxable amount", "base", total if complete else None)
    cg, sg, ig = [monetary(v.get(k, "")) for k in ("cgst", "sgst", "igst")]
    tax = None
    if any(x is not None and x != money(x) for x in (cg, sg, ig)):
        add(
            "Tax precision",
            "review",
            "Confirm component amounts with more than two decimal places.",
            "tax",
        )
    elif (
        ig
        and (cg or sg)
        and cg is not None
        and sg is not None
        and all(
            "corrected" not in fields.get(k, {})
            for k in ("cgst", "sgst", "igst", "tax")
        )
    ):
        tax = cg + sg + ig
        add(
            "Mixed GST components",
            "review",
            "Confirm the combination of local and integrated tax. Only the printed sum was checked.",
            "tax",
        )
    elif None not in (cg, sg, ig) and not (ig and (cg or sg)) and bool(cg) == bool(sg):
        tax = sum((x for x in (cg, sg, ig) if x is not None), Decimal(0))
    component_sum = None
    if components:
        printed = []
        for component in components:
            amounts = [monetary(v.get(f"{prefix}.{component}", "")) for prefix in keys]
            expected_tax = None
            if all(n is not None and n == money(n) for n in amounts):
                expected_tax = sum((n for n in amounts if n is not None), Decimal(0))
            compare(component.upper() + " subtotal", component, expected_tax)
            value = monetary(v.get(component, ""))
            if value is not None and value == money(value):
                printed.append(value)
        if len(printed) == len(components) and not any(
            v.get(k) for k in ("cgst", "sgst", "igst") if k not in components
        ):
            component_sum = sum(printed, Decimal(0))
        if v.get("tax"):
            compare("Tax components", "tax", component_sum)
    else:
        compare("Tax components", "tax", tax)
    base, stated = monetary(v.get("base", "")), monetary(v.get("tax", ""))
    if fields.get("total", {}).get("rateCapture") != EXTRACTION_VERSION:
        add(
            "Rate evidence",
            "review",
            "Older extraction. Re-upload to check charges, page coverage, item rows and printed percentages.",
            "total",
        )
    for component in ("cgst", "sgst", "igst"):
        rate_key = component + "Rate"
        label = component.upper() + " rate"
        if fields.get(component, {}).get("repeated"):
            add(
                label,
                "review",
                "Repeated tax rows. Confirm each rate and its taxable base.",
                component,
            )
            continue
        if rate_key not in fields:
            continue
        rate = fraction(v.get(rate_key, ""))
        if (
            rate is None
            or base is None
            or money(base) != base
            or len(keys) != 1
            or not complete
            or fields.get("base", {}).get("tableWarning")
        ):
            add(
                label,
                "review",
                "Check the printed percentage and taxable base. Automatic rate arithmetic requires one complete line.",
                rate_key,
            )
            continue
        compare(label, component, base * rate)
        checks[-1]["detail"] = f"{v[rate_key]} of {base:,.2f} · " + checks[-1]["detail"]
    if (
        not v.get("tax")
        and fields.get("tax", {}).get("status") == "missing"
        and "corrected" not in fields.get("tax", {})
    ):
        stated = component_sum
    subtotal = base + stated if base is not None and stated is not None else None
    due = subtotal
    charges = [k for k in fields if k == "fee" or k.startswith("fee.")]
    seen: set[str] = set()
    for key in charges:
        field = fields[key]
        label = field["chargeLabel"]
        fee = monetary(v[key])
        if (
            not field["additive"]
            or fee is None
            or fee <= 0
            or money(fee) != fee
            or label.casefold() in seen
        ):
            add(
                label,
                "review",
                "Verify the charge, possible duplication and whether it is already included.",
                key,
            )
            due = None
        elif due is not None:
            due += fee
        seen.add(label.casefold())
    compare("Grand total", "total", due)
    if (
        charges
        and checks[-1]["status"] == "failed"
        and monetary(v["total"]) == subtotal
    ):
        detail = checks[-1]["detail"]
        for key in charges:
            add(
                fields[key]["chargeLabel"],
                "failed",
                "Total excludes additional charges. " + detail,
                key,
            )
    return summarize(checks, hsn)


def summarize(checks: list[dict[str, Any]], hsn: Mode) -> dict[str, Any]:
    issues = {c["status"] for c in checks}
    return {
        "status": "Failed validation"
        if "failed" in issues
        else "Needs review"
        if "review" in issues
        else "Validated",
        "checks": checks,
        "profile": "INR-1",
        "engineVersion": ENGINE_VERSION,
        "hsn": context(hsn),
    }


def similar(a: dict[str, str], b: dict[str, str]) -> str | None:
    same = (
        bool(a.get("number"))
        and a["number"].casefold() == b.get("number", "").casefold()
    )
    if same:
        identifier = (
            "supplierGSTIN"
            if a.get("supplierGSTIN") and b.get("supplierGSTIN")
            else "supplier"
        )
        if (
            a.get(identifier)
            and a[identifier].casefold() == b.get(identifier, "").casefold()
        ):
            return "Strong"
        return "Weak"
    x, y = monetary(a.get("total", "")), monetary(b.get("total", ""))
    if x is not None and x == y and a.get("date") and a["date"] == b.get("date"):
        return "Weak"
    return None


def compare_order(
    invoice: dict[str, str], order: dict[str, str], tolerance: Decimal
) -> list[dict[str, str]]:
    """Only align unambiguous normalized descriptions. Never infer ordered balance."""
    rows: list[dict[str, str]] = []

    def norm(value: str) -> str:
        return " ".join(value.casefold().split())

    def row(title: str, left: str, right: str, numeric: bool = False) -> None:
        a, b = invoice.get(left, ""), order.get(right, "")
        matched = bool(a and b) and norm(a) == norm(b)
        delta = ""
        if numeric:
            parse = amount if left.endswith(".quantity") else monetary
            x, y = parse(a), parse(b)
            if (
                x is None
                or y is None
                or invoice.get("currency") != "INR"
                or order.get("currency") != "INR"
            ):
                matched = False
            else:
                delta = str(x - y)
                matched = abs(x - y) <= (
                    Decimal(0) if left.endswith(".quantity") else tolerance
                )
        rows.append(
            {
                "label": title,
                "invoice": a,
                "order": b,
                "delta": delta,
                "status": "passed" if matched else "review",
            }
        )

    for key in ("supplier", "currency", "po", "base", "total"):
        row(key, key, key, key in ("base", "total"))

    def lines(v: dict[str, str]) -> dict[str, list[str]]:
        result: dict[str, list[str]] = {}
        for prefix in sorted({k.rsplit(".", 1)[0] for k in v if k.startswith("line.")}):
            result.setdefault(norm(v.get(prefix + ".description", "")), []).append(
                prefix
            )
        return result

    first, second = lines(invoice), lines(order)
    if not first and not second:
        row("Missing line details", "line.0.description", "line.0.description")
    for desc in sorted(first.keys() | second.keys()):
        lefts, rights = first.get(desc, []), second.get(desc, [])
        if not desc or len(lefts) != 1 or len(rights) != 1:
            rows.append(
                {
                    "label": "Unmatched or repeated item",
                    "invoice": f"{len(lefts)} × {desc}",
                    "order": f"{len(rights)} × {desc}",
                    "delta": "",
                    "status": "review",
                }
            )
            continue
        for col in ("description", "quantity", "price", "base"):
            row(
                desc + " · " + col,
                lefts[0] + "." + col,
                rights[0] + "." + col,
                col != "description",
            )
    return rows
