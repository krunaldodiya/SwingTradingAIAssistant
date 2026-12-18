from collections import defaultdict
from datetime import date, timedelta

import delivery_shortlist_pairs as study
import pytest


def test_equal_weight_and_matching():
    assert study.delta(["a", "b"], ["b", "c"]) == {"added": ["c"], "displaced": ["a"]}
    with pytest.raises(ValueError, match="unequal"):
        study.delta([], ["a"])
    result = study.summary(
        [{"added": [2, 4], "displaced": [0, 0]}, {"added": [-1], "displaced": [-2]}]
    )
    assert result["added"] == {"return_pct": 1, "win_pct": 50}
    assert result["edge_pp"] == 2


def test_year_cutoff():
    groups = defaultdict(list)
    for year in (2020, 2025):
        d = date(year, 12, 22)
        study.collect(groups, d, [d, d + timedelta(days=32)], 22, year)
    assert groups == {"all": [2020, 2025], "decade": [2020], "offset_1": [2020]}


def test_incomplete_side_excludes_entire_evening(monkeypatch):
    days = [date(2023, 1, 1) + timedelta(days=i) for i in range(23)]

    def price(raw, span, name, *args):
        if span[0] == days[0] and name == "a":
            return "missing_quote", None, None
        return "measured", 1, None

    monkeypatch.setattr(study, "label", price)
    indices = {day: i for i, day in enumerate(days[:3])}
    orders = {i: {"breadth": ["a"]} for i in indices.values()}
    targets = {i: {"breadth": ["b"]} for i in indices.values()}
    for row in study.evaluate(
        (None, ({}, days), None),
        (None, orders, None, None, indices, None),
        {},
        targets,
        {},
    ):
        assert row["counts"]["terminal"] == row["counts"]["incomplete"] == 1
        assert row["groups"]["decade"]["dates"] == 1
