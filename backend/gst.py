"""Opt-in invoice checks. No registration lookup or product classification."""

import re
from datetime import date
from typing import Any, Literal

GSTIN_FORMAT = r"[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][A-Z0-9]Z[A-Z0-9]"
CHECKSUM_VERSION = "IN-GSTIN-CHECKSUM-1"


def gstin_checksum(value: str) -> bool | None:
    """Ordinary PAN-based GSTIN only. None means unsupported or missing."""
    if not re.fullmatch(GSTIN_FORMAT, value) or value[12] == "0":
        return None
    total = 0
    for index, char in enumerate(value[:14]):
        product = int(char, 36) * (1 + index % 2)
        high, low = divmod(product, 36)
        total += high + low
    return (-total) % 36 == int(value[14], 36)


Mode = Literal["off", "unknown", "upTo5Cr", "over5Cr"]
START = date(2021, 4, 1)
REVIEWED = date(2026, 12, 16)
VERSION = "IN-HSN-B2B-1"
SOURCE = "https://www.gstcouncil.gov.in/sites/default/files/2024-05/notfctn-78-central-tax-english-2020.pdf"
MINIMUM: dict[Mode, int | None] = {
    "off": None,
    "unknown": None,
    "upTo5Cr": 4,
    "over5Cr": 6,
}


def context(mode: Mode) -> dict[str, Any]:
    return {
        "version": VERSION,
        "mode": mode,
        "effectiveFrom": START.isoformat(),
        "reviewedThrough": REVIEWED.isoformat(),
        "source": SOURCE,
        "minimumDigits": MINIMUM[mode],
        "scope": "General taxable B2B goods only. No classification or special rules checked.",
    }


def inspect_hsn(
    mode: Mode, fields: dict[str, Any], values: dict[str, str]
) -> list[dict[str, Any]]:
    if mode == "off":
        return []
    checks: list[dict[str, Any]] = []

    def finding(key: str, label: str, detail: str, passed: bool = False) -> None:
        checks.append(
            {
                "key": key,
                "label": label,
                "detail": detail,
                "page": fields.get(key, {}).get("page"),
                "status": "passed" if passed else "review",
                "rule": VERSION,
            }
        )

    raw_date = values.get("date", "")
    try:
        issued = date.fromisoformat(raw_date)
        if issued.isoformat() != raw_date:
            raise ValueError
    except ValueError:
        finding(
            "date", "HSN scope", "Check the invoice date before applying the HSN rule."
        )
        return checks
    if not START <= issued <= REVIEWED:
        finding(
            "date",
            "HSN scope",
            f"Outside the reviewed date range {START} to {REVIEWED}. Check applicable rules.",
        )
        return checks
    minimum = MINIMUM[mode]
    if minimum is None:
        finding(
            "number",
            "HSN scope",
            "Confirm supplier turnover for the preceding financial year. No digit threshold applied.",
        )
        return checks
    if not values.get("buyerGSTIN"):
        finding(
            "buyerGSTIN",
            "B2B evidence",
            "Buyer GSTIN missing. Confirm the registered recipient and scope.",
        )
    lines = sorted({int(k.split(".")[1]) for k in fields if k.startswith("line.")})
    if not lines:
        finding("base", "HSN evidence", "No items recognized. Check the source.")
    for index in lines:
        key = f"line.{index}.hsn"
        code = values.get(key, "")
        label = f"Item {index + 1} HSN"
        if not code:
            finding(
                key,
                label,
                f"Missing or ambiguous code. Check for at least {minimum} digits.",
            )
        elif not re.fullmatch("[0-9]{4}(?:[0-9]{2}){0,2}", code) or len(code) < minimum:
            finding(
                key,
                label,
                f"Check the printed code. Expected at least {minimum} digits in a supported 4, 6 or 8 digit format.",
            )
        else:
            finding(
                key,
                label,
                f"{len(code)} digits meet the selected {minimum}-digit minimum. Classification unverified.",
                True,
            )
    return checks
