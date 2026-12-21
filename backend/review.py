import csv
import hashlib
import io
import json
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, Literal
from uuid import uuid4

from fastapi import FastAPI, Header, Response
from pydantic import Field
from reportlab.pdfgen.canvas import Canvas
from sqlalchemy.engine import Connection, Engine

from . import matching, policy
from .db import INSERT, document_kind
from .evidence import pack
from .extraction import COLUMN, LABELS, MAX_ITEMS, TAX_KEYS, add_line, blank
from .gst import CHECKSUM_VERSION, Mode
from .main import API, Body, failure
from .validation import ENGINE_VERSION, amount, check, compare_order, similar, values
from .vendor_score import scorecards


class Comparison(Body):
    revision: int
    poId: str
    poRevision: int
    tolerance: str = "0.00"


class Settings(Body):
    tolerance: str = Field(pattern=r"^[0-9]{1,2}(?:\.[0-9]{1,2})?$")


class Decision(Body):
    document: str
    candidateRevision: int
    decision: Literal["distinct", "duplicate"]
    reason: str = Field(min_length=3, max_length=150)


class Edit(Body):
    revision: int
    changes: dict[str, str] = Field(
        max_length=len(LABELS)
        + len(TAX_KEYS)
        + MAX_ITEMS * (len(COLUMN) + len(TAX_KEYS) + 3)
    )
    additionalLines: int = Field(default=0, ge=0, le=MAX_ITEMS - 1)


class Validate(Body):
    revision: int
    profileVersion: Literal["INR-1"]
    hsnMode: Mode = "off"
    gstinChecksum: bool = False


class Export(Body):
    revision: int
    runId: str
    format: Literal["json", "csv", "pdf", "zip"]


def stamp() -> str:
    return datetime.now(UTC).isoformat()


def identifier() -> str:
    return str(uuid4())


def report(result: dict[str, Any], fmt: str) -> Response:
    rows = [
        ["Invoice review", result["status"], "Revision", str(result["revision"])],
        ["Scope", "INR arithmetic. Tax rates and registration unverified."],
        ["Profile", result["engineVersion"], "Tolerance", result["tolerance"]],
        ["Action", "Review discrepancies against original evidence before posting."],
        ["Field", "Original", "Reviewed", "Page"],
    ]
    rows.insert(-1, ["GSTIN checksum", result.get("gstinChecksum") or "Not selected"])
    if snapshot := result.get("policy"):
        rows.insert(
            -1,
            [
                "Workspace policy",
                str(snapshot["version"]),
                snapshot["engine"],
                "Review only",
            ],
        )
    hsn = result.get("hsn")
    if hsn and hsn["mode"] != "off":
        rows[-1:-1] = [
            ["HSN profile", hsn["version"], hsn["mode"], hsn["scope"]],
            [
                "Effective from",
                hsn["effectiveFrom"],
                "Reviewed through",
                hsn["reviewedThrough"],
            ],
            ["Source", "Notification 78/2020 - Central Tax", hsn["source"]],
        ]
    else:
        rows.insert(-1, ["HSN digit check", "Not selected"])
    for key, f in result["fields"].items():
        rows.append(
            [
                key,
                f["raw"] or "",
                f.get("corrected", f["raw"]) or "",
                str(f["page"] or ""),
            ]
        )
    rows.append(["Check", "Outcome", "Evidence", "Page"])
    rows.extend(
        [
            [r["label"], r["status"], r["detail"], str(r["page"] or "")]
            for r in result["checks"]
        ]
    )
    headers = {
        "Content-Disposition": f'attachment; filename="sumrivet-{result["revision"]}.{fmt}"'
    }
    if fmt == "csv":
        buf = io.StringIO()
        csv.writer(buf).writerows(
            [
                [
                    "'" + s
                    if s.lstrip().startswith(("=", "+", "-", "@"))
                    or s.startswith(("\t", "\r", "\n"))
                    else s
                    for s in row
                ]
                for row in rows
            ]
        )
        return Response(buf.getvalue(), media_type="text/csv", headers=headers)
    if fmt == "pdf":
        pdf = io.BytesIO()
        doc = Canvas(pdf, pagesize=(612, 842))
        y = 0
        import textwrap

        for line in [
            part
            for row in rows
            for part in textwrap.wrap("   |   ".join(row), width=80)
        ]:
            if y < 52:
                if y:
                    doc.showPage()
                doc.setFillColorRGB(0.08, 0.16, 0.29)
                doc.setFont("Helvetica-Bold", 16)
                doc.drawString(32, 798, "SumRivet    /    Validation report")
                doc.setFont("Helvetica", 9)
                doc.drawString(
                    32, 776, f"Run {result['runId']}    /    {result['created']}"
                )
                y = 750
            doc.setFont(
                "Helvetica-Bold"
                if line.startswith(("Check ", "Field ", "Invoice review "))
                else "Helvetica",
                9,
            )
            doc.drawString(32, y, line)
            y -= 16
        doc.save()
        return Response(pdf.getvalue(), media_type="application/pdf", headers=headers)
    return Response(json.dumps(result), media_type="application/json", headers=headers)


# Project just the evidence needed by history and matching, keeping edits and raw strings.
SUMMARY_KEYS = ("number", "po", "supplier", "supplierGSTIN", "date", "total")
FIELDS = "reveal(r.fields,'revision',r.document,r.sequence)"
RESULT = "reveal(t.result,'run',t.id,t.document,t.sequence)"
# Limit before grouping runs, and decrypt only the winning revision per document.
RECENT = """
WITH recent AS (
    SELECT id, created, kind, revision FROM document
    WHERE state='review' ORDER BY created DESC,id DESC LIMIT 50
), newest AS (
    SELECT d.id,max(t.rowid) AS last_run FROM recent d
    LEFT JOIN run t ON t.document=d.id AND t.sequence=d.revision GROUP BY d.id
)
"""
RECENT_JOINS = """
FROM recent d JOIN revision r ON r.document=d.id AND r.sequence=d.revision
JOIN newest n ON n.id=d.id LEFT JOIN run t ON t.rowid=n.last_run
ORDER BY d.created DESC,d.id DESC
"""
SUMMARY_SQL = (
    f"json_extract({FIELDS}, " + ", ".join(f"'$.{k}'" for k in SUMMARY_KEYS) + ")"
)


def summary(data: str) -> dict[str, str]:
    return values(
        {
            k: field or {}
            for k, field in zip(SUMMARY_KEYS, json.loads(data), strict=True)
        }
    )


def latest(c: Connection, key: str) -> dict[str, Any] | None:
    row = (
        c.exec_driver_sql(
            f"""SELECT d.*,{FIELDS} AS fields,{RESULT} AS validation FROM document d JOIN revision r
        ON d.id=r.document AND d.revision=r.sequence
        LEFT JOIN run t ON t.document=d.id AND t.sequence=d.revision
        WHERE d.id=? ORDER BY t.rowid DESC LIMIT 1""",
            (key,),
        )
        .mappings()
        .first()
    )
    if not row:
        return None
    run = row["validation"]
    snapshot = json.loads(run) if run else None
    fields = json.loads(row["fields"])
    for name in list(fields):
        if name.endswith(".quantity"):
            fields.setdefault(name.removesuffix("quantity") + "unit", blank())
    return {
        "id": key,
        "revision": row["revision"],
        "fields": fields,
        "result": snapshot
        if snapshot and snapshot.get("engineVersion") == ENGINE_VERSION
        else None,
        "digest": row["digest"],
        "kind": document_kind(key, row["kind"]),
        "pages": row["total_pages"],
    }


def attach(app: FastAPI, engine: Engine) -> None:
    path = API + "/documents"

    @app.get(API + "/policies")
    def policies(before: int = 2147483648) -> Any:
        with engine.begin() as c:
            items = policy.history(c, min(before, 2147483648), 21)
            return {"items": items[:20], "more": len(items) > 20}

    @app.put(API + "/policies")
    def configure_policy(body: policy.Draft) -> Any:
        with engine.begin() as c:
            snapshot = policy.save(c, body, stamp())
            if snapshot is None:
                return failure(
                    409, "policy", "Policies changed. Reload settings before saving."
                )
            return snapshot

    @app.post(API + "/policies/preview")
    def preview_policy(body: policy.Draft) -> Any:
        with engine.begin() as c:
            count = 0
            affected = []
            for key, data in c.exec_driver_sql(f"""
                SELECT d.id,{FIELDS} FROM document d JOIN revision r
                ON r.document=d.id AND r.sequence=d.revision
                WHERE d.state='review' AND d.kind='invoice'
                ORDER BY d.created DESC,d.id DESC LIMIT 50"""):
                count += 1
                fields = json.loads(data)
                matches = list(policy.findings(body, fields))
                if matches:
                    affected.append(
                        {
                            "number": values(fields).get("number") or "Unnumbered",
                            "document": key[:8],
                            "count": len(matches),
                            "details": [m["detail"] for m in matches[:3]],
                        }
                    )
            return {"checked": count, "affected": affected}

    @app.get(API + "/settings")
    def settings() -> dict[str, str]:
        with engine.begin() as c:
            return {
                "tolerance": c.exec_driver_sql(
                    "SELECT tolerance FROM settings"
                ).scalar_one(),
                "profile": "INR-1",
            }

    @app.put(API + "/settings")
    def configure(body: Settings) -> Any:
        with engine.begin() as c:
            if Decimal(body.tolerance) > 1:
                return failure(
                    422, "tolerance", "Maximum rounding tolerance is INR 1.00."
                )
            c.exec_driver_sql("UPDATE settings SET tolerance=?", (body.tolerance,))
            c.exec_driver_sql("DELETE FROM run")
        return settings()

    @app.patch(API + "/matches/{candidate}")
    def decide(candidate: str, body: Decision, if_match: int = Header()) -> Any:
        with engine.begin() as c:
            d, other = latest(c, body.document), latest(c, candidate)
            if (
                not d
                or not other
                or d["revision"] != if_match
                or other["revision"] != body.candidateRevision
                or not d["result"]
            ):
                return failure(409, "revision", "Revalidate before deciding.")
            if (
                not any(
                    item.get("candidate") == candidate for item in d["result"]["checks"]
                )
                or len(body.reason.strip()) < 3
                or not body.reason.isprintable()
            ):
                return failure(
                    422, "decision", "Select a current match and include a reason."
                )
            c.exec_driver_sql(
                INSERT["decision"],
                (
                    body.document,
                    candidate,
                    if_match,
                    body.candidateRevision,
                    body.decision,
                    body.reason.strip(),
                    stamp(),
                ),
            )
            c.exec_driver_sql("DELETE FROM run WHERE document=?", (body.document,))
            return {"decision": body.decision}

    @app.get(path + "/{key}/matches")
    def matches(key: str) -> Any:
        with engine.begin() as c:
            doc = latest(c, key)
            if not doc or not doc["result"]:
                return failure(409, "run", "Validate the invoice first.")
            return {
                "items": [
                    item for item in doc["result"]["checks"] if "candidate" in item
                ]
            }

    @app.get(path)
    def history() -> dict[str, Any]:
        with engine.begin() as c:
            rows = c.exec_driver_sql(
                f"""{RECENT} SELECT d.id,d.created,d.kind,d.revision,{SUMMARY_SQL},
                json_extract({RESULT},'$.engineVersion','$.status') {RECENT_JOINS}"""
            )
            items = []
            for key, created, kind, revision, data, run in rows:
                version, value = json.loads(run) if run else (None, None)
                status = value if version == ENGINE_VERSION else None
                kind = document_kind(key, kind)
                v = summary(data)
                items.append(
                    {
                        "id": key,
                        "kind": kind,
                        "revision": revision,
                        "created": created,
                        "number": (v["po"] or v["number"])
                        if kind == "po"
                        else v["number"],
                        "supplier": v["supplier"],
                        "total": v["total"],
                        "status": "Saved"
                        if kind != "invoice"
                        else status or "Awaiting review",
                    }
                )
            return {"items": items}

    @app.get(API + "/vendors")
    def vendors() -> dict[str, Any]:
        with engine.begin() as c:
            rows = c.exec_driver_sql(f"""
                {RECENT} SELECT d.id,d.kind,{FIELDS},
                json_extract({RESULT},'$.engineVersion','$.status','$.checks') {RECENT_JOINS}
            """)
            documents = []
            for key, kind, fields, snapshot in rows:
                if document_kind(key, kind) == "grn":
                    continue
                result = None
                if snapshot:
                    version, status, checks = json.loads(snapshot)
                    if version == ENGINE_VERSION:
                        result = {"status": status, "checks": checks}
                documents.append(
                    {
                        "id": key,
                        "kind": kind,
                        "fields": json.loads(fields),
                        "result": result,
                    }
                )
        return scorecards(documents)

    @app.get(path + "/{key}")
    def detail(key: str) -> Any:
        with engine.begin() as c:
            return latest(c, key) or failure(404, "missing", "Document unavailable.")

    @app.patch(path + "/{key}")
    def edit(key: str, body: Edit, includeDocument: bool = False) -> Any:
        with engine.begin() as c:
            d = latest(c, key)
            if not d or body.revision != d["revision"]:
                return failure(409, "revision", "Refresh before editing.")
            count = sum(k.endswith(".description") for k in d["fields"])
            if count + body.additionalLines > MAX_ITEMS:
                return failure(
                    422, "limit", f"An invoice can contain up to {MAX_ITEMS} lines."
                )
            for i in range(count, count + body.additionalLines):
                if not body.changes.get(f"line.{i}.description", "").strip():
                    return failure(
                        422, "description", f"Enter a description for item {i + 1}."
                    )
                add_line(d["fields"], i)
                d["fields"][f"line.{i}.unit"] = blank()
                if d["kind"] == "grn":
                    d["fields"][f"line.{i}.returned"] = blank()
            for field, text in body.changes.items():
                if (
                    field not in d["fields"]
                    or len(text) > 100
                    or not text.isprintable()
                ):
                    return failure(422, "field", "Check the field name or length.")
                d["fields"][field]["corrected"] = text.strip()
            revision = body.revision + 1
            c.exec_driver_sql(
                INSERT["revision"],
                (key, revision, json.dumps(d["fields"])),
            )
            c.exec_driver_sql(
                "UPDATE document SET revision=? WHERE id=?", (revision, key)
            )
            if d["kind"] != "grn":
                c.exec_driver_sql("DELETE FROM run")
            if includeDocument:
                return {**d, "revision": revision, "result": None}
            return {"revision": revision}

    @app.post(path + "/{key}/three-way")
    def three_way(key: str, body: matching.Match) -> Any:
        if len(key) > 80:
            return failure(404, "selection", "Invoice unavailable.")
        refs = [
            matching.Reference(id=key, revision=body.revision),
            body.order,
            *body.receipts,
        ]
        ids = [r.id for r in refs]
        if len(set(ids)) != len(ids):
            return failure(422, "selection", "Choose each document once.")
        placeholders = ",".join("?" for _ in ids)
        with engine.begin() as c:
            rows = c.exec_driver_sql(
                f"""
                SELECT d.id,d.kind,d.revision,d.digest,{FIELDS}
                FROM document d JOIN revision r ON r.document=d.id AND r.sequence=d.revision
                WHERE d.state='review' AND d.id IN ({placeholders})""",
                tuple(ids),
            )
            docs = {
                k: {
                    "id": k,
                    "kind": document_kind(k, kind),
                    "revision": rev,
                    "digest": digest,
                    "fields": json.loads(data),
                }
                for k, kind, rev, digest, data in rows
            }
        for ref, expected in zip(
            refs, ["invoice", "po", *(["grn"] * len(body.receipts))], strict=True
        ):
            if ref.id not in docs or docs[ref.id]["kind"] != expected:
                return failure(
                    404,
                    "selection",
                    "Select an invoice, a purchase order and available receipts.",
                )
            if docs[ref.id]["revision"] != ref.revision:
                return failure(
                    409,
                    "revision",
                    "A document changed. Reopen the invoice before comparing.",
                )
        return matching.compare(
            docs[key], docs[body.order.id], [docs[r.id] for r in body.receipts], body
        )

    @app.post(path + "/{key}/compare")
    def compare(key: str, body: Comparison) -> Any:
        tolerance = amount(body.tolerance)
        if tolerance is None or tolerance > Decimal("100.00"):
            return failure(422, "tolerance", "Specify an INR tolerance from 0 to 100.")
        with engine.begin() as c:
            d, po = latest(c, key), latest(c, body.poId)
            if not d or not po or po["kind"] != "po" or d["kind"] != "invoice":
                return failure(404, "pair", "Select an invoice and a purchase order.")
            if d["revision"] != body.revision or po["revision"] != body.poRevision:
                return failure(409, "revision", "Refresh before comparing.")
            differences = compare_order(
                values(d["fields"]), values(po["fields"]), tolerance
            )
            warnings = []
            for side, document in (("invoice", d), ("order", po)):
                for issue in document["fields"]["total"].get("pageWarnings", []):
                    warnings.append(
                        {
                            "label": "Page coverage",
                            "invoice": "",
                            "order": "",
                            "delta": "",
                            "status": "review",
                            side: f"Page {issue['page']}. {issue['detail']}",
                        }
                    )
            return {"differences": warnings + differences}

    @app.get(path + "/{key}/exports")
    def exports(key: str) -> dict[str, Any]:
        with engine.begin() as c:
            return {
                "items": [
                    dict(item)
                    for item in c.exec_driver_sql(
                        "SELECT format,created FROM export WHERE document=? ORDER BY created DESC",
                        (key,),
                    ).mappings()
                ]
            }

    @app.post(path + "/{key}/validate")
    def validate(key: str, body: Validate) -> Any:
        with engine.begin() as c:
            # Read the current revision and tolerance together. The old run is
            # irrelevant here and can contain a large evidence snapshot.
            row = c.exec_driver_sql(
                f"""
                SELECT d.kind,d.digest,{FIELDS},s.tolerance
                FROM document d JOIN revision r ON r.document=d.id AND r.sequence=d.revision
                CROSS JOIN settings s WHERE d.id=? AND d.revision=?""",
                (key, body.revision),
            ).first()
            if not row:
                return failure(409, "revision", "Reload the current document.")
            kind, digest, raw, tolerance = row
            if kind != "invoice":
                return failure(
                    422, "kind", "Open an invoice to compare this purchase order."
                )
            fields = json.loads(raw)
            result = check(
                fields,
                Decimal(tolerance),
                hsn=body.hsnMode,
                checksum=body.gstinChecksum,
            )
            result["gstinChecksum"] = CHECKSUM_VERSION if body.gstinChecksum else None
            result["tolerance"] = tolerance
            if any("corrected" in f for f in fields.values()):
                result["checks"].append(
                    {
                        "label": "Edited values",
                        "status": "review",
                        "detail": "Calculations use the edits. Resolve differences with the original before posting.",
                        "key": "total",
                        "page": None,
                    }
                )
                if result["status"] == "Validated":
                    result["status"] = "Needs review"
            current = values(fields)
            for other, digest2, revision, data, action, reason in c.exec_driver_sql(
                f"""SELECT d.id, d.digest, d.revision, {SUMMARY_SQL}, m.action,
                reveal(m.reason,'decision',m.document,m.candidate,m.revision,m.candidate_revision,m.action,m.created)
                FROM document d JOIN revision r ON r.document=d.id AND r.sequence=d.revision
                LEFT JOIN decision m ON m.document=? AND m.revision=?
                    AND m.candidate=d.id AND m.candidate_revision=d.revision
                WHERE d.id!=? AND d.kind='invoice' AND d.state='review'""",
                (key, body.revision, key),
            ):
                v = summary(data)
                level = "Exact file" if digest2 == digest else similar(current, v)
                if level:
                    dismissed = action == "distinct" and level != "Exact file"
                    detail = f"{other[:8]} · {v.get('supplier', '')} · {v.get('number', '')} · {v.get('date', '')} · {v.get('total', '')}"
                    result["checks"].append(
                        {
                            "label": level + " match",
                            "status": "passed" if dismissed else "review",
                            "detail": detail
                            + (
                                " · " + action + ": " + reason
                                if action
                                else " · Compare before posting."
                            ),
                            "key": "number",
                            "page": None,
                            "candidate": other,
                            "candidateRevision": revision,
                        }
                    )
                    if not dismissed and result["status"] == "Validated":
                        result["status"] = "Needs review"
            policy.apply(c, fields, result)
            result.update(
                fields=fields,
                revision=body.revision,
                created=stamp(),
                runId=identifier(),
            )
            c.exec_driver_sql(
                INSERT["run"],
                (result["runId"], key, body.revision, json.dumps(result)),
            )
            return result

    @app.post(path + "/{key}/exports")
    def download(key: str, body: Export) -> Response:
        with engine.begin() as c:
            d = latest(c, key)
            if (
                not d
                or body.revision != d["revision"]
                or not d["result"]
                or d["result"]["runId"] != body.runId
            ):
                return failure(409, "revision", "Revalidate before downloading.")
            if body.format == "zip":
                row = c.exec_driver_sql(
                    "SELECT reveal(data,'asset',document,page),mime FROM asset JOIN document ON id=document WHERE document=? AND page=0",
                    (key,),
                ).first()
                if not row or hashlib.sha256(row[0]).hexdigest() != d["digest"]:
                    return failure(
                        409,
                        "integrity",
                        "Original unavailable or changed. Evidence export stopped.",
                    )
                data = pack(
                    d["result"],
                    row[0],
                    row[1],
                    d["digest"],
                    bytes(report(d["result"], "pdf").body),
                )
                output = Response(
                    data,
                    media_type="application/zip",
                    headers={
                        "Content-Disposition": f'attachment; filename="SumRivet_AuditPack_{d["digest"][:12]}_r{body.revision}.zip"'
                    },
                )
            else:
                output = report(d["result"], body.format)
            c.exec_driver_sql(
                "INSERT INTO export VALUES(?,?,?,?,?)",
                (identifier(), key, body.runId, stamp(), body.format),
            )
            return output
