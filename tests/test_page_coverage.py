"""Synthetic layouts for checking missed page content with the Windows worker."""

from io import BytesIO

import pytest
from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas

from backend.extraction import extract, header
from backend.ingest import unpack
from backend.isolation import run
from backend.validation import check

PARTIES = [
    "Bill Number: NC/098   Bill Date: 2026-10-04",
    "Seller: North Canal Press | Recipient: Windmill School",
    "Seller GSTIN: 19AAAAA0000A1Z0",
    "Currency: INR",
]
HEADER = "Particulars | Unit Rate | HSN | Qty | Disc. | Taxable Amount"
FIRST = "Graph pad | 60 | 4820 | 5 | 20% | 240"
SECOND = "Envelope | 15 | 4817 | 4 | 0 | 60"
TOTALS = [
    "Subtotal: 240",
    "CGST: 0 | SGST: 0 | IGST @ 18%: 43.20",
    "Total GST: 43.20",
    "Invoice Total: 283.20",
]
CONTINUATION = [[*PARTIES, HEADER, FIRST], [SECOND, *TOTALS]]


@pytest.mark.parametrize(
    "title",
    [
        "Item Description",
        "Material details",
        "Product description",
        "DESCRIPTION OF GOODS",
        "Goods description",
        "Material description",
    ],
)
def test_explicit_description_aliases(title: str) -> None:
    assert header(f"Qty | {title} | Rate | Amount") == [
        "quantity",
        "description",
        "price",
        "base",
    ]
    assert header(f"{title} Qty Rate Amount") == [
        "description",
        "quantity",
        "price",
        "base",
    ]
    assert not header(f"{title} | Qty | Qty | Rate | Amount")
    assert not header(f"{title} | Qty | Rate | Amount | Unknown")


@pytest.mark.integration
def test_balanced_continuation_still_requires_review() -> None:
    pages = [
        [*PARTIES, HEADER, FIRST],
        [SECOND, "Card | 10 | 4820 | 2 | 0 | 20"],
        [
            "Pen | 20 | 9608 | 1 | 0 | 20",
            "Subtotal: 340",
            "CGST: 0 | SGST: 0 | IGST: 0",
            "Total GST: 0",
            "Invoice Total: 340",
        ],
    ]
    fields, _ = unpack(run(render(pages)))
    result = check(fields)
    assert result["status"] == "Needs review"
    assert [c["page"] for c in result["checks"] if c["label"] == "Page coverage"] == [
        2,
        3,
    ]
    assert any(
        c["label"] == "Taxable amount" and c["status"] == "passed"
        for c in result["checks"]
    )
    for i, page in enumerate([1, 2, 2, 3]):
        field = fields[f"line.{i}.price"]
        assert field["page"] == page and field["box"] and field["status"] == "native"
    assert fields["line.3.hsn"]["raw"] == "9608"


@pytest.mark.parametrize(
    "pages",
    [
        [[HEADER, FIRST, "Subtotal: 240"], [SECOND]],
        [[HEADER, FIRST], [], [SECOND]],
        [[HEADER, FIRST], ["Other charges", SECOND]],
        [[HEADER, FIRST], ["Envelope | 15 | 4817 | 4 | 60"]],
        [[HEADER, FIRST], ["Envelope | 15 | 4817 | 4 | | 60"]],
        [[HEADER, FIRST], ["Envelope | 15 | 4817 | four | 0 | 60"]],
        [[HEADER, FIRST], ["| " + SECOND + " |"]],
        [[HEADER, FIRST], ["Type | Cost | Code | Count | Tax | Net", SECOND]],
    ],
)
def test_no_inference_across_broken_tables(pages: list[list[str]]) -> None:
    fields = extract(
        [
            [{"text": s, "source": "native", "box": [0, 0, 1, 1]} for s in lines]
            for lines in pages
        ]
    )
    assert "line.1.description" not in fields
    assert fields["total"].get("pageWarnings") or fields["total"].get("emptyPages")


def test_new_header_replaces_previous_order() -> None:
    fields = extract(
        [
            [{"text": s, "source": "native", "box": [0, 0, 1, 1]} for s in lines]
            for lines in [
                [HEADER, FIRST],
                [
                    "Qty | Description of goods | Price | Amount",
                    "4 | Envelope | 15 | 60",
                ],
            ]
        ]
    )
    assert fields["line.1.quantity"]["raw"] == "4"
    assert fields["line.1.description"]["raw"] == "Envelope"
    assert fields["line.1.discount"]["raw"] is None
    assert "pageWarnings" not in fields["total"]


def render(pages: list[list[str]], image_page: int = 0) -> bytes:
    out = BytesIO()
    pdf = Canvas(out, pagesize=(600, 660), invariant=1)
    for page, lines in enumerate(pages, 1):
        for i, text in enumerate(lines):
            pdf.drawString(24, 620 - 24 * i, text)
        if page == image_page:
            image = Image.new("RGB", (1050, 180), "white")
            ImageDraw.Draw(image).text(
                (40, 60),
                "Corrected invoice total: INR 343.20",
                fill="black",
                font=ImageFont.truetype("arial.ttf", 42),
            )
            pdf.drawImage(ImageReader(image), 24, 100, width=525, height=90)
        pdf.showPage()
    pdf.save()
    return out.getvalue()


@pytest.mark.integration
@pytest.mark.parametrize(
    "pages,image_page,status,issue_page",
    [
        ([[*PARTIES, HEADER, FIRST, *TOTALS]], 0, "Validated", 0),
        ([[*PARTIES, HEADER, FIRST], TOTALS], 0, "Validated", 0),
        (
            [[*PARTIES, HEADER, FIRST], [HEADER, SECOND, *TOTALS]],
            0,
            "Failed validation",
            0,
        ),
        (CONTINUATION, 0, "Failed validation", 2),
        (
            [
                [*PARTIES, HEADER, FIRST, *TOTALS],
                ["Supplement", "Handling surcharge INR 60"],
            ],
            0,
            "Needs review",
            2,
        ),
        ([[*PARTIES, HEADER, FIRST, *TOTALS]], 1, "Needs review", 1),
    ],
    ids=[
        "reordered",
        "totals-page",
        "repeated-header",
        "continuation",
        "supplement",
        "mixed",
    ],
)
def test_page_coverage(
    pages: list[list[str]], image_page: int, status: str, issue_page: int
) -> None:
    fields, previews = unpack(run(render(pages, image_page)))
    result = check(fields)
    assert len(previews) == len(pages)
    assert result["status"] == status
    for key, expected in {
        "number": "NC/098",
        "date": "2026-10-04",
        "buyer": "Windmill School",
        "supplier": "North Canal Press",
        "line.0.discount": "20%",
        "line.0.base": "240",
        "igstRate": "18%",
        "total": "283.20",
    }.items():
        assert fields[key]["raw"] == expected
        assert fields[key]["box"]
    if issue_page:
        assert any(
            c["status"] == "review"
            and c["page"] == issue_page
            and c["label"] == "Page coverage"
            for c in result["checks"]
        )
    if status == "Failed validation":
        assert fields["line.1.description"]["page"] == 2
        assert any(
            c["key"] == "base" and c["status"] == "failed" for c in result["checks"]
        )
