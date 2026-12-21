"""Paced mixed workload against a disposable local retained client only."""

import argparse
import json
import math
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from time import monotonic, sleep
from typing import Any

import httpx
import win32api  # type: ignore[import-untyped]
import win32process  # type: ignore[import-untyped]

from scripts.gst_benchmark import payload


def verify_rows(rows: list[dict[str, Any]], count: int) -> None:
    expected = {f"N-{i:06}": "Mismatch" if i % 2 else "Exact" for i in range(count)}
    for row in rows:
        key = row["book"]["number"]
        if key != row["portal"]["number"] or expected.pop(key, None) != row["status"]:
            raise ValueError("Mismatched result")
    if expected:
        raise ValueError("Missing invoices")


def stats(times: list[float]) -> dict[str, int]:
    values = sorted(times)
    return {
        "requests": len(values),
        "p95Ms": round(values[math.ceil(0.95 * len(values)) - 1] * 1000),
        "maxMs": round(values[-1] * 1000),
    }


def exercise(client: httpx.Client, seconds: int, pid: int) -> dict[str, Any]:
    work = payload(1000)
    reads: list[float] = []
    writes: list[float] = []
    comparisons: list[float] = []
    memory: list[int] = []
    start = monotonic()

    def read() -> None:
        while monotonic() - start < seconds:
            tick = monotonic()
            result = client.get("/api/v1/documents").raise_for_status()
            if result.json()["items"] != []:
                raise ValueError("Unexpected documents")
            reads.append(monotonic() - tick)
            sleep(max(0, 0.25 - (monotonic() - tick)))

    with ThreadPoolExecutor(max_workers=1) as pool:
        reader = pool.submit(read)
        with closing(win32api.OpenProcess(0x0410, False, pid)) as handle:
            while monotonic() - start < seconds:
                tick = monotonic()
                value = "0.10" if len(writes) % 2 else "0.25"
                setting = client.put(
                    "/api/v1/settings", json={"tolerance": value}
                ).raise_for_status()
                if setting.json()["tolerance"] != value:
                    raise ValueError("Incorrect setting")
                writes.append(monotonic() - tick)
                then = monotonic()
                result = client.post("/api/v1/reconcile", json=work).raise_for_status()
                rows = result.json()["rows"]
                comparisons.append(monotonic() - then)
                verify_rows(rows, 1000)
                memory.append(
                    win32process.GetProcessMemoryInfo(handle)["WorkingSetSize"]
                    // 1048576
                )
                if len(memory) % 30 == 0:
                    print("Verified cycles", len(memory), flush=True)
                sleep(
                    max(
                        0,
                        min(2 - (monotonic() - tick), seconds - (monotonic() - start)),
                    )
                )
        reader.result()
    status = client.get("/api/v1/operations").raise_for_status().json()
    if (
        status["errors"]
        or status["limited"]
        or status["status"] != "ready"
        or len(status["recent"]) > 200
    ):
        raise ValueError("Unhealthy session")
    if len(comparisons) < seconds * 0.4 or len(reads) < seconds * 3:
        raise ValueError("Insufficient sustained throughput")
    return {
        "seconds": round(monotonic() - start, 2),
        "read": stats(reads),
        "write": stats(writes),
        "reconcile": stats(comparisons),
        "rows": len(comparisons) * 1000,
        "falsePasses": 0,
        "errors": status["errors"],
        "limited": status["limited"],
        "workingSetMiB": {"first": memory[0], "last": memory[-1], "peak": max(memory)},
    }


def run(seconds: int) -> dict[str, Any]:
    if not 10 <= seconds <= 3600:
        raise ValueError("Choose 10 to 3600 seconds")
    with subprocess.Popen(
        [sys.executable, "-m", "tests.browser_server", "--retained", "--load"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    ) as server:
        assert server.stdout and server.stdin
        try:
            port, token, pid = server.stdout.readline().split()
            url = f"http://127.0.0.1:{int(port)}"
            with httpx.Client(
                base_url=url, headers={"Origin": url}, trust_env=False, timeout=30
            ) as client:
                login = client.post(
                    "/api/v1/session", json={"token": token}
                ).raise_for_status()
                client.headers["X-CSRF-Token"] = login.json()["csrf"]
                report = exercise(client, seconds, int(pid))
                client.delete("/api/v1/session").raise_for_status()
        finally:
            if server.poll() is None:
                server.stdin.write("stop\n")
                server.stdin.flush()
                server.wait(timeout=30)
        if server.returncode:
            raise RuntimeError("Local test server failed")
        return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seconds", type=int, default=300)
    print(json.dumps(run(parser.parse_args().seconds)))
