"""Synthetic volume check for native XLSX and formula-free output."""

import base64
import io
import zipfile
from time import perf_counter
from xml.etree import ElementTree as ET

from backend.gst_report import report, sheets
from backend.isolation import verify
from backend.reconciliation import Reconcile, reconcile
from backend.xlsx_reader import M
from scripts.gst_benchmark import payload
from scripts.gst_portal_examples import HEAD, RECIPIENT, ROW


def measure(n: int) -> None:
    assert verify()
    body = payload(n)
    data = sheets(
        [
            (
                "B2B",
                [22] * len(HEAD),
                [
                    HEAD,
                    *[
                        [
                            *ROW[:2],
                            f"N-{i:06}",
                            *ROW[3:5],
                            "1179" if i % 2 else "1180",
                            *ROW[6:],
                        ]
                        for i in range(n)
                    ],
                ],
            )
        ]
    )
    body.update(
        statement=base64.b64encode(data).decode(),
        portalRecipient=RECIPIENT,
        portalPeriod="112026",
        statementFormat="portal",
    )
    request = Reconcile.model_validate(body)
    start = perf_counter()
    result = reconcile(request)
    matched = perf_counter()
    assert result["counts"] == {"Exact": n // 2, "Mismatch": n // 2}
    expected = {f"N-{i:06}" for i in range(n)}
    for row in result["rows"]:
        k = row["book"]["number"]
        expected.remove(k)
        assert k == row["portal"]["number"]
        assert row["status"] == ("Mismatch" if int(k[2:]) % 2 else "Exact")
    assert not expected
    exporting = perf_counter()
    raw = report(result)
    stop = perf_counter()
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        assert z.testzip() is None
        for sheet, count in [(2, n // 2), (3, n)]:
            rows = 0
            with z.open(f"xl/worksheets/sheet{sheet}.xml") as f:
                for _, node in ET.iterparse(f):
                    assert node.tag != M + "f"
                    if node.tag == M + "row":
                        rows += 1
                        node.clear()
            assert rows == count + 1
    print(
        result["counts"],
        "input bytes",
        len(data),
        "output bytes",
        len(raw),
        "comparison seconds",
        round(matched - start, 3),
        "export seconds",
        round(stop - exporting, 3),
    )


if __name__ == "__main__":
    measure(25000)
