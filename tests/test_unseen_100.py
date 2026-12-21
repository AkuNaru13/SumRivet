"""Audit the challenge fixtures and scorer without using the extractor."""

from collections import Counter
from decimal import ROUND_HALF_UP, Decimal
from hashlib import sha256

import pytest

from tests.unseen_100 import LAYOUTS, SCANS, generate, scenario, score


@pytest.mark.parametrize("fresh", [0, 1, 2])
def test_challenge_truth(fresh: int) -> None:
    ids, hashes = set(), set()
    counts: Counter[str] = Counter()
    for i in range(100):
        data, truth = generate(i, fresh=fresh)
        counts[scenario(i)] += 1
        hashes.add(sha256(data).digest())
        assert data.startswith(b"\xff\xd8" if LAYOUTS[i // 5] in SCANS else b"%PDF-")
        v = {key: value for key, (value, _) in truth.items()}
        ids.add(v["number"])
        subtotal = Decimal(0)
        for j in range(sum(key.endswith(".description") for key in v)):
            p = f"line.{j}."
            gross = Decimal(v[p + "quantity"]) * Decimal(v[p + "price"])
            for token in v[p + "discount"].split(" then "):
                if token.endswith("%"):
                    gross -= (gross * Decimal(token[:-1]) / 100).quantize(
                        Decimal("0.01"), rounding=ROUND_HALF_UP
                    )
                else:
                    gross -= Decimal(token)
            assert Decimal(v[p + "base"]) - gross == (
                7 if scenario(i) == "line" and j == 1 else 0
            )
            subtotal += gross
        assert subtotal == Decimal(v["base"])
        assert ("igst" not in v) == (scenario(i) == "missing")
        if "igst" in v:
            assert Decimal(v["tax"]) - sum(
                Decimal(v[key]) for key in ("cgst", "sgst", "igst")
            ) == (3 if scenario(i) == "tax" else 0)
        due = subtotal + Decimal(v["tax"])
        if "fee" in v:
            due += Decimal(v["fee"])
        assert Decimal(v["total"]) - due == {"fee": -17, "grand": 11}.get(
            scenario(i), 0
        )
    assert len(ids) == len(hashes) == 100
    assert counts == {
        "balanced": 20,
        "grand": 20,
        "line": 20,
        "tax": 20,
        "fee": 10,
        "missing": 10,
    }


def test_direct_finding_requires_correct_evidence() -> None:
    truth = {"total": ("123.00", 1)}
    fields = {
        "total": {"raw": "123.00", "page": 1, "box": [0, 0, 1, 1], "status": "native"}
    }
    result = {
        "status": "Failed validation",
        "checks": [{"status": "failed", "key": "total"}],
    }
    assert score(1, truth, fields, result)["direct"] == 1
    fields["total"]["page"] = 2
    row = score(1, truth, fields, result)
    assert row["direct"] == row["amount_hits"] == 0
    assert row["amounts"] == 1


def test_review_is_neither_a_pass_nor_a_direct_hit() -> None:
    rows = [score(i, {}, {}, {"status": "Validated", "checks": []}) for i in range(100)]
    assert sum(r["false_pass"] for r in rows) == 86
    assert sum(r["seeded"] for r in rows) == 70
    for i in (1, 2, 3, 4, 9, 60):
        row = score(i, {}, {}, {"status": "Needs review", "checks": []})
        assert row["direct"] == row["false_pass"] == 0
