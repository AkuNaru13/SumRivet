"""Read-only local calendar reporting from immutable saves and case events."""

from calendar import monthrange
from collections import Counter, defaultdict
from collections.abc import Callable, Iterator
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from itertools import groupby
from statistics import median

from fastapi import FastAPI, Response
from fastapi.responses import JSONResponse
from sqlalchemy import Connection, Engine

from .gst_history import STATUSES, Record, entries
from .gst_report import sheets
from .gst_workflow import Event, exists
from .main import API, failure


def hours(span: timedelta) -> Decimal:
    if span < timedelta():
        raise ValueError("Invalid event chronology")
    return Decimal(span // timedelta(microseconds=1)) / Decimal(3600000000)


def timing(values: list[Decimal]) -> Record:
    if not values:
        return {"closures": 0, "meanHours": None, "medianHours": None}

    def display(value: Decimal) -> str:
        return str(value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))

    return {
        "closures": len(values),
        "meanHours": display(sum(values, Decimal(0)) / len(values)),
        "medianHours": display(median(values)),
    }


CycleObserver = Callable[[str, str, datetime, datetime | None, int], None]


def case_histories(
    c: Connection, indexes: list[Record], cutoff: date
) -> Iterator[tuple[datetime, int, list[Event]]]:
    # One ordered cursor. Only one case history needs to be resident at a time.
    saved = {item["id"]: datetime.fromisoformat(item["created"]) for item in indexes}
    remaining = {
        item["id"]: sum(item["counts"].get(s, 0) for s in STATUSES)
        for item in indexes
        if saved[item["id"]].astimezone().date() <= cutoff
    }
    if remaining and exists(c):
        marks = ",".join("?" for _ in remaining)
        rows = c.exec_driver_sql(
            f"""
            SELECT snapshot,position,version,reveal(payload,'gst-event-1',snapshot,position,version)
            FROM gst_event WHERE snapshot IN ({marks}) ORDER BY snapshot,position,version""",
            tuple(remaining),
        )
        for (key, _), history in groupby(rows, key=lambda r: (r[0], r[1])):
            remaining[key] -= 1
            if remaining[key] < 0:
                raise ValueError("Invalid case count")
            last = saved[key]
            events = []
            for expected, (_, _, version, raw) in enumerate(history, 1):
                event = Event.model_validate_json(raw)
                at = datetime.fromisoformat(event.created)
                if expected != version or version != event.version or at < last:
                    raise ValueError("Invalid workflow sequence")
                last = at
                events.append(event)
            yield saved[key], 1, events
    for key, count in remaining.items():
        if count:
            yield saved[key], count, []


def management(
    c: Connection, start: date, today: date, observe: CycleObserver | None = None
) -> Record:
    add, finish = monthly_rollup(start, today, observe)
    for case in case_histories(
        c,
        entries(c),
        min(today, start.replace(day=monthrange(start.year, start.month)[1])),
    ):
        add(*case)
    return finish()


def monthly_rollup(
    start: date, today: date, observe: CycleObserver | None
) -> tuple[Callable[[datetime, int, list[Event]], None], Callable[[], Record]]:
    end = min(today, start.replace(day=monthrange(start.year, start.month)[1]))
    if start.day != 1 or start > end:
        raise ValueError("Choose a current or earlier month.")
    loads: dict[str, Counter[str]] = defaultdict(Counter)
    durations: dict[str, list[Decimal]] = defaultdict(list)
    totals: Counter[str] = Counter()
    priorities: Counter[str] = Counter()

    def active(reviewer: str, priority: str, status: str, due: str, n: int = 1) -> None:
        if not n:
            return
        for counts in (loads[reviewer], totals):
            counts["outstanding"] += n
            counts["overdue"] += n if due and due < end.isoformat() else 0
            counts["waiting"] += n if status == "Waiting for vendor" else 0
            counts["highUrgent"] += n if priority in ("High", "Urgent") else 0
        priorities[priority] += n

    def add(saved: datetime, count: int, events: list[Event]) -> None:
        day = saved.astimezone().date()
        if day > end:
            return
        totals["saved" if day >= start else "opening"] += count
        opened = saved
        current: Event | None = None
        for event in events:
            at = datetime.fromisoformat(event.created)
            local = at.astimezone().date()
            if local > end:
                break
            if current and current.status == "Resolved":
                opened = at
                totals["reopened" if local >= start else "opening"] += 1
            if event.status == "Resolved":
                if local >= start:
                    durations[event.reviewer].append(hours(at - opened))
                    if observe:
                        observe(event.reviewer, event.priority, opened, at, 1)
                else:
                    totals["opening"] -= 1
            current = event
        if current is None:
            if observe:
                observe("", "Normal", saved, None, count)
            active("", "Normal", "Open", "", count)
        elif current.status != "Resolved":
            if observe:
                observe(current.reviewer, current.priority, opened, None, 1)
            active(current.reviewer, current.priority, current.status, current.due)

    def workload(counts: Counter[str]) -> Record:
        return {
            k: counts[k] for k in ("outstanding", "overdue", "waiting", "highUrgent")
        }

    def finish() -> Record:
        reviewers = [
            {"reviewer": name, **workload(loads[name]), **timing(durations[name])}
            for name in sorted(
                loads.keys() | durations.keys(),
                key=lambda n: (-loads[n]["outstanding"], n),
            )
        ]
        return {
            "month": start.isoformat()[:7],
            "through": end.isoformat(),
            "opening": totals["opening"],
            "saved": totals["saved"],
            "reopened": totals["reopened"],
            **workload(totals),
            **timing([v for group in durations.values() for v in group]),
            "priorities": dict(priorities),
            "reviewers": reviewers,
        }

    return add, finish


def workbook(data: Record) -> bytes:
    summary = [
        ["SumRivet / Monthly management", data["month"]],
        ["Through local date", data["through"]],
        ["Opening backlog", str(data["opening"])],
        ["New discrepancies", str(data["saved"])],
        ["Reopened", str(data["reopened"])],
        ["Closures", str(data["closures"])],
        ["Closing backlog", str(data["outstanding"])],
        ["Overdue", str(data["overdue"])],
        ["Waiting for vendor", str(data["waiting"])],
        ["Mean hours", data["meanHours"]],
        ["Median hours", data["medianHours"]],
        [
            "Scope",
            "All saved comparisons in this workspace. Repeated saves count separately.",
        ],
        [
            "Workload",
            "Open cases by assigned label at cutoff. Overdue means due before cutoff.",
        ],
        [
            "Timing",
            "Hours from save or latest reopening to closure. Blank means no closures.",
        ],
        [
            "Attribution",
            "Each closure counts once for its assigned reviewer, even after reopening.",
        ],
        [
            "Privacy",
            "Unencrypted internal report. Labels are local and do not verify identity.",
        ],
    ]
    reviewers = [
        [
            "Reviewer",
            "Outstanding",
            "Overdue",
            "Waiting",
            "High or urgent",
            "Closures",
            "Mean hours",
            "Median hours",
        ]
    ]
    for r in data["reviewers"]:
        reviewers.append(
            [
                r["reviewer"] or "(Unassigned)",
                *[
                    str(r[k])
                    for k in (
                        "outstanding",
                        "overdue",
                        "waiting",
                        "highUrgent",
                        "closures",
                    )
                ],
                r["meanHours"],
                r["medianHours"],
            ]
        )
    priority = [
        ["Priority", "Outstanding"],
        *[
            [p, str(data["priorities"].get(p, 0))]
            for p in ("Urgent", "High", "Normal", "Low")
        ],
    ]
    return sheets(
        [
            ("Summary", [36, 105], summary),
            ("Reviewer workload", [38, 18, 15, 15, 20, 15, 18, 18], reviewers),
            ("Priority", [22, 18], priority),
        ]
    )


def attach(app: FastAPI, engine: Engine) -> None:
    @app.get(API + "/reconcile/management")
    def report(month: str, excel: bool = False) -> Response:
        today = date.today()
        try:
            start = date.fromisoformat(month + "-01")
            if start.isoformat()[:7] != month or start > today:
                raise ValueError
        except ValueError:
            return failure(
                422, "month", "Select a current or past month in YYYY-MM format."
            )
        with engine.begin() as c:
            data = management(c, start, today)
        if not excel:
            return JSONResponse(data)
        return Response(
            workbook(data),
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={
                "Content-Disposition": f'attachment; filename="SumRivet-management-{month}.xlsx"'
            },
        )
