import json
from decimal import Decimal
from types import SimpleNamespace

import delivery_funding_outcomes as study
import pytest
from delivery_funding_outcomes import compare, outcome, roundtrip


def test_equal_dates_not_equal_orders():
    rows = {
        1: {"full": [1, 3], "short": [5]},
        2: {"full": [-2], "short": [-4, -2, -3]},
        3: {"full": [99]},
    }
    result = compare(rows)
    assert result["dates"] == 2
    assert result["spread_pp"] == 1
    assert result["full_pct"] == 0
    assert result["short_win_pct"] == 50
    assert compare({1: {"full": [1]}}) == {"dates": 0}


def test_costs():
    assert roundtrip(100, 100, 100, Decimal(0)) < 0
    assert roundtrip(100, 100, 101, Decimal(0)) > roundtrip(
        100, 100, 101, Decimal(".00125")
    )


@pytest.fixture
def example():
    days = list(range(1, 22))
    bars = [SimpleNamespace(open=p, volume=1000) for p in (100, 102)]
    series = SimpleNamespace(date_to_idx={1: 0, 21: 1}, bars=bars)
    return [
        ("A", 10, 100, 99, 4),
        days,
        [{} for _ in range(10)],
        {"A": series},
        lambda s, d: 220000,
        {},
        Decimal(0),
    ]


def test_shared_budget_and_open_timing(example):
    used = example[5]
    used[1, "A", "ALL"] = 400
    assert outcome(*example) == ("measured", roundtrip(10, 100, 102, Decimal(0)))
    used[1, "A", "SELL"] = 101
    assert outcome(*example)[0] == "capacity"
    used.clear()
    used[21, "A", "ALL"] = 81
    assert outcome(*example)[0] == "capacity"
    example[1].pop()
    assert outcome(*example)[0] == "incomplete"


@pytest.mark.parametrize(
    "index,day", [(0, 2), (1, 1), (2, 1), (4, 20), (6, 1), (7, 21), (8, 3)]
)
def test_blocks(example, index, day):
    example[2][index][day] = {"A": 1}
    assert outcome(*example)[0] == "event_or_block"


def test_price_limits_and_missing_exit(example):
    bars = example[3]["A"].bars
    bars[-1].volume = 0
    assert outcome(*example)[0] == "missing_quote"
    bars[0].open = 101
    assert outcome(*example)[0] == "above_limit"


def test_saved_samples():
    payload = json.loads(study.OUTPUT.read_bytes())
    assert payload["runner"] == study.checksum(study.Path(study.__file__))
    assert payload["source"] == study.checksum(study.base.OUTPUT)
    control = {
        (a["cohort"], a["extra"]): a
        for a in json.loads(study.base.OUTPUT.read_bytes())["accounts"]
    }
    for a in payload["accounts"]:
        ref = control.pop((a["cohort"], a["extra"]))["by_request"]["all/new"]
        assert sum(a["counts"]["short"].values()) == ref["short"]
        assert sum(a["counts"]["full"].values()) == ref["requests"] - ref["short"]
        groups = a["matched"]
        total = groups["all"]
        for split in (("bear", "sideways", "rally"), ("through_2020", "after_2020")):
            assert sum(groups[k]["dates"] for k in split) == total["dates"]
            for field in (
                "short_pct",
                "full_pct",
                "spread_pp",
                "short_win_pct",
                "full_win_pct",
            ):
                assert sum(
                    groups[k][field] * groups[k]["dates"] for k in split
                ) / total["dates"] == pytest.approx(total[field])
    assert not control
