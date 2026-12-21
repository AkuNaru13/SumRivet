"""Synthetic offsetting errors: all totals balance but each printed rate is wrong."""

from io import BytesIO
from pathlib import Path

from reportlab.pdfgen.canvas import Canvas


def rate_example() -> bytes:
    stream = BytesIO()
    page = Canvas(stream, pagesize=(595, 720), invariant=1)
    page.setFillColorRGB(0.08, 0.19, 0.29)
    page.rect(0, 610, 595, 110, fill=1, stroke=0)
    page.setFillColorRGB(1, 1, 1)
    page.setFont("Helvetica-Bold", 22)
    page.drawString(36, 666, "Juniper Print Works")
    page.setFont("Helvetica", 11)
    page.drawString(36, 639, "Synthetic invoice    /    No payment due")
    page.setFillColorRGB(0.08, 0.19, 0.29)
    page.setFont("Helvetica", 12)
    for x, y, value in [
        (36, 575, "Tax Invoice # JP-091"),
        (340, 575, "Date of issue - 2026-11-10"),
        (36, 546, "Currency - INR"),
        (340, 546, "Payment due date - 2026-12-10"),
        (36, 502, "Vendor - Juniper Print Works"),
        (340, 502, "Billed to - Oak Studio"),
        (36, 475, "Supplier GSTIN: 27ABCDE1234F1Z5"),
        (
            36,
            410,
            "Item name | HSN/SAC | Quantity | Unit rate | Discount | Taxable value",
        ),
        (36, 378, "Bound notebook | 4820 | 2 | 500.00 | 5% | 950.00"),
        (300, 320, "Taxable Amount: INR 950.00"),
        (300, 289, "CGST @ 9%: 75.50"),
        (300, 258, "SGST (9%): 95.50"),
        (300, 227, "IGST: 0"),
        (300, 196, "Total GST: 171.00"),
        (300, 141, "Total Invoice Value - INR 1,121.00"),
    ]:
        page.drawString(x, y, value)
    page.setStrokeColorRGB(0.73, 0.81, 0.86)
    for y in (439, 399, 355, 170, 117):
        page.line(36, y, 559, y)
    page.save()
    return stream.getvalue()


if __name__ == "__main__":
    destination = (
        Path(__file__).resolve().parents[1] / "examples" / "offsetting-errors.pdf"
    )
    if not destination.exists():
        with destination.open("xb") as out:
            out.write(rate_example())
