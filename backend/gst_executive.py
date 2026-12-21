"""Calendar-month service monitoring and supplier patterns for local review."""

import io
import json
import re
from bisect import bisect_right
from collections import Counter, defaultdict
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Self

from fastapi import FastAPI, Response
from fastapi.responses import JSONResponse
from pydantic import Field, model_validator
from reportlab.pdfgen.canvas import Canvas
from sqlalchemy import Connection, Engine

from .gst import GSTIN_FORMAT
from .gst_history import Record, entries, scope, summary
from .gst_management import case_histories, monthly_rollup
from .gst_report import follow_up_supplier
from .gst_workflow import Event
from .main import API, Body, failure


def window(month: date) -> list[date]:
    result = [month]
    for _ in range(2):
        result.append((result[-1] - timedelta(days=1)).replace(day=1))
    return result[::-1]


def recurrence(
    c: Connection, months: list[date], cutoff: date, indexes: list[Record] | None = None
) -> Record:
    periods = {m.strftime("%m%Y") for m in months}
    selected: set[tuple[str, str, str]] = set()
    grouped: dict[tuple[Any, ...], Counter[str]] = defaultdict(Counter)
    excluded = 0
    chosen: dict[str, Record] = {}
    for index in entries(c) if indexes is None else indexes:
        period = index["period"]
        key = (index["recipient"], index["form"], period)
        if (
            period not in periods
            or key in selected
            or datetime.fromisoformat(index["created"]).astimezone().date() > cutoff
        ):
            continue
        selected.add(key)
        chosen[index["id"]] = index
    if chosen:
        marks = ",".join("?" for _ in chosen)
        rows = c.exec_driver_sql(
            f"SELECT id,reveal(payload,'gst-snapshot-1',id) FROM gst_snapshot WHERE id IN ({marks})",
            tuple(chosen),
        )
        for identifier, raw in rows:
            index = chosen.pop(identifier)
            period = index["period"]
            item = json.loads(raw)
            if item["id"] != identifier or summary(item) != index:
                raise ValueError("Comparison mismatch")
            for row in item["result"]["rows"]:
                supplier = follow_up_supplier(row)
                if supplier:
                    grouped[(*scope(index), supplier, row["status"])][period] += 1
                elif row["status"] == "Review":
                    excluded += 1
            del item
        if chosen:
            raise ValueError("Comparison unavailable")
    results = []
    for (
        recipient,
        form,
        engine,
        value,
        tax,
        supplier,
        status,
    ), counts in grouped.items():
        if len(counts) < 2:
            continue
        results.append(
            {
                "recipient": recipient,
                "form": form,
                "engine": engine,
                "valueTolerance": str(value),
                "taxTolerance": str(tax),
                "supplier": supplier,
                "status": status,
                "months": len(counts),
                "rows": sum(counts.values()),
                "counts": [counts[m.strftime("%m%Y")] for m in months],
            }
        )
    results.sort(key=lambda r: (-r["months"], -r["rows"], r["supplier"], r["status"]))
    return {"patterns": results, "excluded": excluded, "comparisons": len(selected)}


EXEC = API + "/reconcile/executive"
SLA = API + "/reconcile/sla"
LEVELS = ("Urgent", "High", "Normal", "Low")


class Targets(Body):
    version: int = Field(ge=0)
    hours: dict[str, int]

    @model_validator(mode="after")
    def valid(self) -> Self:
        if set(self.hours) != set(LEVELS):
            raise ValueError("Four priorities required")
        values = [self.hours[k] for k in LEVELS]
        if values != sorted(values) or not 1 <= values[0] <= values[-1] <= 8760:
            raise ValueError("Use ascending targets in hours")
        return self


class Policy(Targets):
    effective: str


def policies(c: Connection) -> list[Policy]:
    result = [
        Policy(
            version=0,
            hours=dict(zip(LEVELS, (8, 24, 72, 168), strict=True)),
            effective="",
        )
    ]
    if c.exec_driver_sql(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='gst_sla'"
    ).scalar():
        for version, raw in c.exec_driver_sql(
            "SELECT version,reveal(payload,'gst-sla-1',version) FROM gst_sla ORDER BY version"
        ):
            rule = Policy.model_validate_json(raw)
            if (
                version != len(result)
                or version != rule.version
                or rule.effective <= result[-1].effective
            ):
                raise ValueError("Inconsistent SLA versions")
            result.append(rule)
    return result


def save_policy(c: Connection, body: Targets, now: datetime) -> Response:
    prior = policies(c)[-1]
    stamp = now.astimezone(UTC).isoformat()
    if body.version != prior.version or stamp <= prior.effective:
        return failure(409, "stale", "Refresh targets and check the PC clock.")
    if body.hours == prior.hours:
        return JSONResponse(prior.model_dump())
    current = Policy(version=prior.version + 1, effective=stamp, hours=body.hours)
    c.exec_driver_sql(
        "CREATE TABLE IF NOT EXISTS gst_sla(version INTEGER PRIMARY KEY,payload BLOB NOT NULL)"
    )
    c.exec_driver_sql(
        "INSERT INTO gst_sla VALUES(?1,seal(?2,'gst-sla-1',?1))",
        (current.version, current.model_dump_json()),
    )
    return JSONResponse(current.model_dump(), status_code=201)


def evaluate(
    rules: list[Policy],
    opened: datetime,
    priority: str,
    at: datetime,
    closed: bool = False,
) -> Record:
    opened = opened.astimezone(UTC)
    rule = rules[bisect_right(rules, opened.isoformat(), key=lambda r: r.effective) - 1]
    hours = rule.hours[priority]
    span = timedelta(hours=hours)
    elapsed = at.astimezone(UTC) - opened
    if closed:
        state = "Met" if elapsed <= span else "Missed"
    elif elapsed > span * 3 / 2:
        state = "Escalated"
    elif elapsed > span:
        state = "Breached"
    elif elapsed >= span * 4 / 5:
        state = "Due soon"
    else:
        state = "On track"
    return {
        "state": state,
        "hours": hours,
        "deadline": (opened + span).isoformat(),
        "version": rule.version,
    }


def queue_sla(
    c: Connection, key: str, item: Record, states: dict[int, Event], now: datetime
) -> dict[int, Record]:
    rules = policies(c)
    saved = datetime.fromisoformat(item["created"])
    starts: dict[int, datetime] = {}
    if any(e.version > 1 for e in states.values()):
        previous = None
        for pos, raw in c.exec_driver_sql(
            """SELECT position,reveal(payload,'gst-event-1',snapshot,position,version)
            FROM gst_event WHERE snapshot=? ORDER BY position,version""",
            (key,),
        ):
            event = Event.model_validate_json(raw)
            if previous == pos:
                starts[pos] = datetime.fromisoformat(event.created)
            previous = pos if event.status == "Resolved" else None
    result = {-1: evaluate(rules, saved, "Normal", now)}
    for pos, event in states.items():
        closed = event.status == "Resolved"
        at = datetime.fromisoformat(event.created) if closed else now
        result[pos] = evaluate(
            rules, starts.get(pos, saved), event.priority, at, closed
        )
    return result


def ratio(met: int, total: int) -> str | None:
    if not total:
        return None
    return str(
        (Decimal(met) * 100 / total).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
    )


def period_rollup(
    month: date, now: datetime, rules: list[Policy]
) -> tuple[Callable[[datetime, int, list[Event]], None], Callable[[], Record]]:
    today = now.astimezone().date()
    next_month = (month.replace(day=28) + timedelta(days=4)).replace(day=1)
    cutoff = (
        now
        if next_month > today
        else (
            datetime.combine(next_month, datetime.min.time())
            - timedelta(microseconds=1)
        ).astimezone(UTC)
    )
    counts: dict[str, Counter[str]] = defaultdict(Counter)

    def track(
        name: str, priority: str, opened: datetime, closed: datetime | None, n: int
    ) -> None:
        status = evaluate(
            rules, opened, priority, closed or cutoff, closed is not None
        )["state"]
        counts[name][status] += n

    add, monthly = monthly_rollup(month, today, track)

    def stats(values: Counter[str]) -> Record:
        return {
            "met": values["Met"],
            "missed": values["Missed"],
            "dueSoon": values["Due soon"],
            "breached": values["Breached"] + values["Escalated"],
            "escalated": values["Escalated"],
            "attainment": ratio(values["Met"], values["Met"] + values["Missed"]),
        }

    def finish() -> Record:
        data = monthly()
        total: Counter[str] = Counter()
        for reviewer in data["reviewers"]:
            values = counts[reviewer["reviewer"]]
            total.update(values)
            reviewer.update(stats(values))
        return {**data, **stats(total)}

    return add, finish


def executive(c: Connection, start: date, now: datetime) -> Record:
    months = window(start)
    rules = policies(c)
    indexes = entries(c)
    rollups = [period_rollup(m, now, rules) for m in months]
    cutoff = min(
        now.astimezone().date(),
        (start.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1),
    )
    for case in case_histories(c, indexes, cutoff):
        for add, _ in rollups:
            add(*case)
    periods = [finish() for _, finish in rollups]
    return {
        "periods": periods,
        "generated": now.isoformat(),
        **recurrence(c, months, cutoff, indexes),
    }


def attach(app: FastAPI, engine: Engine) -> None:
    @app.get(SLA)
    def settings() -> list[Record]:
        with engine.begin() as c:
            return [r.model_dump() for r in reversed(policies(c))]

    @app.post(SLA)
    def update(body: Targets) -> Response:
        with engine.begin() as c:
            return save_policy(c, body, datetime.now(UTC))

    @app.get(EXEC)
    def dashboard(month: str = "", pdf: bool = False) -> Response:
        now = datetime.now(UTC)
        today = now.astimezone().date()
        month = month or today.isoformat()[:7]
        try:
            start = date.fromisoformat(month + "-01")
            if not date(2000, 1, 1) <= start <= today or start.isoformat()[:7] != month:
                raise ValueError
        except ValueError:
            return failure(
                422, "month", "Select a current or past month from 2000 onwards."
            )
        with engine.begin() as c:
            data = executive(c, start, now)
        if not pdf:
            return JSONResponse(data)
        return Response(
            render_pdf(data),
            media_type="application/pdf",
            headers={
                "Content-Disposition": f'attachment; filename="SumRivet-executive-{month}.pdf"'
            },
        )


def render_pdf(data: Record) -> bytes:
    periods = data["periods"]
    current = periods[-1]
    output = io.BytesIO()
    pdf = Canvas(output, pagesize=(595, 842), pageCompression=1)
    pdf.setTitle("SumRivet | Executive review " + current["month"])
    ink = "#102B44"
    teal = "#00715E"
    muted = "#456079"
    page = 0
    y = 0

    def text(
        x: int,
        top: int,
        value: object,
        size: int = 10,
        color: str = ink,
        bold: bool = False,
        right: bool = False,
    ) -> None:
        pdf.setFillColor(color)
        pdf.setFont("Helvetica-Bold" if bold else "Helvetica", size)
        draw = pdf.drawRightString if right else pdf.drawString
        draw(x, top, str(value))

    def band(top: int, height: int, color: str) -> None:
        pdf.setFillColor(color)
        pdf.rect(32, top - height, 531, height, fill=1, stroke=0)

    def header() -> None:
        nonlocal page, y
        if page:
            pdf.showPage()
        page += 1
        text(32, 800, "SumRivet", 17, teal, True)
        text(
            563,
            802,
            "EXECUTIVE REVIEW    /    " + current["month"],
            10,
            ink,
            True,
            True,
        )
        band(787, 2, teal)
        band(52, 1, "#CDDFE5")
        text(
            32,
            34,
            "Internal use   /   Unencrypted   /   Local workflow records only",
            9,
            muted,
        )
        text(563, 34, f"SumRivet     {page:02d}", 9, ink, True, True)
        y = 757

    def section(name: str, columns: list[tuple[int, str]]) -> None:
        nonlocal y
        if y < 155:
            header()
        text(32, y, name, 14, ink, True)
        y -= 12
        band(y, 23, ink)
        for i, (x, label) in enumerate(columns):
            text(x, y - 15, label, 9, "#FFFFFF", True, i != 0)
        y -= 23

    def table(
        name: str, columns: list[tuple[int, str]], rows: list[list[object]]
    ) -> None:
        nonlocal y
        section(name, columns)
        if not rows:
            text(40, y - 16, "No activity in this window.", 10, muted)
            y -= 22
        for i, row in enumerate(rows):
            if y < 89:
                header()
                section(name + "  /  continued", columns)
            if i % 2 == 0:
                band(y, 22, "#EFF6F7")
            for j, ((x, _), value) in enumerate(zip(columns, row, strict=True)):
                text(x, y - 15, "-" if value is None else value, 9, ink, False, j != 0)
            y -= 22
        y -= 28

    def percent(value: object) -> str:
        return "-" if value is None else f"{value}%"

    header()
    text(32, 750, "Resolution performance", 24, ink, True)
    text(
        32,
        728,
        "Through "
        + current["through"]
        + "   /   All saved comparisons   /   Local calendar",
        10,
        muted,
    )
    band(709, 64, "#E8F5F1")
    for i, (label, value) in enumerate(
        [
            ("Outstanding", current["outstanding"]),
            ("Past SLA", current["breached"]),
            ("Escalated", current["escalated"]),
            ("Met SLA", percent(current["attainment"])),
        ]
    ):
        text(44 + 130 * i, 688, label, 10, muted)
        text(44 + 130 * i, 660, value, 19, teal, True)
    y = 614
    table(
        "Three-month trend",
        [
            (40, "Month"),
            (181, "Open"),
            (257, "Overdue"),
            (332, "Closures"),
            (408, "Mean h"),
            (480, "Missed"),
            (555, "Met SLA"),
        ],
        [
            [
                m["month"],
                m["outstanding"],
                m["overdue"],
                m["closures"],
                m["meanHours"],
                m["missed"],
                percent(m["attainment"]),
            ]
            for m in periods
        ],
    )
    text(32, y, "How to read this report", 13, ink, True)
    for line in [
        "Met SLA counts closures within target. A dash means there were no closures.",
        "Each reopening starts another cycle. Waiting time counts. Priority changes keep the original clock.",
        "Overdue refers to follow-up dates. Escalated cases are included in past SLA after 150% of target.",
        "Workload counts each saved comparison. Closures use reviewer labels at the time of resolution.",
        "Vendor patterns use the latest comparable save per statement period. They do not imply fault.",
        "Reviewer labels use escaped characters outside ASCII. Vendor codes show only the last four characters.",
    ]:
        y -= 16
        text(32, y, line, 9, muted)
    y -= 36
    labels = sorted({r["reviewer"] for m in periods for r in m["reviewers"]})
    lookup = [{r["reviewer"]: r for r in m["reviewers"]} for m in periods]
    rows = []
    for ordinal, label in enumerate(labels, 1):
        safe = (
            re.sub(GSTIN_FORMAT, "[masked]", label, flags=re.I)
            .encode("ascii", "backslashreplace")
            .decode()
        )
        name = f"{ordinal}. " + (safe or "Unassigned")
        if pdf.stringWidth(name, "Helvetica", 9) > 159:
            name = name[:48]
            while pdf.stringWidth(name + "...", "Helvetica", 9) > 159:
                name = name[:-1]
            name += "..."
        for month, group in zip(periods, lookup, strict=True):
            if label in group:
                r = group[label]
                rows.append(
                    [
                        name,
                        month["month"],
                        r["outstanding"],
                        r["closures"],
                        r["meanHours"],
                        r["missed"],
                        percent(r["attainment"]),
                    ]
                )
    table(
        "Reviewer trends",
        [
            (40, "Reviewer"),
            (254, "Month"),
            (298, "Open"),
            (361, "Closures"),
            (423, "Mean h"),
            (483, "Missed"),
            (555, "Met SLA"),
        ],
        rows,
    )
    vendor_codes = {
        name: ordinal
        for ordinal, name in enumerate(
            sorted({r["supplier"] for r in data["patterns"]}), 1
        )
    }
    table(
        "Recurring vendor findings",
        [
            (40, "Masked vendor"),
            (220, "Form"),
            (346, "Finding"),
            (468, "Periods"),
            (555, "Rows"),
        ],
        [
            [
                f"V{vendor_codes[r['supplier']]}  /  ****{r['supplier'][-4:]}",
                r["form"],
                r["status"],
                r["months"],
                r["rows"],
            ]
            for r in data["patterns"]
        ],
    )
    pdf.save()
    return output.getvalue()
