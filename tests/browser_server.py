"""Ephemeral synthetic browser test server, started from the repository root."""

import os
import socket
import sys
import tempfile
from pathlib import Path
from secrets import token_urlsafe

import uvicorn

from backend.isolation import private, verify
from backend.main import create

with tempfile.TemporaryDirectory(dir=".tmp") as folder, socket.socket() as sock:
    root = Path(folder).resolve()
    private(root)
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    token = token_urlsafe(32)
    load_test = sys.argv[1:] == ["--retained", "--load"]
    retained = load_test or sys.argv[1:] == ["--retained"]
    app = create(
        root,
        port,
        token,
        retained,
        password="synthetic-browser-only" if retained else None,
    )
    app.state.verified = verify()
    assert app.state.verified
    server = uvicorn.Server(uvicorn.Config(app, access_log=False, log_level="error"))
    import threading

    def stop() -> None:
        input()
        server.should_exit = True

    threading.Thread(target=stop, daemon=True).start()
    sock.listen()
    if load_test:
        print(port, token, os.getpid(), flush=True)
    else:
        print(port, token, flush=True)
    server.run(sockets=[sock])
