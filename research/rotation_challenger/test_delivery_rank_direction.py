import delivery_rank_direction as study
import pytest


def test_only_observed_changes_and_current_bands():
    old = list("ABCDEFXGH")
    now = list("BACDYGFZX")
    assert study.bands(old, now, now) == [(["A"], ["B"]), (["F", "X"], ["G"])]
    assert study.bands(old, now, ["B", "C", "G", "H"]) == []
    with pytest.raises(ValueError):
        study.bands(old, now + ["A"], now)


def test_direction_precedes_future_and_requires_five_sessions():
    rows = [{"pool": ["A", "B"], "native": ["A", "B"]} for _ in range(7)]
    rows[5] = {"pool": ["B", "A"], "native": ["B", "A"]}
    assert study.select(rows, 4, "native") == []
    assert study.select(rows, 5, "native") == [(["A"], ["B"])]
    rows[6] = {}
    assert study.select(rows, 5, "native") == [(["A"], ["B"])]


def test_equal_weight_and_missing_side():
    groups = [(["A", "B"], ["C"]), (["D"], ["E"])]
    values = {"A": 2, "B": -4, "C": 3, "D": 3, "E": -1}
    assert study.score(groups, values) == (1, 1, 75, 50)
    values["B"] = None
    assert study.score(groups, values) is None


def test_bound_horizon():
    data = {
        "exit": "later",
        "outcomes": {"0": ["measured", 1], "25": ["missing", None]},
    }
    assert study.value(data, "later") == (1, None)
    with pytest.raises(ValueError):
        study.value(data, "earlier")
    data["outcomes"]["25"][1] = 1
    with pytest.raises(ValueError):
        study.value(data, "later")


def test_threshold_requires_both_costs_and_consistency():
    results = [
        {
            "bps": cost,
            "windows": {
                key: {"return_gap_pp": 1, "win_gap_pp": 1}
                for key in ("decade", "2016-2020", "2021-2025")
            },
        }
        for cost in (0, 25)
    ]
    assert study.advance(results, 1)
    assert not study.advance(results, -1)
    results[1]["windows"]["decade"]["win_gap_pp"] = 0.99999
    assert not study.advance(results, 1)
    results[1]["windows"]["decade"]["win_gap_pp"] = 1
    results[0]["windows"]["2021-2025"]["return_gap_pp"] = -0.1
    assert not study.advance(results, 1)


def test_same_industry_only_and_no_duplicate_replacements():
    old = list("CDEAB")
    row = {
        "pool": list("ABCDE"),
        "native": ["A", "B"],
        "labels": {"A": "Bank", "B": "Bank", "C": "Bank", "D": "Energy", "E": None},
    }
    assert study.substitute(old, row) == ["A", "C"]
    row["labels"]["D"] = "Bank"
    assert study.substitute(old, row) == ["D", "C"]
    row["labels"] = dict.fromkeys(old, None)
    assert study.substitute(old, row) == ["A", "B"]
