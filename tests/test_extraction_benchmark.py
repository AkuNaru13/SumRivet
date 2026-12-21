from tests.extraction_benchmark import LAYOUTS, VARIANTS, fixture, score


def test_corpus_and_missing_evidence() -> None:
    numbers = set()
    for layout in LAYOUTS:
        for variant in VARIANTS:
            pdf, truth = fixture(layout, variant)
            assert pdf.startswith(b"%PDF-")
            numbers.add(truth["number"])
            assert ("igst" in truth) == (variant != "missing")
    assert len(numbers) == 50


def test_score_counts_wrong_page_and_missing_rows() -> None:
    _, truth = fixture("repeat", "total")
    fields = {
        k: {
            "raw": v,
            "page": 1 if k.startswith("line.0.") or k == "number" else 2,
            "status": "native",
            "box": [0, 0, 1, 1],
        }
        for k, v in truth.items()
    }
    metric = score("repeat", "total", truth, fields)
    assert (
        metric["correct_lines"] == 2
        and metric["correct_amounts"] == metric["amounts"] == 12
    )
    fields["line.1.price"]["page"] = 1
    del fields["line.0.base"]
    metric = score("repeat", "total", truth, fields)
    assert metric["correct_lines"] == 0
    assert metric["correct_amounts"] == 10 and metric["amounts"] == 12
    empty = score("repeat", "total", truth, {"line.0.description": {"raw": None}})
    assert empty["proposed_lines"] == empty["correct_lines"] == 0
