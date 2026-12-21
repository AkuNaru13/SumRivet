import asyncio
import base64
import hashlib
import hmac
import json
import os
import secrets
import threading
import time
from collections import deque
from collections.abc import AsyncGenerator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import PureWindowsPath
from typing import Any
from uuid import uuid4

from fastapi import FastAPI, Header, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy.engine import Engine
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser

from .db import INSERT, RECEIPT_PREFIX, document_kind
from .extraction import extract
from .isolation import run
from .main import API, failure
from .sample import sample

FORMATS = {
    ".pdf": ("application/pdf", b"%PDF-"),
    ".jpg": ("image/jpeg", b"\xff\xd8\xff"),
    ".png": ("image/png", b"\x89PNG\r\n\x1a\n"),
}
FORMATS[".jpeg"] = FORMATS[".jpg"]
CAP = 10 * 1024**2
REQUEST_LIMIT = CAP + 16384
SESSION_ASSET_LIMIT = 192 * 1024**2


class MemoryForm(MultiPartParser):
    # Keep even a maximum-size file below the SpooledTemporaryFile rollover point.
    spool_max_size = REQUEST_LIMIT


async def bounded_stream(request: Request) -> AsyncGenerator[bytes]:
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > REQUEST_LIMIT:
            raise MultiPartException("Request too large")
        yield chunk


class SessionFull(Exception):
    """Reserve space in the temporary database for edits and checks."""


def unpack(
    payload: bytes, *, receipt: bool = False
) -> tuple[dict[str, Any], list[bytes]]:
    pages = json.loads(payload)
    if not isinstance(pages, list) or not 1 <= len(pages) <= 20:
        raise ValueError
    images = []
    mixed_pages = set()
    for number, p in enumerate(pages, 1):
        if (
            not isinstance(p, dict)
            or not isinstance(p.get("mixed"), bool)
            or not isinstance(p.get("lines"), list)
            or not isinstance(p.get("image"), str)
        ):
            raise ValueError("Invalid worker page")
        if p["mixed"]:
            mixed_pages.add(number)
        im = base64.b64decode(p["image"], validate=True)
        if not im.startswith(FORMATS[".png"][1]) or len(p["lines"]) > 500:
            raise ValueError
        images.append(im)
        for line in p["lines"]:
            if (
                not isinstance(line, dict)
                or not isinstance(line.get("text"), str)
                or len(line["text"]) > 500
                or any(
                    not isinstance(line.get(flag, False), bool)
                    for flag in ("clipped", "unreadable")
                )
                or line.get("source") not in ("native", "ocr")
                or not isinstance(line.get("box"), list)
                or len(line["box"]) != 4
                or not all(
                    not isinstance(n, bool)
                    and isinstance(n, (int, float))
                    and 0 <= n <= 1
                    for n in line["box"]
                )
                or line["box"][0] >= line["box"][2]
                or line["box"][1] >= line["box"][3]
            ):
                raise ValueError
    return extract(
        [p["lines"] for p in pages], mixed_pages=mixed_pages, receipt=receipt
    ), images


def install(app: FastAPI, engine: Engine) -> None:
    pool = ThreadPoolExecutor(max_workers=1)
    app.state.pool = pool
    active: dict[str, threading.Event] = {}
    app.state.active_count = lambda: len(active)
    waiting: dict[str, bytes] = {}
    recent: deque[float] = deque()
    reading = asyncio.Semaphore(2)
    session_key = secrets.token_bytes(32)
    path = API + "/documents"
    with engine.begin() as db:
        app.state.interrupted = db.exec_driver_sql(
            "UPDATE document SET state='failed',error='Interrupted. Re-upload the document.' WHERE state='processing'"
        ).rowcount

    def cancel_uploads() -> None:
        for event in active.copy().values():
            event.set()

    app.state.cancel_uploads = cancel_uploads

    def process(key: str, digest: str, cancel: threading.Event) -> None:
        # Only one of the worker and a queued cancellation can claim the bytes.
        data = waiting.pop(key, None)
        if data is None:
            return
        try:
            if cancel.is_set():
                raise InterruptedError
            receipt = key.startswith(RECEIPT_PREFIX)
            fields, images = unpack(run(data, cancel=cancel), receipt=receipt)
            with engine.begin() as db:
                if cancel.is_set():
                    raise InterruptedError
                if not app.state.persistent:
                    used = db.exec_driver_sql(
                        "SELECT COALESCE(SUM(length(data)),0) FROM asset"
                    ).scalar_one()
                    if used + len(data) + sum(map(len, images)) > SESSION_ASSET_LIMIT:
                        raise SessionFull
                db.exec_driver_sql(INSERT["revision"], (key, 1, json.dumps(fields)))
                db.exec_driver_sql(
                    INSERT["asset"],
                    [(key, i, b) for i, b in enumerate([data, *images])],
                )
                db.exec_driver_sql(
                    "UPDATE document SET state='review',revision=1,total_pages=?,digest=? WHERE id=?",
                    (len(images), digest, key),
                )
                if not receipt:
                    db.exec_driver_sql("DELETE FROM run")
        except Exception as exc:  # noqa: BLE001 - fail closed, no parser output in logs
            reason = (
                "Cancelled."
                if isinstance(exc, InterruptedError)
                else "Could not read document. Check format, page and text limits, or password protection."
            )
            if isinstance(exc, SessionFull):
                reason = "Temporary storage is full. Export your work and start a new session."
            with engine.begin() as db:
                db.exec_driver_sql(
                    "UPDATE document SET state='failed',error=? WHERE id=?",
                    (reason, key),
                )
        finally:
            active.pop(key, None)

    def enqueue(data: bytes, mime: str, kind: str, request_key: str) -> Response:
        if app.state.closed:
            return failure(401, "session", "Session closed.")
        if not app.state.verified:
            return failure(503, "sandbox", "Parser isolation unavailable.")
        digest = hashlib.sha256(data).hexdigest()
        # Only completed documents need a stable fingerprint for duplicate checks.
        pending = hmac.digest(session_key, b"file:" + digest.encode(), "sha256").hex()
        token = hmac.digest(session_key, b"key:" + request_key.encode(), "sha256").hex()
        key, job = str(uuid4()), str(uuid4())
        if kind == "grn":
            key = RECEIPT_PREFIX + key
        now = time.monotonic()
        while recent and now - recent[0] > 60:
            recent.popleft()
        with engine.begin() as db:
            row = db.exec_driver_sql(
                "SELECT id,job,digest,kind,state FROM document WHERE request_key=?",
                (token,),
            ).first()
            if row:
                if (row.digest, document_kind(row.id, row.kind)) != (
                    digest if row.state == "review" else pending,
                    kind,
                ):
                    return failure(409, "conflict", "Reused upload key.")
                return JSONResponse({"id": row[0], "jobId": row[1]}, 202)
            if len(active) >= 5 or len(recent) >= 10:
                return failure(429, "limit", "Please retry in a minute.")
            if (
                db.exec_driver_sql(
                    "SELECT count(*) FROM document WHERE state!='failed'"
                ).scalar_one()
                >= 50
            ):
                return failure(429, "full", "Workspace limited to 50 documents.")
            db.exec_driver_sql(
                """INSERT INTO document(id,created,kind,digest,mime,state,job,request_key)
            VALUES(?,?,?,?,?,'processing',?,?)""",
                (
                    key,
                    datetime.now(UTC).isoformat(),
                    "po" if kind == "grn" else kind,
                    pending,
                    mime,
                    job,
                    token,
                ),
            )
        recent.append(now)
        cancel = active[key] = threading.Event()
        waiting[key] = data
        pool.submit(process, key, digest, cancel)
        return JSONResponse({"id": key, "jobId": job}, 202)

    @app.post(API + "/sample")
    async def example() -> Response:
        return enqueue(sample(), "application/pdf", "invoice", str(uuid4()))

    @app.post(path)
    async def upload(
        request: Request, idempotency_key: str = Header(min_length=1, max_length=100)
    ) -> Response:
        if not request.headers.get("content-type", "").startswith(
            "multipart/form-data"
        ):
            return failure(415, "type", "Choose a PDF, PNG or JPEG.")
        if reading.locked():
            return failure(
                429, "busy", "Please retry when the current upload finishes."
            )
        async with reading:
            try:
                form = await MemoryForm(
                    request.headers,
                    bounded_stream(request),
                    max_files=1,
                    max_fields=1,
                    max_part_size=1024,
                ).parse()
            except MultiPartException:
                return failure(400, "multipart", "Choose a single document and type.")
        try:
            file = form.get("file")
            kind = form.get("kind")
            if (
                not isinstance(file, UploadFile)
                or not isinstance(kind, str)
                or kind not in ("po", "invoice", "grn")
            ):
                return failure(422, "file", "Select one file and its document type.")
            name = file.filename or ""
            suffix = PureWindowsPath(name).suffix.lower()
            if (
                len(name) > 200
                or os.path.isreserved(name)
                or any(x in name for x in ["/", "\\", ":", "\0", ".."])
                or suffix not in FORMATS
                or not name.isprintable()
            ):
                return failure(
                    415, "filename", "Choose a plain PDF, JPEG or PNG filename."
                )
            mime, magic = FORMATS[suffix]
            data = await file.read(CAP + 1)
            if len(data) > CAP:
                return failure(413, "size", "Choose a file under 10 MiB.")
            if file.content_type != mime or not data.startswith(magic):
                return failure(
                    415, "format", "File contents do not match its extension."
                )
            return enqueue(data, mime, kind, idempotency_key)
        finally:
            await form.close()

    @app.get(API + "/jobs/{job}")
    def status(job: str) -> Any:
        with engine.begin() as db:
            row = db.exec_driver_sql(
                "SELECT state,error FROM document WHERE job=?", (job,)
            ).first()
            if not row:
                return failure(404, "job", "Job unavailable.")
            return {"state": row[0], "error": row[1]}

    @app.post(API + "/jobs/{job}/cancel")
    async def stop(job: str) -> Response:
        with engine.begin() as db:
            key = db.exec_driver_sql(
                "SELECT id FROM document WHERE job=? AND state='processing'", (job,)
            ).scalar()
            if key is None or (event := active.get(key)) is None:
                return failure(409, "job", "Job already finished.")
            event.set()
            if waiting.pop(key, None) is not None:
                active.pop(key, None)
                db.exec_driver_sql(
                    "UPDATE document SET state='failed',error='Cancelled.' WHERE id=?",
                    (key,),
                )
        return Response(status_code=202)

    @app.get(path + "/{key}/pages/{page}")
    def preview(key: str, page: int) -> Response:
        with engine.begin() as db:
            image = db.exec_driver_sql(
                "SELECT reveal(data,'asset',document,page) FROM asset WHERE document=? AND page=? AND page>0",
                (key, page),
            ).scalar()
            if not image:
                return failure(404, "page", "Page unavailable.")
            return Response(image, media_type="image/png")

    @app.get(path + "/{key}/original")
    def original(key: str) -> Response:
        with engine.begin() as db:
            row = db.exec_driver_sql(
                "SELECT reveal(data,'asset',document,page),digest,mime FROM asset JOIN document ON id=document WHERE document=? AND page=0",
                (key,),
            ).first()
            if not row or hashlib.sha256(row[0]).hexdigest() != row[1]:
                return failure(404, "file", "File unavailable.")
            ext = row[2].split("/")[1]
            return Response(
                row[0],
                media_type=row[2],
                headers={
                    "Content-Disposition": f'attachment; filename="original.{ext}"'
                },
            )

    @app.delete(path + "/{key}")
    def purge(key: str, if_match: int = Header()) -> Response:
        with engine.begin() as db:
            if not db.exec_driver_sql(
                "DELETE FROM document WHERE id=? AND revision=? AND state='review'",
                (key, if_match),
            ).rowcount:
                return failure(409, "conflict", "Check current revision.")
            if not key.startswith(RECEIPT_PREFIX):
                db.exec_driver_sql("DELETE FROM run")
        return Response(status_code=204)
