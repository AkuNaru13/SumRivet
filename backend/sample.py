"""Only internally generated sample bytes may enter this demo path."""

import io

from reportlab.pdfgen.canvas import Canvas

SAMPLE = """Invoice No: INV-004
Invoice Date: 2026-12-02
Currency: INR
Supplier: Sample Books
Supplier GSTIN: 27ABCDE1234F1Z5
Buyer: Example Store
Item: Ledger | 4820 | 2 | 500 | 50 | 950
Taxable amount: 950
CGST: 85.50
SGST: 85.50
IGST: 0
Total tax: 171
Grand total: 1131.00"""


def sample() -> bytes:
    buf = io.BytesIO()
    doc = Canvas(buf, pagesize=(500, 610), invariant=1)
    doc.setFillColorRGB(0.09, 0.19, 0.34)
    doc.rect(0, 510, 500, 100, fill=1, stroke=0)
    doc.setFillColorRGB(1, 1, 1)
    doc.setFont("Helvetica-Bold", 22)
    doc.drawString(36, 555, "Sample Books")
    doc.setFont("Helvetica", 10)
    doc.drawRightString(464, 555, "INVOICE   /   DEMONSTRATION")
    doc.setFillColorRGB(0.09, 0.19, 0.34)
    for i, line in enumerate(SAMPLE.splitlines()):
        y = 475 - i * 32
        if i in (6, 12):
            doc.setFillColorRGB(0.92, 0.95, 0.99)
            doc.rect(26, y - 10, 448, 31, fill=1, stroke=0)
            doc.setFillColorRGB(0.09, 0.19, 0.34)
        doc.setFont("Helvetica-Bold" if i in (0, 12) else "Helvetica", 13)
        doc.drawString(36, y, line)
    doc.setFont("Helvetica", 10)
    doc.drawString(36, 32, "Synthetic example   /   No payment due")
    doc.save()
    return buf.getvalue()
