import delivery_neutral_industry as neutral
import rotation


def test_missing_industries_use_absolute_rank_without_changing_other_groups():
    values = dict(zip("ABCDEFG", range(7), strict=True))
    labels = dict.fromkeys("ACE", "Unclassified") | dict.fromkeys("BDFG", "Banks")
    actual = neutral.neutral(
        rotation.peer_relative_rank, rotation.has_industry_label, values, labels
    )
    absolute = rotation.percentiles(values)
    previous = rotation.peer_relative_rank(values, labels)
    assert actual["E"] != previous["E"]
    assert all(actual[s] == absolute[s] for s in "ACE")
    assert all(actual[s] == previous[s] for s in "BDFG")


def test_no_implicit_matching_and_preserve_unknown_target():
    assert neutral.peer.keep_peer(
        {"A": 2, "B": 1},
        ["A", "B"],
        {"C": 0.1, "D": 0.1},
        {"A": None, "B": "Power", "C": None, "D": "Power"},
        set(),
    ) == {"C": 0.1, "B": 0.1}


def test_nested_replay_does_not_consume_control_review(monkeypatch):
    def control_only(*_):
        raise AssertionError("trial consumed control")

    monkeypatch.setattr(neutral.peer.study, "retention_review", control_only)
    engine = neutral.peer.study.research
    labels = {"A": "Unclassified", "B": "Unclassified"}
    args = (
        engine,
        ([1],),
        (None, None, labels),
        {},
        None,
        None,
        "bear_hold",
        0,
        True,
        ({},) * 10,
        {},
        None,
        None,
    )

    def replay(*inputs):
        review = inputs[-2]
        assert review(1, {"A": 1}, {"B": 0.1}) == {"B": 0.1}
        return {"status": "VERIFIED"}

    result = neutral.arm(
        replay, args, ({}, [["A", "B"]], {1: ("rally", 0, 0, 3)}, 1), True
    )
    assert result["counts"]["avoided_targets"] == 0
