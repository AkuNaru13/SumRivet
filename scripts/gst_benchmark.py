"""End-to-end local API timings. Synthetic source order is intentionally reversed."""

import argparse
import base64
import csv
import json
import tempfile
from pathlib import Path
from statistics import median
from time import perf_counter

from fastapi.testclient import TestClient

from backend.isolation import verify
from backend.main import API, create
from backend.reconciliation import COLUMNS, STATEMENT
from backend.xlsx_reader import workbook


def payload(count: int) -> dict[str, str]:
    recipient = "27ABCDE1234F1Z0"
    supplier = "29ABCDE1234F1ZW"
    period = "112026"
    rows = [
        f"{recipient},{period},{supplier},N-{i:06},18-11-2026,1180,1000,180,0,0,0"
        for i in reversed(range(count))
    ]
    records = [
        {
            "inum": f"N-{i:06}",
            "dt": "18-11-2026",
            "val": 1180 if i % 2 == 0 else 1179,
            "txval": 1000,
            "igst": 180,
            "cgst": 0,
            "sgst": 0,
            "cess": 0,
        }
        for i in range(count)
    ]
    statement = {
        "gstin": recipient,
        "rtnprd": period,
        "docdata": {"b2b": [{"ctin": supplier, "inv": records}]},
    }
    return {
        "form": "GSTR-2B",
        "statement": json.dumps(statement),
        "register": "\n".join([",".join(COLUMNS), *rows]),
    }


def excel_payload(body: dict[str, str]) -> dict[str, str]:
    rows = list(csv.reader(body["register"].splitlines()))
    data = []
    for i, row in enumerate(reversed(rows[1:])):
        copy = row.copy()
        if i % 2:
            copy[5] = "1179"
        data.append([*copy, "GSTR-2B", "B2B", "", "N"])
    return {
        "form": "GSTR-2B",
        "statementFormat": "xlsx",
        "registerFormat": "xlsx",
        "register": base64.b64encode(workbook(rows)).decode(),
        "statement": base64.b64encode(workbook([STATEMENT, *data])).decode(),
    }


def measure(count: int, repeat: int, excel: bool = False) -> None:
    body = payload(count)
    if excel:
        body = excel_payload(body)
    url = "http://127.0.0.1:8181"
    with (
        tempfile.TemporaryDirectory(dir=".tmp") as folder,
        TestClient(
            (app := create(Path(folder), 8181, "once")),
            base_url=url,
            headers={"origin": url},
        ) as client,
    ):
        if excel:
            app.state.verified = verify()
        client.headers["X-CSRF-Token"] = client.post(
            API + "/session", json={"token": "once"}
        ).json()["csrf"]
        timings = []
        for _ in range(repeat):
            start = perf_counter()
            response = client.post(API + "/reconcile", json=body)
            response.raise_for_status()
            result = response.json()
            timings.append(round(perf_counter() - start, 3))
            assert result["counts"] == {
                "Exact": (count + 1) // 2,
                "Mismatch": count // 2,
            }
            assert len(result["rows"]) == count
            for row in result["rows"]:
                key = row["book"]["number"]
                assert row["portal"]["number"] == key
                assert row["status"] == ("Mismatch" if int(key[2:]) % 2 else "Exact")
            del result
        print(
            json.dumps(
                {
                    "rows": count,
                    "excel": excel,
                    "seconds": timings,
                    "median": median(timings),
                    "response_bytes": len(response.content),
                }
            )
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--rows", type=int, nargs="+", default=[5000, 25000])
    parser.add_argument("--repeat", type=int, default=3)
    parser.add_argument("--excel", action="store_true")
    args = parser.parse_args()
    for n in args.rows:
        measure(n, args.repeat, args.excel)
