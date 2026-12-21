"""Private, revision-bound evidence export. Never reopen uploads in the API process."""

import hashlib
import io
import json
import textwrap
from typing import Any
from zipfile import ZIP_DEFLATED, ZipFile

from reportlab.pdfgen.canvas import Canvas


def highlights(result: dict[str, Any]) -> bytes:
    """Map non-passing checks to the same normalized field boxes as the viewer."""
    buf = io.BytesIO()
    pdf = Canvas(buf, pagesize=(612, 842))
    pdf.setTitle("SumRivet | Evidence locations")
    findings = [
        (i, c) for i, c in enumerate(result["checks"], 1) if c["status"] != "passed"
    ]
    pages = sorted({c["page"] or 0 for _, c in findings}) or [0]
    for page in pages:
        group = [(n, c) for n, c in findings if (c["page"] or 0) == page]
        for start in range(0, max(1, len(group)), 8):
            pdf.setFillColorRGB(0.07, 0.15, 0.28)
            pdf.setFont("Helvetica-Bold", 17)
            pdf.drawString(
                32,
                800,
                "Evidence locations   /   "
                + (f"Source page {page}" if page else "No page reference"),
            )
            pdf.setFont("Helvetica", 10)
            pdf.drawString(
                32, 778, f"Run {result['runId']}   /   Revision {result['revision']}"
            )
            pdf.drawString(
                32,
                755,
                "Schematic field positions. Compare with the enclosed original. Check numbers follow source_data.json.",
            )
            if not group:
                pdf.drawString(
                    32, 710, "No failed or review checks in this validation run."
                )
            for i, (number, check) in enumerate(group[start : start + 8]):
                field = result["fields"].get(check["key"], {})
                box = (
                    field.get("box")
                    if page
                    and page == field.get("page")
                    and check["label"] != "Page coverage"
                    else None
                )
                y = 669 - i * 83
                pdf.setStrokeColorRGB(0.74, 0.8, 0.88)
                pdf.line(32, y - 7, 580, y - 7)
                failed = check["status"] == "failed"
                color = (0.71, 0.16, 0.09) if failed else (0.52, 0.28, 0.02)
                pdf.setFillColorRGB(*color)
                pdf.setFont("Helvetica-Bold", 11)
                pdf.drawString(
                    100,
                    y + 52,
                    f"#{number}   {check['status'].upper()}   /   {check['label'][:55]}",
                )
                if box:
                    x1, y1, x2, y2 = box
                    pdf.rect(34, y, 50, 66)
                    pdf.setStrokeColorRGB(*color)
                    pdf.rect(
                        34 + 50 * x1,
                        y + 66 * (1 - y2),
                        50 * (x2 - x1),
                        66 * (y2 - y1),
                        fill=1,
                    )
                    location = "Box (left, top, right, bottom)  " + ", ".join(
                        f"{v:.4f}" for v in box
                    )
                else:
                    location = "No field box available. Review the source manually."
                pdf.setFillColorRGB(0.07, 0.15, 0.28)
                pdf.setFont("Helvetica", 9)
                pdf.drawString(100, y + 36, location)
                for line, part in enumerate(
                    textwrap.wrap(check["detail"], width=82, max_lines=2)
                ):
                    pdf.drawString(100, y + 21 - line * 13, part)
            pdf.drawString(
                32,
                35,
                "Coordinates are fractions from the top left. Full text and exact coordinates are in source_data.json.",
            )
            pdf.showPage()
    pdf.save()
    return buf.getvalue()


def letter(result: dict[str, Any], digest: str) -> bytes:
    buf = io.BytesIO()
    pdf = Canvas(buf, pagesize=(612, 842))
    pdf.setTitle("SumRivet | Review cover letter")
    pdf.setFillColorRGB(0.07, 0.15, 0.28)
    pdf.setFont("Helvetica-Bold", 18)
    pdf.drawString(42, 780, "SumRivet   /   Review cover letter")
    pdf.setFont("Helvetica", 11)
    for i, line in enumerate(
        [
            "To the reviewer,",
            "Please compare the enclosed validation snapshot with the original invoice.",
            f"Validation outcome: {result['status']}",
            f"Profile: {result['engineVersion']}    /    Tolerance: INR {result['tolerance']}",
            f"Revision: {result['revision']}    /    Validated: {result['created']}",
            f"Run: {result['runId']}",
            "Original file SHA-256:",
            digest,
            "The report includes reviewer edits where present. See source_data.json for the exact values.",
            "This automated summary is unsigned. It is not an audit opinion or tax certification.",
            "Checksums detect changes against a trusted copy of the manifest. They do not prove origin.",
            "Keep this unencrypted package private. Treat the original file as untrusted.",
            "Prepared for private evaluation with synthetic documents only.",
        ]
    ):
        pdf.drawString(42, 725 - 29 * i, line)
    pdf.save()
    return buf.getvalue()


def pack(
    result: dict[str, Any], original: bytes, mime: str, digest: str, validation: bytes
) -> bytes:
    suffix = {"application/pdf": "pdf", "image/png": "png", "image/jpeg": "jpg"}[mime]
    files = {
        "invoice." + suffix: original,
        "validation_report.pdf": validation,
        "evidence_highlights.pdf": highlights(result),
        "auditor_letter.pdf": letter(result, digest),
        "source_data.json": json.dumps(
            {**result, "sourceSha256": digest, "sourceMime": mime, "packVersion": 1},
            ensure_ascii=False,
        ).encode(),
    }
    manifest = "".join(
        f"{hashlib.sha256(data).hexdigest()}  {name}\n"
        for name, data in sorted(files.items())
    )
    buf = io.BytesIO()
    with ZipFile(buf, "w", compression=ZIP_DEFLATED, compresslevel=1) as archive:
        for name, data in files.items():
            archive.writestr(name, data)
        archive.writestr("checksums.sha256", manifest)
    return buf.getvalue()
