"""Generate synthetic local demo files without accessing user input."""

import io
from pathlib import Path

from reportlab.pdfgen.canvas import Canvas

from backend.sample import sample


def order() -> bytes:
    buf = io.BytesIO()
    page = Canvas(buf, pagesize=(500, 610), invariant=1)
    page.setFont("Helvetica-Bold", 22)
    page.drawString(38, 550, "Purchase order")
    page.setFont("Helvetica", 13)
    for i, text in enumerate(
        [
            "PO No: PO-007",
            "Currency: INR",
            "Supplier: Sample Books",
            "Buyer: Example Store",
            "Description HSN Qty Rate Discount Amount",
            "Ledger 4820 3 500 50 1450",
            "Taxable amount: 1450",
            "Grand total: 1711.00",
            "Synthetic data only. No goods ordered.",
        ]
    ):
        page.drawString(38, 490 - i * 36, text)
    page.save()
    return buf.getvalue()


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1] / "examples"
    root.mkdir(exist_ok=True)
    for name, data in [("invoice.pdf", sample()), ("purchase-order.pdf", order())]:
        target = root / name
        if not target.exists():
            with target.open("xb") as file:
                file.write(data)
