"""Summarize a complete diverse CSV without a dataframe dependency."""

import argparse
import csv
from decimal import Decimal
from pathlib import Path


def summarize(path: Path, count: int = 100) -> str:
    with path.open(encoding="utf8", newline="") as file:
        rows = list(csv.DictReader(file))
    if count < 1 or [int(r["id"]) for r in rows] != list(range(1, count + 1)):
        raise ValueError("Expected a complete run with consecutive case IDs.")
    if any(
        r[k] not in ("True", "False") for r in rows for k in ("validated", "correct")
    ):
        raise ValueError("Invalid boolean column.")

    def total(column: str) -> int:
        return sum(int(r[column]) for r in rows)

    accuracy = sum(Decimal(r["amount_correct"]) for r in rows) / count
    recall = Decimal(total("line_items_found")) / total("line_items_expected")
    pooled = Decimal(total("amount_hits")) / total("amounts")
    false = [
        r["id"] for r in rows if r["validated"] == "True" and r["correct"] == "False"
    ]
    return "\n".join(
        [
            f"Amount accuracy: {accuracy:.1%}",
            f"Line-item recall: {recall:.1%}",
            f"False passes: {len(false)}",
            f"Invented values: {total('invented_values')}",
            f"Pooled amount accuracy: {pooled:.1%}",
            "False pass IDs: " + (", ".join(false) or "none"),
        ]
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path)
    parser.add_argument("--count", type=int, default=100)
    args = parser.parse_args()
    print(summarize(args.csv, args.count))
