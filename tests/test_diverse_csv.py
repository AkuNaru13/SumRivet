import csv
from pathlib import Path

import pytest

from scripts.generate_diverse_benchmark import filename, write_cases
from scripts.summarize_diverse_benchmark import summarize
from tests.diverse_csv import evaluate, load_cases
from tests.unseen_100 import generate


def test_manifest_roundtrip_and_tampering(tmp_path: Path) -> None:
    folder = tmp_path / "cases"
    write_cases(folder, 2)
    cases = load_cases(folder)
    assert len(cases) == 2
    assert cases[0][:2] == generate(0)
    with pytest.raises(FileExistsError):
        write_cases(folder, 2)
    (folder / filename(1)).write_bytes(b"changed synthetic bytes")
    with pytest.raises(ValueError, match="Changed synthetic case"):
        load_cases(folder)


def test_unsupported_proposals_distinct_from_misreads() -> None:
    _, truth = generate(4)
    fields = {
        "total": {"raw": "9.99", "page": 1, "status": "ocr", "box": [0, 0, 1, 1]},
        "igst": {"raw": "0", "page": 1, "status": "ocr", "box": [0, 0, 1, 1]},
        "buyer": {"raw": "unsourced"},
        "pan": {"raw": None},
    }
    row = evaluate(4, truth, fields)
    assert row["invented_values"] == 2
    assert row["unsupported_keys"] == "buyer igst"
    assert row["amount_correct"] == 0


def test_invoice_weighting_and_false_pass(tmp_path: Path) -> None:
    path = tmp_path / "scores.csv"
    with path.open("w", newline="") as out:
        csv.writer(out).writerows(
            [
                [
                    "id",
                    "amount_correct",
                    "amount_hits",
                    "amounts",
                    "line_items_found",
                    "line_items_expected",
                    "validated",
                    "correct",
                    "invented_values",
                ],
                [1, 1, 2, 2, 1, 1, True, False, 0],
                [2, 0, 0, 6, 1, 3, False, False, 2],
            ]
        )
    with pytest.raises(ValueError, match="complete run"):
        summarize(path)
    report = summarize(path, 2)
    assert "Amount accuracy: 50.0%" in report
    assert "Pooled amount accuracy: 25.0%" in report
    assert "Line-item recall: 50.0%" in report
    assert "False passes: 1" in report
    assert "Invented values: 2" in report


def test_fresh_variants_cannot_be_substituted(tmp_path: Path) -> None:
    folder = tmp_path / "fresh"
    write_cases(folder, 1, fresh=2)
    assert load_cases(folder, fresh=2)[0][:2] == generate(0, fresh=2)
    for other in (0, 1):
        with pytest.raises(ValueError, match="Changed synthetic case"):
            load_cases(folder, fresh=other)
