"""Exercise the launcher without opening the user's browser."""

import sys
import tempfile
import threading
import webbrowser
from pathlib import Path
from urllib.parse import urlsplit

import httpx
import pytest
import uvicorn

from backend import main


@pytest.mark.integration
def test_actual_launcher(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    results = []
    monkeypatch.setattr(sys, "argv", ["invoiceguard"])
    monkeypatch.setattr(main, "BASE", tmp_path)
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))

    def browser(url: str) -> bool:
        parsed = urlsplit(url)
        origin = f"{parsed.scheme}://{parsed.netloc}"
        with httpx.Client(
            base_url=origin, headers={"Origin": origin}, trust_env=False
        ) as client:
            session = client.post("/api/v1/session", json={"token": parsed.fragment})
            results.append(session.status_code)
            results.append(
                client.delete(
                    "/api/v1/session", headers={"X-CSRF-Token": session.json()["csrf"]}
                ).status_code
            )
        return True

    monkeypatch.setattr(webbrowser, "open", browser)
    original = uvicorn.Server.run

    def guarded(server: uvicorn.Server, **kwargs: object) -> None:
        timer = threading.Timer(15, setattr, args=(server, "should_exit", True))
        timer.start()
        try:
            original(server, **kwargs)  # type: ignore[arg-type]
        finally:
            timer.cancel()

    monkeypatch.setattr(uvicorn.Server, "run", guarded)
    main.main()
    assert results == [201, 204]
    assert not (tmp_path / ".local").exists()
