from types import SimpleNamespace

import delivery_industry_components as trial
import pytest
import rotation


def fixture():
    scores = dict(zip("ABCDEFGHIJK", range(11), strict=True))
    groups = dict.fromkeys("IJK", "Bank") | dict.fromkeys("ABCDEFGH", "Power")
    panel = (scores, None, groups, {}, ["D"])
    engine = SimpleNamespace(rotation=rotation)

    def plan(features, raw, review_indices):
        assert list(review_indices) == [0]
        ranks = rotation.peer_relative_rank(raw, features[2])
        order = sorted(ranks, key=lambda s: (-ranks[s], s))
        picks = rotation.choose(order, features[2])
        return {0: {"breadth": dict.fromkeys(picks, 0.1)}}, {0: order}

    engine.rank_first_order_provenance = plan
    engine.daily_retention_decision_regimes = lambda *args: {"D": "weak"}
    args = engine, panel, panel, plan(panel, scores, [0])[0]
    return args, trial.base.rules(args)


def test_single_rule_arms_preserve_only_selected_component():
    args, independent = fixture()
    original = rotation.peer_relative_rank
    limited = trial.component(args, independent, cap=True)
    relative = trial.component(args, independent, cap=False)
    assert limited[3] == independent[3] != relative[3]
    assert list(limited[2][0]["breadth"]) == list("KJHG")
    assert (
        relative[3] == args[0].rank_first_order_provenance(args[2], args[1][0], [0])[1]
    )
    assert len(relative[2][0]["breadth"]) == 10
    assert relative[1][2] == independent[1][2]
    assert limited[1][2] == args[2][2]
    assert rotation.peer_relative_rank is original


def test_mismatch_rejects_control_and_restores_rank():
    args, independent = fixture()
    original = rotation.peer_relative_rank
    args[3][0]["breadth"].clear()
    with pytest.raises(ValueError, match="reconstruct"):
        trial.component(args, independent, cap=False)
    independent[3][0].reverse()
    with pytest.raises(ValueError, match="absolute ranking"):
        trial.component(args, independent, cap=True)
    assert rotation.peer_relative_rank is original
