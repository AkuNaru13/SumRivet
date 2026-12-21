"""Read-only comparison of an invoice, one order and selected delivery notes."""

from collections import defaultdict
from decimal import Decimal
from typing import Any

from pydantic import Field

from .main import Body
from .validation import amount, monetary, values


class Reference(Body):
    id: str = Field(min_length=1, max_length=80)
    revision: int = Field(ge=1)


class Match(Body):
    revision: int = Field(ge=1)
    order: Reference
    receipts: list[Reference] = Field(min_length=1, max_length=48)
    quantityPercent: str = Field(
        default="0", pattern=r"^(?:[0-9]{1,2}(?:\.[0-9]{1,2})?|100(?:\.00?)?)$"
    )
    priceINR: str = Field(
        default="0", pattern=r"^(?:[0-9]{1,2}(?:\.[0-9]{1,2})?|100(?:\.00?)?)$"
    )


def norm(text: str) -> str:
    return " ".join(text.casefold().split())


class Source:
    def __init__(self, doc: dict[str, Any], title: str):
        self.doc = doc
        self.title = title
        self.fields = doc["fields"]
        self.v = values(self.fields)

    def get(self, key: str) -> str:
        return self.v.get(key, "")

    def evidence(self, key: str) -> dict[str, Any]:
        field = self.fields.get(key, {})
        return {
            "id": self.doc["id"],
            "revision": self.doc["revision"],
            "title": self.title,
            "key": key,
            "value": self.get(key),
            "raw": field.get("raw"),
            "page": field.get("page"),
            "box": field.get("box"),
            "edited": "corrected" in field,
        }


def compare(
    invoice: dict[str, Any],
    order: dict[str, Any],
    receipts: list[dict[str, Any]],
    body: Match,
) -> dict[str, Any]:
    bill = Source(invoice, "Invoice")
    po = Source(order, "PO")
    notes = [Source(r, f"GRN {i}") for i, r in enumerate(receipts, 1)]
    sources = [bill, po, *notes]
    rows: list[dict[str, Any]] = []
    qty_limit, price_limit = Decimal(body.quantityPercent), Decimal(body.priceINR)

    def row(
        label: str, detail: str, refs: list[tuple[Source, str]], ok: bool = False
    ) -> None:
        rows.append(
            {
                "label": label,
                "detail": detail,
                "status": "within" if ok else "review",
                "evidence": [s.evidence(k) for s, k in refs],
            }
        )

    def result() -> dict[str, Any]:
        reviews = sum(r["status"] == "review" for r in rows)
        return {
            "engine": "GRN-1",
            "selection": body.model_dump(),
            "invoiceId": invoice["id"],
            "reviews": reviews,
            "findings": sorted(rows, key=lambda r: r["status"] != "review"),
        }

    # Do not combine deliveries until their identities and PO links are unambiguous.
    for key, title in [
        ("po", "PO reference"),
        ("supplier", "Supplier"),
        ("supplierGSTIN", "Supplier GSTIN"),
        ("buyer", "Buyer"),
        ("buyerGSTIN", "Buyer GSTIN"),
    ]:
        refs = [(s, key) for s in sources]
        present = [norm(s.get(k)) for s, k in refs if s.get(k)]
        if len(set(present)) > 1 or (
            key in ("supplier", "po") and len(present) != len(sources)
        ):
            row(
                title,
                "Missing or conflicting document details. Check the selection.",
                refs,
            )
    for note in notes:
        if note.get("invoiceRef") and norm(note.get("invoiceRef")) != norm(
            bill.get("number")
        ):
            row(
                "Invoice reference",
                "Receipt refers to a different invoice.",
                [(bill, "number"), (note, "invoiceRef")],
            )
    numbers = [norm(s.get("number")) for s in notes]
    if not all(numbers) or len(set(numbers)) != len(numbers):
        row(
            "Receipt identity",
            "Missing or repeated GRN number. Receipts were not added together.",
            [(s, "number") for s in notes],
        )
    if len({s.doc["digest"] for s in sources}) != len(sources):
        row(
            "Repeated document",
            "The same file was selected more than once.",
            [(s, "number") for s in sources],
        )
    if rows:
        return result()
    if not bill.get("number"):
        row("Invoice number", "Check the invoice identity.", [(bill, "number")])
    inr = bill.get("currency") == po.get("currency") == "INR"
    if not inr:
        row(
            "Currency",
            "Unit prices require explicit INR on both invoice and order.",
            [(bill, "currency"), (po, "currency")],
        )

    items: dict[str, list[tuple[Source, str]]] = defaultdict(list)
    for s in sources:
        total = s.fields.get("total", {})
        for issue in total.get("pageWarnings", []):
            row(
                s.title + " page coverage",
                f"Page {issue['page']}. {issue['detail']}",
                [],
            )
            rows[-1]["evidence"] = [
                {
                    **s.evidence("total"),
                    "page": issue["page"],
                    "box": None,
                    "value": "",
                    "raw": None,
                }
            ]
        if warning := s.fields.get("base", {}).get("tableWarning"):
            row(s.title + " table", warning, [(s, "base")])
        if total.get("emptyPages") or total.get("ocrPages"):
            row(
                s.title + " source",
                "Check scanned or unreadable pages against the original.",
                [(s, "number")],
            )
        uncertain = [
            (s, k)
            for k, f in s.fields.items()
            if "corrected" in f or f.get("status") in ("ambiguous", "ocr")
        ]
        if uncertain:
            row(
                s.title + " evidence",
                "Verify edited, ambiguous or scanned values.",
                uncertain,
            )
        for k in s.v:
            if k.endswith(".description"):
                items[norm(s.get(k))].append((s, k.removesuffix("description")))
    if not items:
        row("No lines", "Review the item tables.", [])
    for name, lines in items.items():
        by_source = dict(lines)

        def refs_for(
            column: str, lines: list[tuple[Source, str]] = lines
        ) -> list[tuple[Source, str]]:
            return [(src, prefix + column) for src, prefix in lines]

        title = lines[0][0].get(lines[0][1] + "description") or "Unnamed item"
        if not name or len(by_source) != len(lines):
            row(
                title,
                "Missing or repeated description within a document. Allocate manually.",
                refs_for("description"),
            )
            continue
        if bill not in by_source or po not in by_source or len(lines) < 3:
            missing = []
            if bill not in by_source:
                missing.append("invoice")
            if po not in by_source:
                missing.append("PO")
            if not any(src in by_source for src in notes):
                missing.append("GRN")
            row(
                title,
                "Unallocated item. Missing from " + " and ".join(missing) + ".",
                refs_for("description"),
            )
            continue
        units = {norm(src.get(prefix + "unit")) for src, prefix in lines}
        codes = {src.get(prefix + "hsn") for src, prefix in lines} - {""}
        if len(codes) > 1:
            row(
                title + " · HSN",
                "Conflicting item codes. Check the allocation.",
                refs_for("hsn"),
            )
            continue
        if len(units) != 1 or not any(c.isalpha() for c in next(iter(units))):
            row(
                title + " · Unit",
                "Missing or conflicting units. No conversion applied.",
                refs_for("unit"),
            )
            continue
        if inr:
            prices = refs_for("price", lines[:2])
            a, b = [monetary(src.get(k)) for src, k in prices]
            if a is None or b is None:
                row(
                    title + " · Unit price",
                    "Check missing or invalid INR prices.",
                    prices,
                )
            else:
                row(
                    title + " · Unit price",
                    f"Billed INR {a} · Ordered INR {b} · Difference {a - b:+f}",
                    prices,
                    abs(a - b) <= price_limit,
                )

        qty_refs = refs_for("quantity")
        billed = amount(bill.get(by_source[bill] + "quantity"))
        ordered = amount(po.get(by_source[po] + "quantity"))
        gross = Decimal(0)
        returns = Decimal(0)
        has_returns = False
        valid = True
        for src, prefix in lines[2:]:
            received = amount(src.get(prefix + "quantity"))
            returned = src.get(prefix + "returned")
            if returned:
                has_returns = True
            if returned or src.fields.get(prefix + "returned", {}).get(
                "returnRequired"
            ):
                qty_refs.append((src, prefix + "returned"))
            back = amount(returned) if returned else Decimal(0)
            if (
                received is None
                or back is None
                or back > received
                or src.fields.get(prefix + "returned", {}).get("returnRequired")
                and not returned
            ):
                valid = False
            else:
                gross += received
                returns += back
        net = gross - returns
        if not valid or not billed or not ordered:
            row(
                title + " · Quantity",
                "Check quantities and returns. Returns cannot exceed gross receipts on a GRN.",
                qty_refs,
            )
            continue
        returns_text = f"Returned {returns}" if has_returns else "No returns shown"
        summary = f"Ordered {ordered} · Received {gross} · {returns_text} · Net received {net} · Billed {billed} {next(iter(units))}."
        issues = []
        if net < ordered:
            issues.append(f"Partial delivery · {ordered - net} outstanding")
        if (net - ordered) * 100 > ordered * qty_limit:
            issues.append(f"Over-received by {net - ordered}")
        if (billed - ordered) * 100 > ordered * qty_limit:
            issues.append(f"Over order by {billed - ordered}")
        if abs(billed - net) * 100 > net * qty_limit:
            issues.append(
                f"Billed above receipts by {billed - net}"
                if billed > net
                else f"Unbilled receipts · {net - billed}"
            )
        row(
            title + " · Quantity",
            summary
            + " "
            + " · ".join(issues or [f"Billed − net received = {billed - net:+f}"]),
            qty_refs,
            not issues,
        )
    return result()
