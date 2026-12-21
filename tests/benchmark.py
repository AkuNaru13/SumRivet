"""Windows benchmark. Separate in-memory workspaces, one active parser at a time."""

import ctypes
import hashlib
import json
import statistics
import time
from contextlib import ExitStack
from pathlib import Path
from typing import Any
from unittest.mock import patch

import win32api  # type: ignore[import-untyped]
import win32job as jobs  # type: ignore[import-untyped]
import win32process  # type: ignore[import-untyped]
from fastapi.testclient import TestClient

from backend.isolation import verify
from backend.main import API, create
from tests.test_base import URL
from tests.test_decode import fixture
from tests.test_page_coverage import render
from tests.test_validation import SAMPLE

MIB = 1024**2
FORMATS = {"PDF": "application/pdf", "PNG": "image/png"}


def on_ac() -> bool:
    status = ctypes.create_string_buffer(12)
    return bool(
        ctypes.windll.kernel32.GetSystemPowerStatus(status) and status.raw[0] == 1
    )


def stress_pdf() -> bytes:
    lines = SAMPLE.splitlines()
    totals = [
        "Taxable amount: 95000",
        "CGST: 8550",
        "SGST: 8550",
        "IGST: 0",
        "Total tax: 17100",
        "Grand total: 112110.00",
    ]
    pages = [[lines[6]] * 5 for _ in range(20)]
    pages[0] = lines[:6] + pages[0]
    pages[-1].extend(totals)
    return render(pages)


def upload(client: TestClient, fmt: str, data: bytes, index: int) -> dict[str, Any]:
    wall = time.monotonic()
    while True:
        start = time.monotonic()
        response = client.post(
            API + "/documents",
            files={"file": ("test." + fmt, data, FORMATS[fmt])},
            data={"kind": "invoice"},
            headers={"Idempotency-Key": str(index)},
        )
        if response.status_code != 429 or response.json()["code"] != "limit":
            break
        if time.monotonic() - wall > 70:
            raise TimeoutError("Rate limit did not clear")
        time.sleep(1)
    if index == 51:
        assert response.status_code == 429 and response.json()["code"] == "full"
        return {"full": True}
    assert response.status_code == 202, response.status_code
    job = response.json()
    path = API + "/documents/" + job["id"]
    while True:
        state = client.get(API + "/jobs/" + job["jobId"]).json()["state"]
        if state != "processing":
            break
        if time.monotonic() - start > 75:
            raise TimeoutError("Document not ready")
        time.sleep(0.05)
    assert state == "review", state
    doc = client.get(path).json()
    ready = time.monotonic()
    stress = index == -1
    assert doc["pages"] == (20 if stress else 1)
    assert doc["fields"]["total"]["raw"] == ("112110.00" if stress else "1131.00")
    assert doc["fields"]["total"]["box"]
    if stress:
        assert doc["fields"]["line.99.description"]["page"] == 20
    result = client.post(
        path + "/validate", json={"revision": 1, "profileVersion": "INR-1"}
    ).json()
    validated = time.monotonic()
    assert result["status"] == "Failed validation"
    assert any(
        c["key"] == "total" and c["status"] == "failed" and "+10.00" in c["detail"]
        for c in result["checks"]
    )
    assert sum(c["label"] == "Exact file match" for c in result["checks"]) == max(
        0, index - 1
    )
    if index == 0:
        assert client.delete(path, headers={"If-Match": "1"}).status_code == 204
    return {
        "ready_s": round(ready - start, 4),
        "validate_ms": round((validated - ready) * 1000, 2),
        "wait_s": round(start - wall, 3),
    }


def main() -> None:
    if not __debug__:
        raise RuntimeError("Benchmark checks require Python assertions")
    assert on_ac(), "Connect AC power for the performance run"
    verified = verify()
    assert verified, "Isolation checks failed"
    fixtures = {fmt: fixture(fmt) for fmt in FORMATS}
    fixtures["stress"] = stress_pdf()
    print(
        json.dumps(
            {"sha256": {k: hashlib.sha256(v).hexdigest() for k, v in fixtures.items()}}
        ),
        flush=True,
    )
    peaks: list[int] = []
    terminate = jobs.TerminateJobObject

    def measure(job: Any, code: int) -> None:
        try:
            peaks.append(
                jobs.QueryInformationJobObject(job, 9)["PeakProcessMemoryUsed"]
            )
        finally:
            terminate(job, code)

    times: dict[str, list[float]] = {fmt: [] for fmt in FORMATS}
    with ExitStack() as stack, patch.object(jobs, "TerminateJobObject", measure):
        clients = {}
        for name in fixtures:
            app = create(Path(".tmp"), 8181, "bench")
            app.state.verified = verified
            client = stack.enter_context(
                TestClient(app, base_url=URL, headers={"origin": URL})
            )
            client.headers["X-CSRF-Token"] = client.post(
                API + "/session", json={"token": "bench"}
            ).json()["csrf"]
            clients[name] = client
        for i in [*range(52), -1]:
            for name in ["stress"] if i == -1 else list(FORMATS):
                assert on_ac(), "Power changed"
                peaks.clear()
                row = upload(
                    clients[name], "PDF" if i == -1 else name, fixtures[name], i
                )
                if i != 51:
                    assert len(peaks) == 1 and 0 < peaks[0] <= 512 * MIB
                    row["worker_mib"] = round(peaks[0] / MIB, 2)
                    if i > 0:
                        times[name].append(row["ready_s"])
                memory = win32process.GetProcessMemoryInfo(win32api.GetCurrentProcess())
                print(
                    json.dumps(
                        {
                            "format": name,
                            "index": i,
                            **row,
                            "host_mib": round(memory["WorkingSetSize"] / MIB, 2),
                            "host_peak_mib": round(
                                memory["PeakWorkingSetSize"] / MIB, 2
                            ),
                        }
                    ),
                    flush=True,
                )
        for fmt, samples in times.items():
            assert len(samples) == 50
            print(
                json.dumps(
                    {
                        "format": fmt,
                        "median_s": statistics.median(samples),
                        "p95_s": statistics.quantiles(
                            samples, n=100, method="inclusive"
                        )[94],
                    }
                ),
                flush=True,
            )


if __name__ == "__main__":
    main()
