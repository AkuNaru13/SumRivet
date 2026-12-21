import hashlib
import io
import json
from pathlib import Path
from typing import Any
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy.exc import DBAPIError

from backend import policy
from backend.db import INSERT, database
from backend.main import API, create
from backend.sample import SAMPLE
from tests.test_base import URL
from tests.test_layouts import proposed

RULE: dict[str, Any] = {
    "id": "large",
    "condition": "total",
    "operator": "gt",
    "threshold": "1120.99",
    "message": "Check delegation limit",
}
PATH = API + "/policies"


@pytest.mark.parametrize(
    "patch",
    [
        {"threshold": 1.2},
        {"threshold": "1.234"},
        {"threshold": "01"},
        {"threshold": "NaN"},
        {"threshold": "-1"},
        {"threshold": "1e9"},
        {"condition": "hsn"},
        {"condition": "discount", "threshold": "100.01"},
        {"condition": "script"},
        {"operator": "=="},
        {"enabled": 1},
        {"message": " "},
        {"message": "a\nb"},
        {"action": "fail"},
    ],
)
def test_strict(patch: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        policy.Rule.model_validate(RULE | patch)


def test_findings() -> None:
    fields = proposed(SAMPLE.splitlines())
    fields["total"]["corrected"] = "1,120.99"

    def run(**kwargs: Any) -> list[dict[str, Any]]:
        rule = policy.Rule.model_validate(RULE | kwargs)
        return list(policy.findings(policy.Draft(version=0, rules=[rule]), fields))

    assert not run()
    assert run(operator="gte")[0]["key"] == "total"
    assert not run(enabled=False, threshold="0")
    assert run(condition="po", threshold="1")[0]["key"] == "po"
    fields["po"]["corrected"] = "PO123"
    assert not run(condition="po", threshold="1")
    fields["currency"]["raw"] = "USD"
    assert not run()[0]["conclusive"]
    fields["currency"]["raw"] = "INR"
    assert not run(condition="discount", threshold="5")
    assert "5%" in run(condition="discount", threshold="5", operator="gte")[0]["detail"]
    fields["line.0.discount"]["corrected"] = "15.01%"
    assert run(condition="discount", threshold="15")[0]["page"] == 1
    fields["line.0.discount"]["corrected"] = "5% then 10%"
    assert not run(condition="discount", threshold="15")[0]["conclusive"]
    for name, keys in [
        ("gstin", ["buyerGSTIN"]),
        ("supplierGSTIN", []),
        ("buyerGSTIN", ["buyerGSTIN"]),
        ("hsn", ["line.1.hsn"]),
    ]:
        fields["line.1.description"] = {"raw": "Extra"}
        assert [
            m["key"] for m in run(condition=name, threshold=None, operator=None)
        ] == keys


@pytest.mark.parametrize("saved", [True, False])
def test_policy_workflow(tmp_path: Path, saved: bool) -> None:
    password = "synthetic-only-secret" if saved else None
    app = create(tmp_path, 8181, "once", saved, password=password)
    doc = API + "/documents/demo"
    body = {"version": 0, "rules": [RULE]}
    with TestClient(app, base_url=URL, headers={"origin": URL}) as client:
        assert client.get(PATH).status_code == 401
        csrf = client.post(API + "/session", json={"token": "once"}).json()["csrf"]
        assert client.put(PATH, json=body).status_code == 403
        client.headers["X-CSRF-Token"] = csrf
        assert client.get(PATH).json()["items"] == []
        fields = proposed(SAMPLE.replace("1131", "1121").splitlines())
        with app.state.engine.begin() as c:
            c.exec_driver_sql(
                """INSERT INTO document VALUES('demo','2026-12-12','invoice',?,'application/pdf','review',1,NULL,'job',1,'key')""",
                (hashlib.sha256(b"synthetic").hexdigest(),),
            )
            c.exec_driver_sql(INSERT["revision"], ("demo", 1, json.dumps(fields)))
            c.exec_driver_sql(INSERT["asset"], ("demo", 0, b"synthetic"))

        def validate() -> dict[str, Any]:
            return dict(
                client.post(
                    doc + "/validate", json={"revision": 1, "profileVersion": "INR-1"}
                ).json()
            )

        def export(run: dict[str, Any], fmt: str = "csv") -> Any:
            return client.post(
                doc + "/exports",
                json={"revision": 1, "runId": run["runId"], "format": fmt},
            )

        original = validate()
        assert original["status"] == "Validated"
        for rules in [
            [RULE, RULE],
            [RULE, RULE | {"id": "two"}],
            [RULE] * 13,
            [RULE | {"action": "block"}],
        ]:
            assert (
                client.put(PATH, json={"version": 0, "rules": rules}).status_code == 422
            )
        preview = client.post(PATH + "/preview", json=body).json()
        assert preview["checked"] == 1 and preview["affected"][0]["number"] == "INV-004"
        assert export(original).status_code == 200
        first = client.put(PATH, json=body).json()
        assert first["version"] == 1
        assert export(original).status_code == 409
        assert client.put(PATH, json=body).status_code == 409
        review = validate()
        assert review["status"] == "Needs review" and review["policy"] == first
        assert review["checks"][-1]["detail"] == preview["affected"][0]["details"][0]
        assert client.put(PATH, json=body | {"version": 1}).json() == first
        assert b"Check delegation limit" in export(review).content
        assert export(review, "pdf").content.startswith(b"%PDF")
        with ZipFile(io.BytesIO(export(review, "zip").content)) as z:
            assert b"Check delegation limit" in z.read("source_data.json")
        assert client.put(PATH, json={"version": 1, "rules": []}).json()["version"] == 2
        assert export(review).status_code == 409
        assert validate()["status"] == "Validated"
        for n in range(2, 23):
            assert (
                client.put(
                    PATH,
                    json={"version": n, "rules": first["rules"] if n % 2 == 0 else []},
                ).json()["version"]
                == n + 1
            )
        page = client.get(PATH).json()
        assert page["more"] and len(page["items"]) == 20
        assert client.get(PATH + "?before=4").json()["items"][-1] == first
        with app.state.engine.begin() as c:
            result: dict[str, Any] = {"status": "Failed validation", "checks": []}
            policy.apply(c, fields, result)
            assert result["status"] == "Failed validation" and result["checks"]
    other = database(None)
    with other.begin() as c:
        assert policy.current(c).version == 0
    other.dispose()
    if saved:
        reopened = database(tmp_path / "store.sqlite", password)
        with reopened.begin() as c:
            assert policy.current(c).version == 23
            payload = c.exec_driver_sql(
                "SELECT payload FROM policy_version WHERE version=1"
            ).scalar_one()
            assert (
                isinstance(payload, bytes) and b"Check delegation limit" not in payload
            )
            c.exec_driver_sql(
                "UPDATE policy_version SET payload=? WHERE version=23", (payload,)
            )
            with pytest.raises(DBAPIError):
                policy.current(c)
        reopened.dispose()
