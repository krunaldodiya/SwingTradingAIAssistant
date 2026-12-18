import hashlib
import json
import math
from collections import Counter

import pytest
from delivery_sector_hold import OUTPUT, conditional, keep_peer


def test_keep_best_eligible_once():
    book = {"X": 10, "Y": 25, "Z": 9, "Held": 1}
    sectors = dict.fromkeys([*book, "A", "B", "C"], "tech")
    sectors["C"] = "auto"
    targets = {"A": 0.1, "Held": 0.1, "B": 0.08, "C": 0.1}
    assert list(
        keep_peer(book, ["Held", "X", "Z", "Y"], targets, sectors, {"X"}).items()
    ) == [("Z", 0.1), ("Held", 0.1), ("Y", 0.08), ("C", 0.1)]


def test_no_forced_replacement_or_refill():
    book = {"X": 5, "Y": 0}
    industries = dict.fromkeys(["X", "A", "Y"], "tech")
    assert keep_peer(
        book, ["Y"] + list(range(19)) + ["X"], {"A": 0.1}, industries, set()
    ) == {"A": 0.1}
    assert keep_peer(book, ["X"], {"A": 0.1}, industries, {"A"}) == {"A": 0.1}
    assert keep_peer(book, ["X"], {}, industries, set()) == {}


@pytest.mark.parametrize(
    ("regime", "expected"),
    [("rally", "X"), ("bear", "A"), ("sideways", "A"), ("unknown", "A")],
)
def test_uses_only_current_close(regime, expected):
    counts = Counter()
    decision = conditional(
        lambda day, book, weights: weights,
        {0: ["X"]},
        {1: 0},
        {1: (regime,)},
        {"A": "energy", "X": "energy"},
        {2: {"X"}},
        counts,
    )
    assert decision(1, {"X": 7}, {"A": 0.05}) == {expected: 0.05}
    assert counts["reviews"] == 1
    assert counts["changed_reviews"] == int(expected == "X")


def test_retained_trial_reconciles():
    report = json.loads(OUTPUT.read_bytes())
    assert (
        report["runner"]
        == hashlib.sha256(
            OUTPUT.with_name("delivery_sector_hold.py").read_bytes()
        ).hexdigest()
    )
    assert (
        report["source"]
        == hashlib.sha256(
            OUTPUT.with_name("delivery_bear_hold_capacity_v2.json").read_bytes()
        ).hexdigest()
    )
    assert [r["account"]["extra_round_trip_bps"] for r in report["trials"]] == [0, 25]
    for row in report["trials"]:
        r = row["account"]
        assert r["status"] == "VERIFIED"
        assert r["minimum_sleeve_cash_inr"] >= 0
        assert row["counts"]["reviews"] == r["metrics"]["sessions"] == 2961
        annual = r["metrics"]["annual_return_pct"]
        assert set(annual) == set(map(str, range(2015, 2027)))
        assert math.prod(
            1 + x / 100 for x in annual.values()
        ) * 1000000 == pytest.approx(r["ending_nav_inr"], abs=0.01)
        assert -r["metrics"]["dd"] == pytest.approx(r["recovery"]["max_drawdown_pct"])
