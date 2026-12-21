import argparse
import math
import re
import secrets
import shutil
import socket
import time
import webbrowser
from collections import deque
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import ExitStack, asynccontextmanager
from pathlib import Path
from time import perf_counter
from time import time as timestamp
from typing import Any

import uvicorn
from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict
from sqlalchemy.exc import OperationalError
from starlette.concurrency import run_in_threadpool

from .db import client_lock, database

BASE = Path(__file__).resolve().parents[1]
API = "/api/v1"
DOWNLOAD = API + "/private-download"
DOWNLOAD_TYPES = {"pdf", "csv", "json", "xlsx", "zip", "jpg", "jpeg", "png"}
DOWNLOAD_LIMIT = 64 * 1024 * 1024
DOWNLOAD_MAGIC = b"SREX1"


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Launch(Body):
    token: str


def failure(status: int, code: str, message: str) -> JSONResponse:
    identifier = secrets.token_hex(8)
    return JSONResponse(
        {"code": code, "message": message, "requestId": identifier},
        headers={"X-Request-ID": identifier},
        status_code=status,
    )


# One process serves one workspace. Only fixed bucket names enter memory.
BUDGETS = {
    "launch": 10,
    "public": 120,
    "denied": 60,
    "read": 1200,
    "write": 240,
    "reports": 90,
}


class Operations:
    """Access only from the launcher event loop. No file or network sink."""

    def __init__(self) -> None:
        self.windows: dict[str, deque[float]] = {key: deque() for key in BUDGETS}
        self.events: deque[dict[str, Any]] = deque(maxlen=200)
        self.total = self.errors = self.limited = 0

    def admit(self, bucket: str, now: float) -> Response | None:
        stamps = self.windows[bucket]
        while stamps and now - stamps[0] >= 60:
            stamps.popleft()
        if len(stamps) >= BUDGETS[bucket]:
            wait = max(1, math.ceil(60 - (now - stamps[0])))
            response = failure(
                429, "rate", f"Request limit reached. Retry in {wait} seconds."
            )
            response.headers["Retry-After"] = str(wait)
            return response
        stamps.append(now)
        return None

    def record(self, req: Request, res: Response, elapsed: float) -> None:
        # Route templates are registered constants. Never record a raw URL or headers.
        template = getattr(req.scope.get("route"), "path", None)
        route = template if template and template.startswith(API + "/") else "boundary"
        self.total += 1
        self.errors += int(res.status_code >= 500)
        self.limited += int(res.status_code == 429)
        self.events.append(
            {
                "id": res.headers["X-Request-ID"],
                "at": int(timestamp()),
                "route": route,
                "method": req.method
                if req.method in ("GET", "POST", "PUT", "PATCH", "DELETE", "HEAD")
                else "OTHER",
                "status": res.status_code,
                "ms": round(elapsed * 1000),
            }
        )

    def report(self) -> dict[str, Any]:
        latencies = sorted(e["ms"] for e in self.events)
        return {
            "requests": self.total,
            "errors": self.errors,
            "limited": self.limited,
            "p95Ms": latencies[math.ceil(len(latencies) * 0.95) - 1]
            if latencies
            else 0,
            "recent": list(reversed(self.events)),
        }


def create(
    root: Path,
    port: int,
    secret: str,
    persistent: bool = False,
    *,
    password: str | None = None,
) -> FastAPI:
    engine = database(root / "store.sqlite" if persistent else None, password)
    host = f"127.0.0.1:{port}"
    origin = f"http://{host}"
    session = secrets.token_urlsafe(32)
    csrf = secrets.token_urlsafe(32)
    cookie = f"ig_{port}"
    last = 0.0
    started = time.monotonic()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        try:
            yield
        finally:
            app.state.cancel_uploads()
            app.state.pool.shutdown(wait=True)
            engine.dispose()

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.engine = engine
    app.state.persistent = persistent
    app.state.closed = False
    app.state.expires = lambda: (
        (bool(last) and time.monotonic() - last >= 1800)
        or (bool(secret) and time.monotonic() - started > 120)
    )

    @app.exception_handler(RequestValidationError)
    async def invalid(_: Request, exc: RequestValidationError) -> Response:
        return failure(422, "invalid", "Check the submitted fields.")

    reconciling = False
    history = API + "/reconcile/history"

    operations = Operations()

    async def secure(
        req: Request, call: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        nonlocal last
        headers = req.headers
        path = req.url.path
        write = req.method not in ("GET", "HEAD")
        boot = path == API + "/session" and req.method == "POST"
        if (
            headers.get("host") != host
            or headers.get("origin", origin) != origin
            or (write and headers.get("origin") != origin)
            or headers.get("sec-fetch-site") in ("cross-site", "same-site")
        ):
            return failure(403, "origin", "Local requests only.")
        now = time.monotonic()
        if boot or path == API + "/health":
            if denied := operations.admit("launch" if boot else "public", now):
                return denied
        if path.startswith(API) and not boot and path != API + "/health":
            if (
                not last
                or now - last >= 1800
                or not secrets.compare_digest(
                    req.cookies.get(cookie, "").encode(), session.encode()
                )
            ):
                return operations.admit("denied", now) or failure(
                    401, "session", "Restart SumRivet to open a new session."
                )
            if write and not secrets.compare_digest(
                headers.get("x-csrf-token", "").encode(), csrf.encode()
            ):
                return operations.admit("denied", now) or failure(
                    403, "csrf", "Session check failed."
                )
            if not (path == API + "/session" and req.method == "DELETE"):
                bucket = (
                    "reports"
                    if path in (API + "/reconcile", DOWNLOAD)
                    or path
                    in (
                        API + "/reconcile/management",
                        API + "/reconcile/executive",
                        API + "/reconcile/aging",
                    )
                    or path.endswith("/exports")
                    else ("write" if write else "read")
                )
                if denied := operations.admit(bucket, now):
                    return denied
            last = now
        if write:
            length = headers.get(
                "content-length", "0" if req.method == "DELETE" else ""
            )
            cap = 10 * 1024 * 1024 + 16384 if path == API + "/documents" else 256 * 1024
            if path == DOWNLOAD:
                if not persistent:
                    return failure(409, "temporary", "Open a retained workspace first.")
                if headers.get("content-type") != "application/octet-stream":
                    return failure(415, "type", "Expected a binary download.")
                cap = DOWNLOAD_LIMIT + 64
            if (
                path == history + "/import"
                and headers.get("content-type") != "application/octet-stream"
            ):
                return failure(415, "type", "Select a binary reconciliation archive.")
            if path in (API + "/reconcile", history + "/import"):
                cap = 40 * 1024 * 1024
            if (
                not re.fullmatch("[0-9]{1,9}", length)
                or int(length) > cap
                or "transfer-encoding" in headers
            ):
                return failure(
                    413, "size", "Request exceeds the permitted size or has no length."
                )
        nonlocal reconciling
        large = (
            path
            in (
                API + "/reconcile/aging",
                API + "/reconcile/management",
                API + "/reconcile/executive",
            )
            or (write and path.rstrip("/") in (API + "/reconcile", DOWNLOAD))
            or path.startswith(history + "/")
        )
        if large and reconciling:
            return failure(429, "busy", "A reconciliation is already running.")
        if large:
            reconciling = True
        try:
            return await call(req)
        finally:
            if large:
                reconciling = False

    @app.middleware("http")
    async def observed(
        req: Request, call: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        started_at = perf_counter()
        try:
            response = await secure(req, call)
        except Exception:  # noqa: BLE001 - private failures stay inside the process
            response = failure(500, "internal", "Local operation failed.")
        response.headers.setdefault("X-Request-ID", secrets.token_hex(8))
        if response.status_code == 429:
            response.headers.setdefault("Retry-After", "1")
        if req.url.path.startswith(API) and not app.state.closed:
            operations.record(req, response, perf_counter() - started_at)
        response.headers.update(
            {
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
                "Referrer-Policy": "no-referrer",
                "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
            }
        )
        if (
            req.method == "GET"
            and response.status_code == 200
            and re.fullmatch(
                r"/assets/(?:index-[\w-]{8}\.(?:js|css)|sumrivet-[\w-]{8}\.svg)",
                req.url.path,
            )
        ):
            response.headers["Cache-Control"] = "private, max-age=31536000, immutable"
        return response

    def private_download(raw: bytes, extension: str) -> Response:
        invalid = failure(422, "download", "Invalid file or different workspace.")
        if not persistent or not raw:
            return invalid
        with engine.connect() as connection:
            if extension:
                if extension not in DOWNLOAD_TYPES or len(raw) > DOWNLOAD_LIMIT:
                    return invalid
                packed = extension.encode("ascii") + bytes(1) + raw
                sealed = connection.exec_driver_sql(
                    "SELECT seal(?, 'private-download-v1')", (packed,)
                ).scalar_one()
                data = DOWNLOAD_MAGIC + sealed
                extension = "srex"
            else:
                if not raw.startswith(DOWNLOAD_MAGIC):
                    return invalid
                try:
                    packed = connection.exec_driver_sql(
                        "SELECT reveal(?, 'private-download-v1')",
                        (raw[len(DOWNLOAD_MAGIC) :],),
                    ).scalar_one()
                except OperationalError:
                    return invalid
                kind, _, data = packed.partition(bytes(1))
                extension = kind.decode("ascii", errors="replace")
                if (
                    extension not in DOWNLOAD_TYPES
                    or not data
                    or len(data) > DOWNLOAD_LIMIT
                ):
                    return invalid
        return Response(
            data,
            media_type="application/octet-stream",
            headers={
                "Content-Disposition": f'attachment; filename="SumRivet-export.{extension}"',
            },
        )

    @app.post(DOWNLOAD)
    async def protect_file(req: Request, extension: str = "") -> Response:
        # The validated extension is sealed with the bytes. Never accept a file path.
        return await run_in_threadpool(private_download, await req.body(), extension)

    @app.get(API + "/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    def probe() -> dict[str, Any]:
        try:
            with engine.connect() as c:
                c.exec_driver_sql(
                    "SELECT singleton FROM settings WHERE singleton=1"
                ).scalar_one()
                sql = c.exec_driver_sql
                available = (
                    shutil.disk_usage(root).free
                    if persistent
                    else (
                        sql("PRAGMA max_page_count").scalar_one()
                        - sql("PRAGMA page_count").scalar_one()
                    )
                    * sql("PRAGMA page_size").scalar_one()
                )
            return {"database": True, "freeMiB": available // 1048576}
        except Exception:  # noqa: BLE001 - never report native errors or paths
            return {"database": False, "freeMiB": None}

    @app.get(API + "/operations")
    async def status() -> dict[str, Any]:
        checks = await run_in_threadpool(probe)
        ready = checks["database"] and app.state.verified and checks["freeMiB"] >= 32
        return {
            **operations.report(),
            **checks,
            "parserVerified": app.state.verified,
            "activeJobs": app.state.active_count(),
            "interrupted": app.state.interrupted,
            "status": "ready" if ready else "attention",
        }

    @app.post(API + "/session")
    async def login(body: Launch) -> Response:
        nonlocal secret, last
        if (
            not secret
            or time.monotonic() - started > 120
            or not secrets.compare_digest(secret.encode(), body.token.encode())
        ):
            return failure(401, "launch", "Launch link expired. Restart SumRivet.")
        secret = ""
        last = time.monotonic()
        res = JSONResponse(
            {
                "csrf": csrf,
                "persistent": persistent,
                "interrupted": app.state.interrupted,
            },
            status_code=201,
        )
        res.set_cookie(cookie, session, path=API, httponly=True, samesite="strict")
        return res

    @app.delete(API + "/session")
    async def logout() -> Response:
        nonlocal last
        last = 0
        app.state.closed = True
        operations.events.clear()
        app.state.cancel_uploads()
        res = Response(status_code=204)
        res.delete_cookie(cookie, path=API)
        return res

    from . import gst_executive, gst_management, gst_workflow, reconciliation
    from .ingest import install
    from .review import attach

    app.state.verified = False
    install(app, engine)
    attach(app, engine)
    reconciliation.attach(app, persistent)
    gst_workflow.attach(app, engine)
    gst_management.attach(app, engine)
    gst_executive.attach(app, engine)
    dist = BASE / "frontend/dist"
    if dist.is_dir():
        app.mount("/", StaticFiles(directory=dist, html=True))
    return app


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--client", help="Opt in to saved history for a client code.")
    args = parser.parse_args()
    if args.client is not None and not re.fullmatch("[a-z0-9_-]{1,40}", args.client):
        parser.error("Use a lowercase client code with letters, numbers, _ or -.")
    local = BASE / ".local"
    from .crypto import prompt
    from .isolation import private

    with ExitStack() as stack, socket.socket() as sock:
        root = local
        if args.client:
            private(local)
            root = local / ("client-" + args.client)
            private(root)
            stack.enter_context(client_lock(root))
            for suffix in ("", "-journal", "-wal", "-shm"):
                store = root / ("store.sqlite" + suffix)
                if store.exists() or store.is_symlink():
                    private(store, existing_file=True)
            if (root / "pending.sqlite").exists():
                parser.error(
                    "Incomplete migration. Preserve both folders and use a fresh destination."
                )
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        token = secrets.token_urlsafe(32)
        try:
            app = create(
                root,
                port,
                token,
                bool(args.client),
                password=prompt(not (root / "store.sqlite").exists())
                if args.client
                else None,
            )
        except ValueError as exc:
            parser.error(str(exc))
        from .isolation import verify

        app.state.verified = verify()
        if not app.state.verified:
            raise RuntimeError("Isolation checks failed")
        print("Keep this window open. Press Ctrl+C to stop SumRivet.", flush=True)
        config = uvicorn.Config(
            app, access_log=False, log_level="critical", proxy_headers=False
        )
        server = uvicorn.Server(config)
        import threading

        def launch() -> None:
            while not server.started and not server.should_exit:
                time.sleep(0.05)
            if server.started:
                webbrowser.open(f"http://127.0.0.1:{port}/#{token}")
                while not server.should_exit:
                    if app.state.closed or app.state.expires():
                        server.should_exit = True
                        return
                    time.sleep(1)

        threading.Thread(target=launch, daemon=True).start()
        server.run(sockets=[sock])


if __name__ == "__main__":
    main()
