import hashlib
import json
import time
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from backend.isolation import verify
from backend.main import API, create
from backend.validation import ENGINE_VERSION
from tests.test_arithmetic import RATED
from tests.test_base import URL
from tests.test_decode import fixture
from tests.test_layouts import proposed
from tests.test_page_coverage import render
from tests.test_validation import SAMPLE


def test_retained_version_and_full_editor(tmp_path: Path) -> None:
    fields = proposed(
        RATED.replace("IGST:", "IGST @ 0%:").splitlines()
        + ["Item: Ledger | 4820 | 1 | 500 | 0 | 500"] * 99
    )
    app = create(tmp_path, 8181, "secret")
    with TestClient(app, base_url=URL, headers={"origin": URL}) as client:
        client.headers["X-CSRF-Token"] = client.post(
            API + "/session", json={"token": "secret"}
        ).json()["csrf"]
        with app.state.engine.begin() as db:
            db.exec_driver_sql("""INSERT INTO document(id,created,kind,digest,mime,state,job,request_key,revision)
                VALUES('demo','2026-12-16','invoice','synthetic','application/pdf','review','job','test',1)""")
            db.exec_driver_sql(
                "INSERT INTO revision VALUES('demo',1,?)", (json.dumps(fields),)
            )
            old = {"runId": "old", "status": "Validated", "engineVersion": "INR-1.1"}
            db.exec_driver_sql(
                "INSERT INTO run VALUES('old','demo',1,?)", (json.dumps(old),)
            )
        doc = API + "/documents/demo"
        assert client.get(doc).json()["result"] is None
        assert (
            client.get(API + "/documents").json()["items"][0]["status"]
            == "Awaiting review"
        )
        export = {"revision": 1, "runId": "old", "format": "json"}
        assert client.post(doc + "/exports", json=export).status_code == 409
        run = client.post(
            doc + "/validate", json={"revision": 1, "profileVersion": "INR-1"}
        ).json()
        assert run["engineVersion"] == ENGINE_VERSION
        assert (
            client.post(
                doc + "/exports", json={**export, "runId": run["runId"]}
            ).status_code
            == 200
        )
        assert (
            client.get(API + "/documents").json()["items"][0]["status"] == run["status"]
        )
        assert (
            client.put(API + "/settings", json={"tolerance": "0.25"}).status_code == 200
        )
        assert (
            client.get(API + "/documents").json()["items"][0]["status"]
            == "Awaiting review"
        )
        assert client.get(doc).json()["result"] is None
        assert (
            client.post(
                doc + "/exports", json={**export, "runId": run["runId"]}
            ).status_code
            == 409
        )
        changes = {k: f["raw"] or "demo" for k, f in fields.items()}
        assert len(changes) == 621
        assert (
            client.patch(
                doc, json={"revision": 1, "changes": {**changes, "extra": "0"}}
            ).status_code
            == 422
        )
        response = client.patch(
            doc + "?includeDocument=true", json={"revision": 1, "changes": changes}
        )
        assert response.status_code == 200
        assert response.json() == client.get(doc).json()
        assert response.json()["revision"] == 2 and response.json()["result"] is None
        saved = response.json()["fields"]
        assert all(saved[k]["corrected"] == v for k, v in changes.items())


def wait(client: TestClient, job: str) -> str:
    for _ in range(200):
        state = client.get(API + "/jobs/" + job).json()["state"]
        if state != "processing":
            return str(state)
        time.sleep(0.1)
    raise TimeoutError


@pytest.mark.integration
def test_flow(tmp_path: Path) -> None:
    app = create(tmp_path, 8181, "secret")
    app.state.verified = verify()
    assert app.state.verified
    with TestClient(app, base_url=URL, headers={"origin": URL}) as client:
        client.headers["X-CSRF-Token"] = client.post(
            API + "/session", json={"token": "secret"}
        ).json()["csrf"]
        path = API + "/documents"

        def put(
            data: bytes,
            filename: str = "s.pdf",
            mime: str = "application/pdf",
            token: str = "",
        ) -> dict[str, str]:
            res = client.post(
                path,
                data={"kind": "invoice"},
                files={"file": (filename, data, mime)},
                headers={"Idempotency-Key": token or str(uuid4())},
            )
            return dict(res.json())

        assert put(b"invalid")["code"] == "format"
        assert put(b"%PDF-", "../s.pdf")["code"] == "filename"
        assert put(b"%PDF-", "NUL.pdf")["code"] == "filename"
        assert put(b"%PDF-", "s.pdf", "image/jpeg")["code"] == "format"
        assert put(b"x" * (11 * 1024**2))["code"] == "size"
        broken = b"%PDF-broken"
        failed = put(broken, token="synthetic-retry-key")
        assert wait(client, failed["jobId"]) == "failed"
        assert put(broken, token="synthetic-retry-key") == failed
        assert put(broken + b"x", token="synthetic-retry-key")["code"] == "conflict"
        with app.state.engine.begin() as db:
            digest, key = db.exec_driver_sql(
                "SELECT digest,request_key FROM document WHERE id=?", (failed["id"],)
            ).one()
            assert digest != hashlib.sha256(broken).hexdigest()
            assert "synthetic-retry-key" not in key
            assert db.exec_driver_sql("SELECT count(*) FROM asset").scalar_one() == 0
            assert db.exec_driver_sql("SELECT count(*) FROM revision").scalar_one() == 0
        pdf = fixture("PDF")
        first = put(pdf, token="once")
        assert first == put(pdf, token="once")
        assert put(pdf + b"x", token="once")["code"] == "conflict"
        assert wait(client, first["jobId"]) == "review"
        assert first == put(pdf, token="once")
        doc = path + "/" + first["id"]
        assert client.get(doc + "/pages/1").headers["content-type"] == "image/png"
        assert client.get(doc + "/original").content == pdf
        val = doc + "/validate"
        run = client.post(val, json={"revision": 1, "profileVersion": "INR-1"}).json()
        assert run["status"] == "Failed validation"
        export = {"revision": 1, "runId": run["runId"], "format": "json"}
        for fmt in ["pdf", "csv", "json"]:
            res = client.post(doc + "/exports", json={**export, "format": fmt})
            assert res.status_code == 200 and len(res.content) > 100
        assert (
            client.patch(
                doc, json={"revision": 1, "changes": {"total": "1121.00"}}
            ).status_code
            == 200
        )
        assert client.post(doc + "/exports", json=export).status_code == 409
        assert (
            client.post(val, json={"revision": 2, "profileVersion": "INR-1"}).json()[
                "status"
            ]
            == "Needs review"
        )
        copy = put(pdf, "renamed.pdf")
        assert wait(client, copy["jobId"]) == "review"
        assert (
            client.post(val, json={"revision": 2, "profileVersion": "INR-1"}).json()[
                "status"
            ]
            == "Needs review"
        )
        matches = client.get(doc + "/matches").json()["items"]
        assert matches[0]["candidate"] == copy["id"]
        decision = {
            "document": first["id"],
            "candidateRevision": 1,
            "decision": "duplicate",
            "reason": "Verified same bytes",
        }
        assert (
            client.patch(
                API + "/matches/" + copy["id"], json=decision, headers={"If-Match": "2"}
            ).status_code
            == 200
        )
        assert client.put(API + "/settings", json={"tolerance": "2"}).status_code == 422
        assert (
            client.put(API + "/settings", json={"tolerance": "0.01"}).status_code == 200
        )
        assert client.get(API + "/settings").json()["tolerance"] == "0.01"
        assert len(client.get(doc + "/exports").json()["items"]) == 3
        order = render(
            [SAMPLE.splitlines(), ["Supplement", "Handling surcharge INR 60"]]
        )
        po = client.post(
            path,
            data={"kind": "po"},
            files={"file": ("po.pdf", order, "application/pdf")},
            headers={"Idempotency-Key": str(uuid4())},
        ).json()
        assert wait(client, po["jobId"]) == "review"
        assert {
            row["id"]: row["status"] for row in client.get(path).json()["items"]
        } == {
            first["id"]: "Awaiting review",
            copy["id"]: "Awaiting review",
            po["id"]: "Saved",
        }
        comparison = client.post(
            doc + "/compare", json={"revision": 2, "poId": po["id"], "poRevision": 1}
        )
        assert comparison.status_code == 200
        rows = comparison.json()["differences"]
        assert rows[0]["status"] == "review" and "Page 2" in rows[0]["order"]
        assert any(row["delta"] == "-10.00" for row in rows)
        for fmt, name, mime in [
            ("PNG", "scan.png", "image/png"),
            ("JPEG", "s.jpg", "image/jpeg"),
        ]:
            uploaded = put(fixture(fmt), name, mime)
            assert wait(client, uploaded["jobId"]) == "review"
        job = put(pdf)["jobId"]
        assert client.post(API + "/jobs/" + job + "/cancel").status_code == 202
        assert wait(client, job) == "failed"
        assert client.delete(doc, headers={"If-Match": "2"}).status_code == 204
        assert client.get(doc + "/original").status_code == 404
        assert len(client.get(path).json()["items"]) == 4


@pytest.mark.integration
def test_retention_and_client_scope(tmp_path: Path) -> None:
    path = API + "/documents"
    root = tmp_path / "a"
    app = create(root, 8181, "seed", True, password="synthetic-test")
    app.state.verified = verify()
    assert app.state.verified
    with TestClient(app, base_url=URL, headers={"origin": URL}) as client:
        client.headers["X-CSRF-Token"] = client.post(
            API + "/session", json={"token": "seed"}
        ).json()["csrf"]
        demo = client.post(API + "/sample").json()
        assert wait(client, demo["jobId"]) == "review"
        key = path + "/" + demo["id"]
        assert (
            client.patch(
                key, json={"revision": 1, "changes": {"supplier": "=SUM(1,1)"}}
            ).status_code
            == 200
        )
        run = client.post(
            key + "/validate", json={"revision": 2, "profileVersion": "INR-1"}
        ).json()
        res = client.post(
            key + "/exports",
            json={"revision": 2, "runId": run["runId"], "format": "csv"},
        )
        assert "'=SUM(1,1)" in res.text
    stored = (root / "store.sqlite").read_bytes()
    for marker in (
        b"%PDF-",
        b"\x89PNG\r\n\x1a\n",
        b"=SUM(1,1)",
        b"Sample Books",
        b"Grand total",
    ):
        assert marker not in stored
    for folder, expected in [(root, 200), (tmp_path / "b", 404)]:
        with TestClient(
            create(folder, 8181, "resume", True, password="synthetic-test"),
            base_url=URL,
            headers={"origin": URL},
        ) as other:
            other.headers["X-CSRF-Token"] = other.post(
                API + "/session", json={"token": "resume"}
            ).json()["csrf"]
            assert other.get(key).status_code == expected
            assert other.get(key + "/original").status_code == expected
            assert other.get(key + "/pages/1").status_code == expected
            if expected == 200:
                saved = other.get(path).json()["items"][0]
                assert saved["supplier"] == "=SUM(1,1)"
                assert saved["status"] == run["status"]
                assert other.get(key).json()["result"] == run
                assert other.delete(key, headers={"If-Match": "1"}).status_code == 409
                assert other.delete(key, headers={"If-Match": "2"}).status_code == 204
    with TestClient(
        create(root, 8181, "check", True, password="synthetic-test"),
        base_url=URL,
        headers={"origin": URL},
    ) as reopened:
        reopened.post(API + "/session", json={"token": "check"})
        assert reopened.get(key).status_code == 404
        assert reopened.get(key + "/pages/1").status_code == 404
