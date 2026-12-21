"""Explicit, append-only GST comparison snapshots. Never store the input files."""

import json
from collections import Counter
from datetime import UTC, datetime
from decimal import Decimal
from typing import Annotated, Any
from uuid import uuid4

from fastapi import Body, FastAPI, Response
from fastapi.responses import JSONResponse
from sqlalchemy import Connection, Engine
from sqlalchemy.exc import OperationalError

from .gst_report import follow_up_supplier, report
from .main import API, failure

BASE = API + "/reconcile/history"
MAGIC = b"SRGST1\n"
LIMIT = 40 * 1024**2
STATUSES = ("Mismatch", "Review", "Register only", "Statement only")
Record = dict[str, Any]


def summary(item: Record) -> Record:
    return {
        "id": item["id"],
        "created": item["created"],
        **{k: v for k, v in item["result"].items() if k != "rows"},
    }


def entries(c: Connection) -> list[Record]:
    if not c.exec_driver_sql(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='gst_snapshot'"
    ).scalar():
        return []
    items = [
        json.loads(raw)
        for raw in c.exec_driver_sql(
            "SELECT reveal(summary,'gst-index-1',id) FROM gst_snapshot"
        ).scalars()
    ]
    return sorted(items, key=lambda x: (x["created"], x["id"]), reverse=True)


def _load_snapshot(
    c: Connection, key: str, archive: bool
) -> tuple[Record, bytes | None] | None:
    """Verify only the requested snapshot. Copy ciphertext only for archive downloads."""
    if not c.exec_driver_sql(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='gst_snapshot'"
    ).scalar():
        return None
    data = c.exec_driver_sql(
        """
        SELECT reveal(summary,'gst-index-1',id),reveal(payload,'gst-snapshot-1',id),
               CASE WHEN ? THEN payload END
        FROM gst_snapshot WHERE id=?""",
        (archive, key),
    ).first()
    if not data:
        return None
    item: Record = json.loads(data[1])
    if summary(item) != json.loads(data[0]) or item["id"] != key:
        raise ValueError("Comparison mismatch")
    return item, data[2]


def snapshot(c: Connection, key: str) -> Record | None:
    data = _load_snapshot(c, key, False)
    return data[0] if data else None


def scope(item: Record) -> tuple[Any, ...]:
    return (
        item["recipient"],
        item["form"],
        item["engine"],
        Decimal(item["valueTolerance"]),
        Decimal(item["taxTolerance"]),
    )


def changes(current: Record, history: list[Record]) -> Record | None:
    period = current["period"]
    month, year = int(period[:2]), int(period[2:])
    previous = f"{month - 1:02}{year}" if month > 1 else f"12{year - 1}"
    for candidate in history:
        if candidate["period"] == previous and scope(candidate) == scope(current):
            return {
                "id": candidate["id"],
                "created": candidate["created"],
                "period": previous,
                "counts": candidate["counts"],
                "delta": {
                    s: current["counts"].get(s, 0) - candidate["counts"].get(s, 0)
                    for s in STATUSES
                },
            }
    return None


def append(
    c: Connection, item: Record, persistent: bool, sealed: bytes | None = None
) -> Response:
    sql = c.exec_driver_sql
    key = item["id"]
    if sealed is None:
        raw = json.dumps(item, ensure_ascii=False, separators=(",", ":")).encode()
        if len(raw) + len(MAGIC) + 16 + 28 > LIMIT:
            return failure(413, "size", "Snapshot exceeds the archive limit of 40 MiB.")
        sealed = sql("SELECT seal(?,'gst-snapshot-1',?)", (raw, key)).scalar_one()
    sql("""CREATE TABLE IF NOT EXISTS gst_snapshot(
        id TEXT PRIMARY KEY, summary BLOB NOT NULL, payload BLOB NOT NULL)""")
    existing = sql("SELECT payload FROM gst_snapshot WHERE id=?", (key,)).scalar()
    if existing is not None:
        if existing != sealed:
            return failure(409, "conflict", "A different snapshot has that identifier.")
        return JSONResponse({"id": key, "added": False})
    count, used = sql(
        "SELECT count(*),coalesce(sum(length(payload)),0) FROM gst_snapshot"
    ).one()
    size = len(sealed)
    if count >= 500 or used + size > (512 if persistent else 48) * 1024**2:
        return failure(
            409, "capacity", "History is full. Existing comparisons are unchanged."
        )
    sql(
        "INSERT INTO gst_snapshot VALUES(?1,seal(?2,'gst-index-1',?1),?3)",
        (key, json.dumps(summary(item)), sealed),
    )
    return JSONResponse({"id": key, "added": True}, status_code=201)


def save(engine: Engine, result: Record, persistent: bool) -> Response:
    with engine.begin() as c:
        return append(
            c,
            {
                "id": uuid4().hex,
                "created": datetime.now(UTC).isoformat(),
                "result": result,
            },
            persistent,
        )


def attach(app: FastAPI, engine: Engine, persistent: bool) -> None:
    @app.get(BASE)
    def listing() -> Record:
        with engine.begin() as c:
            return {"persistent": persistent, "items": entries(c)}

    @app.post(BASE + "/import")
    def restore(
        data: Annotated[bytes, Body(media_type="application/octet-stream")],
    ) -> Response:
        if not persistent:
            return failure(
                409, "temporary", "Open the original retained workspace first."
            )
        offset = len(MAGIC) + 16
        invalid = failure(422, "archive", "Invalid archive or different workspace.")
        if not data.startswith(MAGIC) or len(data) <= offset + 28:
            return invalid
        key = data[len(MAGIC) : offset].hex()
        sealed = data[offset:]
        with engine.begin() as c:
            # Authenticate the version and identifier before parsing any financial fields.
            try:
                raw = c.exec_driver_sql(
                    "SELECT reveal(?,'gst-snapshot-1',?)", (sealed, key)
                ).scalar_one()
            except OperationalError:
                return invalid
            item = json.loads(raw)
            if item["id"] != key:
                return invalid
            return append(c, item, persistent, sealed)

    @app.get(BASE + "/{key}")
    def read(
        key: str,
        archive: bool = False,
        excel: bool = False,
        supplier: str | None = None,
    ) -> Response:
        if sum([archive, excel, supplier is not None]) > 1:
            return failure(422, "format", "Choose one download format.")
        if archive and not persistent:
            return failure(
                409, "temporary", "Encrypted archives require a retained workspace."
            )
        with engine.begin() as c:
            try:
                data = _load_snapshot(c, key, archive)
            except ValueError:
                return failure(409, "integrity", "Snapshot summary mismatch.")
            if data is None:
                return failure(404, "history", "Comparison not found.")
            item, sealed = data
            history = (
                entries(c) if not (archive or excel or supplier is not None) else []
            )
        if archive:
            assert sealed is not None
            return Response(
                MAGIC + bytes.fromhex(key) + sealed,
                media_type="application/octet-stream",
                headers={
                    "Content-Disposition": f'attachment; filename="SumRivet-{key}.srgst"'
                },
            )
        result = item["result"]
        if supplier is not None or excel:
            try:
                workbook = report(result, supplier)
            except LookupError:
                return failure(404, "supplier", "No follow-up rows for this supplier.")
            name = f"follow-up-{supplier}" if supplier else result["form"]
            return Response(
                workbook,
                media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                headers={
                    "Content-Disposition": f'attachment; filename="SumRivet-{name}-{result["period"]}.xlsx"'
                },
            )
        vendors = Counter(s for r in result["rows"] if (s := follow_up_supplier(r)))
        return JSONResponse(
            {
                **item,
                "previous": changes(summary(item), history),
                "vendors": dict(vendors.most_common()),
            }
        )
