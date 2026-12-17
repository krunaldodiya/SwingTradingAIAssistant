import delivery_bear_hold as trial
import pytest


@pytest.mark.parametrize("median,keep", [(-2.01, True), (-2, False), (2.1, False)])
def test_bear_retention_never_adds_risk(median, keep):
    ranking = list("ABCDEFGHIJK")
    sectors = {n: n for n in ranking}
    baseline = dict.fromkeys(ranking[:10], 0.08)
    selected = trial.adjust(median, {"K": 1}, ranking, baseline, sectors, set())
    assert ("K" in selected) == keep
    assert sum(selected.values()) <= sum(baseline.values())
    assert trial.adjust(median, {"K": 1}, ranking, baseline, sectors, {"K"}) == baseline


def test_shortlist_does_not_expand_when_thin():
    assert trial.adjust(
        -3, {"B": 1}, ["A", "B"], {"A": 0.04}, {"A": "one", "B": "two"}, set()
    ) == {"B": 0.04}
    assert trial.adjust(None, {}, [], {}, {}, set()) == {}
