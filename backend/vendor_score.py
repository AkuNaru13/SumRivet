"""Current workspace document quality, never a supplier compliance verdict."""

import re
from collections import Counter, defaultdict
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from .gst import GSTIN_FORMAT
from .validation import compare_order, values


def percent(count: int, total: int) -> str | None:
    if not total:
        return None
    return str(
        (Decimal(count) * 100 / total).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
    )


def scorecards(documents: list[dict[str, Any]]) -> dict[str, Any]:
    """Documents arrive newest first. Each reviewed upload counts at most once."""
    orders: dict[str, list[dict[str, Any]]] = defaultdict(list)
    groups: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    identities: dict[str, set[str]] = defaultdict(set)
    ungrouped = []
    for doc in documents:
        v = values(doc["fields"])
        if doc["kind"] == "po":
            ref = v.get("po") or v.get("number")
            if ref:
                orders[ref.casefold()].append(doc)
            continue
        gstin = v.get("supplierGSTIN", "").upper()
        if not re.fullmatch(GSTIN_FORMAT, gstin, flags=re.ASCII):
            ungrouped.append(
                {
                    "id": doc["id"],
                    "supplier": v.get("supplier"),
                    "number": v.get("number"),
                }
            )
            continue
        name = " ".join(v.get("supplier", "").casefold().split())
        identities[gstin].add(name)
        groups[gstin, name].append(doc)
    cards = []
    for (gstin, _), docs in groups.items():
        statuses: list[str] = []
        issues: Counter[str] = Counter()
        matched = compared = 0
        records = []
        for doc in docs:
            v = values(doc["fields"])
            supplier = v.get("supplier", "")
            run = doc["result"]
            status = run["status"] if run else "Awaiting review"
            if run:
                statuses.append(status)
                issues.update(
                    {
                        re.sub(r"^(Line|Item) \d+", r"\1", check["label"])
                        for check in run["checks"]
                        if check["status"] in ("failed", "review")
                    }
                )
            ref = v.get("po", "")
            candidates = orders.get(ref.casefold(), [])
            po_status = None
            if len(candidates) == 1:
                po = candidates[0]
                other = values(po["fields"])
                other_id = other.get("supplierGSTIN", "").upper()
                same_name = (
                    bool(supplier)
                    and supplier.casefold() == other.get("supplier", "").casefold()
                )
                if same_name and (not other_id or other_id == gstin):
                    other["po"] = other.get("po") or other["number"]
                    compared += 1
                    passed = not any(
                        d["fields"]["total"].get("pageWarnings") for d in (doc, po)
                    ) and all(
                        row["status"] == "passed"
                        for row in compare_order(v, other, Decimal(0))
                    )
                    matched += int(passed)
                    po_status = "Matched" if passed else "Review"
            records.append(
                {
                    "id": doc["id"],
                    "number": v.get("number"),
                    "status": status,
                    "po": po_status,
                }
            )
        checked = len(statuses)
        failed = statuses.count("Failed validation")
        half = checked // 2
        cards.append(
            {
                "gstin": gstin,
                "supplier": values(docs[0]["fields"]).get("supplier", ""),
                "identityConflict": len(identities[gstin]) > 1,
                "invoices": records,
                "checked": checked,
                "failed": failed,
                "failureRate": percent(failed, checked),
                "score": percent(statuses.count("Validated"), checked),
                "issues": dict(
                    sorted(issues.items(), key=lambda pair: (-pair[1], pair[0]))
                ),
                "compared": compared,
                "matched": matched,
                "poRate": percent(matched, compared),
                "trend": {
                    "recent": percent(statuses[:half].count("Validated"), half),
                    "earlier": percent(
                        statuses[half : half * 2].count("Validated"), half
                    ),
                    "size": half,
                }
                if half >= 2
                else None,
            }
        )
    return {"version": "vendor-1", "items": cards, "ungrouped": ungrouped}
