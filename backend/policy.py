"""Allowlisted, local workspace policies. No user expressions or executable code."""

from collections.abc import Iterator
from decimal import Decimal
from typing import Any, Literal, Self

from pydantic import Field, model_validator
from sqlalchemy.engine import Connection

from .main import Body
from .validation import amount, fraction, monetary, values

LIMITED = {"total", "po", "discount"}
Condition = Literal[
    "total", "po", "discount", "gstin", "supplierGSTIN", "buyerGSTIN", "hsn"
]


class Rule(Body):
    id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,48}$")
    condition: Condition
    operator: Literal["gt", "gte"] | None = None
    threshold: str | None = Field(
        default=None, pattern=r"^(?:0|[1-9][0-9]{0,11})(?:\.[0-9]{1,2})?$"
    )
    message: str = Field(min_length=1, max_length=120)
    enabled: bool = True

    @model_validator(mode="after")
    def valid(self) -> Self:
        if not self.message.isprintable() or self.message.strip() != self.message:
            raise ValueError("Use a short printable message.")
        if self.condition in LIMITED:
            if self.threshold is None or self.operator is None:
                raise ValueError("Comparison required.")
            if self.condition == "discount" and Decimal(self.threshold) > 100:
                raise ValueError("Discount exceeds 100%.")
        elif self.threshold is not None or self.operator is not None:
            raise ValueError("Presence rules cannot have thresholds.")
        return self

    def exceeds(self, value: Decimal) -> bool:
        assert self.threshold is not None
        limit = Decimal(self.threshold)
        return value >= limit if self.operator == "gte" else value > limit


class Draft(Body):
    version: int = Field(ge=0, le=2147483647)
    rules: list[Rule] = Field(max_length=12)

    @model_validator(mode="after")
    def unique(self) -> Self:
        if len({r.id for r in self.rules}) != len(self.rules):
            raise ValueError("Rule IDs must be unique.")
        triggers = set()
        for r in self.rules:
            if not r.enabled:
                continue
            trigger = (
                r.condition,
                r.operator,
                Decimal(r.threshold) if r.threshold else None,
            )
            if trigger in triggers:
                raise ValueError("Duplicate active condition.")
            triggers.add(trigger)
        return self


def discount_percent(v: dict[str, str], prefix: str) -> Decimal | None:
    """Use explicit percentages or a measured discount over a positive INR gross."""
    raw = v.get(prefix + ".discount", "")
    ratio = fraction(raw)
    if ratio is not None:
        return ratio * 100
    discount = monetary(raw)
    qty = amount(v.get(prefix + ".quantity", ""))
    price = monetary(v.get(prefix + ".price", ""))
    if (
        v.get("currency") != "INR"
        or discount is None
        or not qty
        or not price
        or qty > 999999
        or price > 999999999
    ):
        return None
    gross = qty * price
    return discount * 100 / gross if discount <= gross else None


def matches(
    rule: Rule, v: dict[str, str], lines: list[str]
) -> Iterator[tuple[str, bool, str]]:
    """Yield the source key, whether inputs are conclusive, and observed evidence."""
    op = ">=" if rule.operator == "gte" else ">"
    if rule.condition in ("total", "po"):
        if rule.condition == "po" and v.get("po"):
            return
        total = monetary(v.get("total", ""))
        if v.get("currency") != "INR" or total is None:
            yield "total", False, "Confirm the INR total and currency."
        elif rule.exceeds(total):
            note = f"INR {total} {op} {rule.threshold}."
            if rule.condition == "po":
                yield "po", True, "PO reference missing. " + note
            else:
                yield "total", True, note
        return
    if rule.condition == "gstin":
        for key in ("supplierGSTIN", "buyerGSTIN"):
            if not v.get(key):
                yield (
                    key,
                    True,
                    ("Supplier" if key == "supplierGSTIN" else "Buyer")
                    + " GSTIN missing.",
                )
        return
    if rule.condition in ("supplierGSTIN", "buyerGSTIN"):
        if not v.get(rule.condition):
            yield (
                rule.condition,
                True,
                ("Supplier" if rule.condition == "supplierGSTIN" else "Buyer")
                + " GSTIN missing.",
            )
        return
    if not lines:
        yield "base", False, "No item rows available to check."
    for prefix in lines:
        key = prefix + "." + rule.condition
        title = f"Item {int(prefix.split('.')[1]) + 1}"
        if rule.condition == "hsn":
            if not v.get(key):
                yield key, True, title + " HSN missing."
        else:
            rate = discount_percent(v, prefix)
            if rate is None:
                yield (
                    key,
                    False,
                    title
                    + " discount rate unavailable. Check the discount and gross amount.",
                )
            elif rule.exceeds(rate):
                yield (
                    key,
                    True,
                    f"{title} discount {rate.normalize():f}% {op} {rule.threshold}%.",
                )


class Snapshot(Draft):
    created: str | None = None
    engine: Literal["policy-1"] = "policy-1"


def history(c: Connection, before: int = 2147483648, limit: int = 20) -> list[Snapshot]:
    if not c.exec_driver_sql(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='policy_version'"
    ).scalar():
        return []
    items = []
    for version, created, data in c.exec_driver_sql(
        """
        SELECT version,created,reveal(payload,'policy',version,created)
        FROM policy_version WHERE version < ? ORDER BY version DESC LIMIT ?""",
        (before, limit),
    ):
        item = Snapshot.model_validate_json(data)
        if (item.version, item.created) != (version, created):
            raise ValueError("Policy history mismatch")
        items.append(item)
    return items


def current(c: Connection) -> Snapshot:
    items = history(c, limit=1)
    return items[0] if items else Snapshot(version=0, rules=[])


def save(c: Connection, draft: Draft, created: str) -> Snapshot | None:
    head = current(c)
    if head.version != draft.version:
        return None
    if draft.rules == head.rules:
        return head
    new = Snapshot(version=head.version + 1, rules=draft.rules, created=created)
    c.exec_driver_sql("""CREATE TABLE IF NOT EXISTS policy_version(
        version INTEGER PRIMARY KEY, created TEXT NOT NULL, payload BLOB NOT NULL)""")
    c.exec_driver_sql(
        "INSERT INTO policy_version VALUES(?1,?2,seal(?3,'policy',?1,?2))",
        (new.version, created, new.model_dump_json()),
    )
    c.exec_driver_sql("DELETE FROM run")
    return new


TITLES = {
    "total": "Invoice total",
    "po": "PO reference",
    "discount": "Line discount",
    "gstin": "GSTIN",
    "buyerGSTIN": "Buyer GSTIN",
    "supplierGSTIN": "Supplier GSTIN",
    "hsn": "Item HSN",
}


def findings(draft: Draft, fields: dict[str, Any]) -> Iterator[dict[str, Any]]:
    v = values(fields)
    lines = sorted(
        {k.rsplit(".", 1)[0] for k in v if k.startswith("line.")},
        key=lambda k: int(k.split(".")[1]),
    )
    for rule in draft.rules:
        if rule.enabled:
            for key, known, observed in matches(rule, v, lines):
                yield {
                    "label": "Policy - " + TITLES[rule.condition],
                    "status": "review",
                    "key": key,
                    "page": fields.get(key, {}).get("page"),
                    "ruleId": rule.id,
                    "conclusive": known,
                    "detail": observed
                    + " "
                    + (
                        rule.message
                        if known
                        else "Cannot assess policy: " + rule.message
                    ),
                }


def apply(c: Connection, fields: dict[str, Any], result: dict[str, Any]) -> None:
    head = current(c)
    if not head.version:
        return
    result["policy"] = head.model_copy(
        update={"rules": [r for r in head.rules if r.enabled]}
    ).model_dump()
    for finding in findings(head, fields):
        result["checks"].append(finding)
        if result["status"] == "Validated":
            result["status"] = "Needs review"
