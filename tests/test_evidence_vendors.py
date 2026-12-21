import hashlib
import io
import json
from pathlib import Path
from typing import Any
from zipfile import ZipFile

import pdfplumber
import pytest
from fastapi.testclient import TestClient

from backend.db import INSERT
from backend.main import API, create
from backend.sample import SAMPLE, sample
from backend.vendor_score import scorecards
from tests.test_base import URL
from tests.test_layouts import proposed


@pytest.mark.parametrize("saved", [False, True])
def test_evidence_and_current_scores(tmp_path: Path, saved: bool) -> None:
    app = create(
        tmp_path, 8181, "once", saved, password="synthetic-test-only" if saved else None
    )
    original = sample()
    digest = hashlib.sha256(original).hexdigest()
    fields = proposed(SAMPLE.splitlines())
    path = API + "/documents/demo"
    with TestClient(app, base_url=URL, headers={"origin": URL}) as client:
        assert client.get(API + "/vendors").status_code == 401
        client.headers["X-CSRF-Token"] = client.post(
            API + "/session", json={"token": "once"}
        ).json()["csrf"]
        with app.state.engine.begin() as c:
            c.exec_driver_sql(
                """INSERT INTO document VALUES('demo','2026-12-12','invoice',?,'application/pdf','review',1,NULL,'job',1,'key')""",
                (digest,),
            )
            c.exec_driver_sql(INSERT["asset"], ("demo", 0, original))
            c.exec_driver_sql(INSERT["revision"], ("demo", 1, json.dumps(fields)))

        def card() -> dict[str, Any]:
            return dict(client.get(API + "/vendors").json()["items"][0])

        assert card()["score"] is None
        validate = {"revision": 1, "profileVersion": "INR-1"}
        first = client.post(path + "/validate", json=validate).json()
        payload = {"runId": first["runId"], "format": "zip", "revision": 1}
        assert card()["failureRate"] == "100.0"
        assert card()["issues"] == {"Grand total": 1}
        res = client.post(path + "/exports", json=payload)
        assert res.headers["content-type"] == "application/zip"
        assert "SumRivet_AuditPack_" in res.headers["content-disposition"]
        with ZipFile(io.BytesIO(res.content)) as z:
            assert set(z.namelist()) == {
                "invoice.pdf",
                "validation_report.pdf",
                "auditor_letter.pdf",
                "source_data.json",
                "evidence_highlights.pdf",
                "checksums.sha256",
            }
            assert z.read("invoice.pdf") == original
            manifest = z.read("checksums.sha256").decode().splitlines()
            assert len(manifest) == 5
            for entry in manifest:
                sha, name = entry.split("  ")
                assert hashlib.sha256(z.read(name)).hexdigest() == sha
            source = json.loads(z.read("source_data.json"))
            assert source["sourceSha256"] == digest
            assert source["fields"] == first["fields"]
            assert source["checks"] == first["checks"]
            for pdf in (
                "auditor_letter.pdf",
                "evidence_highlights.pdf",
                "validation_report.pdf",
            ):
                with pdfplumber.open(io.BytesIO(z.read(pdf))) as reader:
                    text = reader.pages[0].extract_text()
                    assert first["runId"] in text
                    if pdf == "evidence_highlights.pdf":
                        assert "Source page 1" in text and "Grand total" in text
                        assert "Box (left" in text
                    else:
                        assert "Failed validation" in text
        assert client.patch(
            path, json={"revision": 1, "changes": {"total": "1121.00"}}
        ).is_success
        assert client.post(path + "/exports", json=payload).status_code == 409
        assert card()["checked"] == 0
        second = client.post(
            path + "/validate", json={**validate, "revision": 2}
        ).json()
        payload.update(runId=second["runId"], revision=2)
        assert card()["score"] == "0.0" and card()["failed"] == 0
        with ZipFile(
            io.BytesIO(client.post(path + "/exports", json=payload).content)
        ) as z:
            total = json.loads(z.read("source_data.json"))["fields"]["total"]
            assert total["raw"] == "1131.00" and total["corrected"] == "1121.00"
            with pdfplumber.open(
                io.BytesIO(z.read("evidence_highlights.pdf"))
            ) as reader:
                assert "No field box" in reader.pages[0].extract_text()
        with app.state.engine.begin() as c:
            c.exec_driver_sql("UPDATE document SET digest='changed'")
        assert client.post(path + "/exports", json=payload).status_code == 409
        assert len(client.get(path + "/exports").json()["items"]) == 2


def test_grouping_trend_issues_and_po() -> None:
    def doc(
        key: str,
        status: str = "",
        gstin: str = "27ABCDE1234F1Z5",
        kind: str = "invoice",
    ) -> dict[str, Any]:
        fields = proposed([*SAMPLE.splitlines(), "PO No: P-1"])
        fields["supplierGSTIN"]["corrected"] = gstin
        checks = (
            []
            if status == "Validated"
            else [{"status": "review", "label": f"Item {i} HSN"} for i in (1, 2)]
        )
        return {
            "id": key,
            "kind": kind,
            "fields": fields,
            "result": {"status": status, "checks": checks} if status else None,
        }

    docs = [
        doc("a", "Validated"),
        doc("b", "Validated"),
        doc("c", "Failed validation"),
        doc("d", "Needs review"),
        doc("e"),
        doc("missing", gstin=""),
        doc("other", gstin="29ABCDE1234F1Z5"),
        doc("p", kind="po"),
    ]
    data = scorecards(docs)
    assert len(data["items"]) == 2
    assert data["ungrouped"][0]["id"] == "missing"
    card, other = data["items"]
    assert card["checked"] == 4 and card["score"] == "50.0"
    assert card["failureRate"] == "25.0"
    assert card["issues"] == {"Item HSN": 2}
    assert card["trend"] == {"recent": "100.0", "earlier": "0.0", "size": 2}
    assert card["matched"] == 5 and card["poRate"] == "100.0"
    assert other["compared"] == 0 and other["score"] is None
    docs[0]["fields"]["total"]["corrected"] = "10"
    assert scorecards(docs)["items"][0]["poRate"] == "80.0"
    assert scorecards([*docs, doc("p2", kind="po")])["items"][0]["poRate"] is None

    alias = doc("alias", "Failed validation")
    alias["fields"]["supplier"]["corrected"] = "Another supplier"
    split = scorecards([docs[0], alias])["items"]
    assert len(split) == 2 and all(v["identityConflict"] for v in split)
    assert [v["score"] for v in split] == ["100.0", "0.0"]
