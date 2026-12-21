"""Local review decisions are separate from immutable GST findings."""

from collections import Counter
from collections.abc import Iterator
from datetime import UTC, date, datetime
from itertools import groupby
from typing import Literal, Self

from fastapi import FastAPI, Response
from fastapi.responses import JSONResponse
from pydantic import Field, ValidationError, model_validator
from sqlalchemy import Connection, Engine

from .gst_history import BASE, STATUSES, Record, entries, snapshot, summary
from .main import API, Body, failure

MAX_EVENTS = 200
CASES = BASE + "/{key}/cases"


Priority = Literal["Low", "Normal", "High", "Urgent"]
Status = Literal["Open", "In review", "Waiting for vendor", "Resolved"]


class Update(Body):
    priority: Priority = "Normal"
    version: int = Field(ge=0, le=MAX_EVENTS)
    status: Status
    reviewer: str = Field(max_length=80)
    due: str = Field(max_length=10)
    note: str = Field(min_length=1, max_length=600)

    @model_validator(mode="after")
    def valid(self) -> Self:
        if (
            self.reviewer.strip() != self.reviewer
            or not self.reviewer.isprintable()
            or self.note.strip() != self.note
            or not self.note.replace("\n", "").isprintable()
        ):
            raise ValueError("Use printable text without outer spaces.")
        if self.due and date.fromisoformat(self.due).isoformat() != self.due:
            raise ValueError("Use YYYY-MM-DD.")
        if self.status != "Open" and not self.reviewer:
            raise ValueError("Assign a reviewer.")
        if self.status == "Waiting for vendor" and not self.due:
            raise ValueError("Choose a follow-up date.")
        if self.status == "Resolved" and self.due:
            raise ValueError("Clear the deadline on resolution.")
        return self


class Event(Update):
    created: str
    workflow: Literal["GST-review-1", "GST-review-2"] = "GST-review-1"
    batch: str | None = None


class Target(Body):
    position: int = Field(ge=0, lt=50000)
    version: int = Field(ge=0, le=MAX_EVENTS)


class Bulk(Body):
    targets: list[Target] = Field(min_length=1, max_length=500)
    note: str = Field(min_length=1, max_length=600)
    reviewer: str | None = Field(default=None, max_length=80)
    status: Status | None = None
    due: str | None = Field(default=None, max_length=10)
    priority: Priority | None = None

    @model_validator(mode="after")
    def validate_selection(self) -> Self:
        if len({t.position for t in self.targets}) != len(self.targets):
            raise ValueError("Duplicate case")
        if all(
            v is None for v in (self.status, self.reviewer, self.due, self.priority)
        ):
            raise ValueError("No changes")
        return self


def exists(c: Connection) -> bool:
    return bool(
        c.exec_driver_sql(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='gst_event'"
        ).scalar()
    )


def histories(
    c: Connection, key: str, positions: list[int]
) -> Iterator[tuple[int, list[Event]]]:
    if not exists(c):
        return
    marks = ",".join("?" for _ in positions)
    rows = c.exec_driver_sql(
        f"""
        SELECT position,version,reveal(payload,'gst-event-1',snapshot,position,version)
        FROM gst_event WHERE snapshot=? AND position IN ({marks}) ORDER BY position,version""",
        (key, *positions),
    )
    for position, history in groupby(rows, key=lambda r: r[0]):
        events: list[Event] = []
        for _, version, raw in history:
            event = Event.model_validate_json(raw)
            if version != len(events) + 1 or event.version != version:
                raise ValueError("Incomplete workflow history")
            events.append(event)
        yield position, events


def timeline(c: Connection, key: str, row: int) -> list[Event]:
    return dict(histories(c, key, [row])).get(row, [])


def latest_groups(
    c: Connection, key: str | None = None
) -> Iterator[tuple[str, dict[int, Event]]]:
    if not exists(c):
        return
    condition = "WHERE snapshot=?" if key is not None else ""
    rows = c.exec_driver_sql(
        f"""
      SELECT snapshot,position,version,reveal(payload,'gst-event-1',snapshot,position,version),n
      FROM gst_event JOIN (
        SELECT snapshot,position,max(version) AS version,count(*) AS n
        FROM gst_event {condition} GROUP BY snapshot,position
      ) USING(snapshot,position,version) ORDER BY snapshot,position""",
        (key,) if key is not None else (),
    )
    for snapshot_id, group in groupby(rows, key=lambda r: r[0]):
        states = {}
        for _, position, version, raw, count in group:
            event = Event.model_validate_json(raw)
            if version != count or event.version != version:
                raise ValueError("Incomplete workflow history")
            states[position] = event
        yield snapshot_id, states


def eligible(item: Record | None, row: int) -> bool:
    if not item:
        return False
    rows = item["result"]["rows"]
    return 0 <= row < len(rows) and rows[row]["status"] in STATUSES


def metrics(index: Record, states: dict[int, Event], today: date) -> Record:
    count = sum(index["counts"].get(s, 0) for s in STATUSES)
    active = [e for e in states.values() if e.status != "Resolved"]
    resolved = len(states) - len(active)
    if count < len(states):
        raise ValueError("Inconsistent finding count")
    age = max(
        0, (today - datetime.fromisoformat(index["created"]).astimezone().date()).days
    )
    return {
        **{k: index[k] for k in ("id", "period", "form", "recipient", "created")},
        "age": age,
        "bucket": "0–7"
        if age <= 7
        else "8–30"
        if age <= 30
        else "31–60"
        if age <= 60
        else "61+",
        "outstanding": count - resolved,
        "resolved": resolved,
        "unassigned": count - len(states) + sum(not e.reviewer for e in active),
        "overdue": sum(bool(e.due) and e.due < today.isoformat() for e in active),
        "dueToday": sum(e.due == today.isoformat() for e in active),
    }


def prepare(
    events: list[Event], change: Update, created: str, batch: str | None = None
) -> Event | Response:
    if change.version != len(events):
        return failure(
            409, "stale", "This case changed. Reopen it to review the latest update."
        )
    if len(events) >= MAX_EVENTS:
        return failure(409, "capacity", "This case has reached its update limit.")
    if events and events[-1].status == "Resolved" and change.status != "Open":
        return failure(409, "closed", "Reopen this case before making changes.")
    priority = (
        events[-1].priority
        if events and "priority" not in change.model_fields_set
        else change.priority
    )
    return Event(
        **{**change.model_dump(), "version": change.version + 1, "priority": priority},
        workflow="GST-review-2",
        created=created,
        batch=batch,
    )


def insert(c: Connection, key: str, updates: list[tuple[int, Event]]) -> None:
    c.exec_driver_sql("""CREATE TABLE IF NOT EXISTS gst_event(
        snapshot TEXT NOT NULL REFERENCES gst_snapshot(id),position INTEGER NOT NULL,
        version INTEGER NOT NULL,payload BLOB NOT NULL, PRIMARY KEY(snapshot,position,version))""")
    c.exec_driver_sql(
        """INSERT INTO gst_event VALUES(?1,?2,?3,seal(?4,'gst-event-1',?1,?2,?3))""",
        [(key, row, event.version, event.model_dump_json()) for row, event in updates],
    )


def append(c: Connection, key: str, row: int, change: Update) -> Response:
    if not eligible(snapshot(c, key), row):
        return failure(404, "case", "Saved discrepancy not found.")
    event = prepare(timeline(c, key, row), change, datetime.now(UTC).isoformat())
    if isinstance(event, Response):
        return event
    insert(c, key, [(row, event)])
    return JSONResponse(event.model_dump(), status_code=201)


def bulk(c: Connection, key: str, body: Bulk) -> Response:
    from uuid import uuid4

    item = snapshot(c, key)
    batch = uuid4().hex
    created = datetime.now(UTC).isoformat()
    patch = body.model_dump(exclude={"targets"}, exclude_none=True)
    pending = []
    targets = sorted(body.targets, key=lambda t: t.position)
    groups = histories(c, key, [t.position for t in targets])
    current = next(groups, None)
    for target in targets:
        row = target.position
        if not eligible(item, row):
            return failure(
                404, "case", "Select only discrepancies from this comparison."
            )
        events = []
        if current and current[0] == row:
            events = current[1]
            current = next(groups, None)
        prior = events[-1] if events else None
        if target.version != len(events):
            return failure(
                409, "stale", "Selection changed. Refresh and select cases again."
            )
        values = (
            prior.model_dump(include={"reviewer", "due", "status", "priority"})
            if prior
            else {"reviewer": "", "due": "", "status": "Open", "priority": "Normal"}
        )
        if patch.get("status") == "Resolved":
            values["due"] = ""
        try:
            change = Update.model_validate(
                {**values, **patch, "version": target.version}
            )
        except ValidationError:
            return failure(
                422,
                "change",
                f"Check case {row + 1}. Assign a reviewer outside Open, set a deadline for vendor follow-up and clear it for resolution.",
            )
        event = prepare(events, change, created, batch)
        if isinstance(event, Response):
            return event
        pending.append((row, event))
    insert(c, key, pending)
    return JSONResponse({"updated": len(pending), "batch": batch}, status_code=201)


def attach(app: FastAPI, engine: Engine) -> None:
    @app.get(API + "/reconcile/aging")
    def aging() -> Record:
        today = date.today()
        with engine.begin() as c:
            indexes = entries(c)
            by_id = {item["id"]: item for item in indexes}
            summaries = {
                k: metrics(by_id[k], states, today) for k, states in latest_groups(c)
            }
            items = [
                summaries.get(item["id"]) or metrics(item, {}, today)
                for item in indexes
            ]
        buckets: Counter[str] = Counter()
        for item in items:
            buckets[item["bucket"]] += item["outstanding"]
        return {"today": today.isoformat(), "items": items, "buckets": dict(buckets)}

    @app.get(CASES)
    def cases(key: str) -> Response:
        from .gst_executive import queue_sla

        with engine.begin() as c:
            item = snapshot(c, key)
            if not item:
                return failure(404, "case", "Saved comparison not found.")
            states = dict(latest_groups(c, key)).get(key, {})
            sla = queue_sla(c, key, item, states, datetime.now(UTC))
        today = date.today()
        rows = [
            {
                "position": i,
                "sla": sla.get(i, sla[-1]),
                "finding": r,
                "current": states[i].model_dump() if i in states else None,
            }
            for i, r in enumerate(item["result"]["rows"])
            if r["status"] in STATUSES
        ]
        return JSONResponse(
            {
                "today": today.isoformat(),
                "summary": metrics(summary(item), states, today),
                "rows": rows,
            }
        )

    @app.get(CASES + "/{row}")
    def events(key: str, row: int) -> Response:
        with engine.begin() as c:
            if not eligible(snapshot(c, key), row):
                return failure(404, "case", "Saved discrepancy not found.")
            return JSONResponse([e.model_dump() for e in timeline(c, key, row)])

    @app.post(CASES + "/bulk")
    def apply_bulk(key: str, body: Bulk) -> Response:
        with engine.begin() as c:
            return bulk(c, key, body)

    @app.post(CASES + "/{row}")
    def update(key: str, row: int, body: Update) -> Response:
        with engine.begin() as c:
            return append(c, key, row, body)
