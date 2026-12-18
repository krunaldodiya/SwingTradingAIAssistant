from types import SimpleNamespace

import delivery_absolute_control as control
import pytest
import rotation


def test_labels_cannot_change_rank_or_impose_industry_limit():
    scores = dict(zip("ABCDEFGHIJK", range(11), strict=True))
    group = dict.fromkeys(scores, "Banks")
    original = (scores, {}, group, {}, ["D"])
    unknown = (scores, {}, {}, {}, ["D"])
    panel, features = control.independent(original, unknown)
    assert panel[2] == features[2] == control.independent(unknown, original)[0][2]
    assert original[2] == group and unknown[2] == {}
    assert rotation.peer_relative_rank(scores, features[2]) == rotation.percentiles(
        scores
    )
    order = list(reversed(scores))
    assert rotation.choose(order, group) == order[:2]
    assert rotation.choose(order, features[2]) == order[:10]


def test_shortlist_and_regime_invariants():
    original = ({"A": 1, "B": 2}, {}, {"A": "Banks"}, {}, ["D"])
    expected = {0: {"breadth": {"A": 1}}}
    trial = {0: {"breadth": {"B": 1}}}
    rankings = {0: ["B"]}
    engine = SimpleNamespace(
        rank_first_order_provenance=lambda *a, **kw: (trial, rankings),
        daily_retention_decision_regimes=lambda *a: {"D": "weak"},
    )
    args = engine, original, original, expected
    assert control.rules(args)[-1] == 1
    rankings[0].append("A")
    with pytest.raises(ValueError, match="selection"):
        control.rules(args)
    rankings[0].pop()
    engine.daily_retention_decision_regimes = lambda features, orders: orders
    with pytest.raises(ValueError, match="regimes"):
        control.rules(args)
