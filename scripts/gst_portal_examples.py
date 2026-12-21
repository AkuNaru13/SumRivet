"""Reproducible synthetic portal-style structures. Never read taxpayer workbooks."""

from pathlib import Path

from backend.gst_report import Sheet, sheets

RECIPIENT = "27ABCDE1234F1Z0"
SUPPLIER = "29ABCDE1234F1ZW"
HEAD = [
    "GSTIN of supplier",
    "Trade/Legal name",
    "Invoice number",
    "Invoice type",
    "Invoice Date",
    "Invoice Value (₹)",
    "Place of supply",
    "Supply Attract Reverse Charge",
    "Rate (%)",
    "Taxable Value (₹)",
    "Integrated Tax (₹)",
    "Central Tax (₹)",
    "State/UT Tax (₹)",
    "Cess (₹)",
    "ITC Availability",
]
ROW = [
    SUPPLIER,
    "Synthetic supplier",
    "SR-101",
    "Regular",
    "18-11-2026",
    "1180",
    "Delhi",
    "No",
    "18",
    "1000",
    "180",
    "0",
    "0",
    "0",
    "Yes",
]


def example(form: str) -> bytes:
    head = HEAD.copy()
    if form == "GSTR-2A":
        head[-1] = "GSTR-1/5 filing status"
    tables: list[Sheet] = [
        (
            "Summary",
            [24, 26],
            [[form], ["GSTIN", RECIPIENT], ["Tax period", "November 2026"]],
        ),
        (
            "B2B",
            [21] * 15,
            [
                ["Inward supplies"],
                [
                    *head[:2],
                    "Invoice details",
                    "",
                    "",
                    "",
                    *head[6:10],
                    "Tax amount",
                    "",
                    "",
                    "",
                    head[-1],
                ],
                ["", "", *head[2:6], "", "", "", "", *head[10:14]],
                ROW,
                [*ROW[:2], "SR-102", *ROW[3:5], "1160", *ROW[6:]],
                [*ROW[:2], "SR-103", *ROW[3:8], "5", "200", "10", "0", "0", "0", "Yes"],
                [
                    *ROW[:2],
                    "SR-103",
                    *ROW[3:8],
                    "18",
                    "800",
                    "144",
                    "0",
                    "0",
                    "0",
                    "Yes",
                ],
                [*ROW[:2], "SR-104", *ROW[3:-1], "No"],
            ],
        ),
        (
            "B2BA",
            [21] * 16,
            [
                ["Original Invoice Number", *head],
                ["SR-105", *ROW[:2], "SR-105A", *ROW[3:]],
            ],
        ),
        ("CDNR", [28], [["Excluded notes"]]),
    ]
    return sheets(tables)


if __name__ == "__main__":
    for letter in "AB":
        Path(f"examples/gst/portal-2{letter.lower()}.xlsx").write_bytes(
            example("GSTR-2" + letter)
        )
