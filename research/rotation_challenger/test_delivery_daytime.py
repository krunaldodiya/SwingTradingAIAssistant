import json
from collections import defaultdict
from datetime import date
from decimal import Decimal
from types import SimpleNamespace

import delivery_daytime as study
import pytest
from delivery_daytime import collect, label, paired, split, strength


def series(close=101):
    return SimpleNamespace(
        date_to_idx={i: i for i in range(81)},
        bars=[SimpleNamespace(open=100, close=close, volume=200000) for _ in range(81)],
    )


def test_score_cutoff():
    data = series()
    initial = strength(data, range(60))
    data.bars[60].close = 1000
    assert strength(data, range(60)) == initial
    assert strength(data, range(1, 61)) > initial
    data.bars[4].volume = 0
    assert strength(data, range(60)) is None
    assert strength(data, range(59)) is None


def test_groups():
    raw = {i: series(100 + i) for i in range(5)}
    assert split(raw, range(60), raw) == {"high": [4, 3], "low": [1, 0]}
    raw[1] = raw[2] = raw[3]
    assert not split(raw, range(60), raw)


def test_outcome_open_only_and_stress():
    raw = {"A": series()}
    raw["A"].bars[80].open = 105
    args = raw, range(59, 81), "A", [{}] * 10, lambda name, d: 1e8
    first = label(*args, Decimal(0))
    assert first[0] == "measured"
    assert first[1] > label(*args, Decimal(".00125"))[1]
    assert first[2] == pytest.approx(100 / 101 - 1)
    raw["A"].bars[60].open = 106
    assert label(*args, Decimal(0))[0] == "above_limit"


def test_paired_uses_equal_dates():
    r = paired([{"high": [1, 3], "low": [-10]}, {"high": [-2], "low": [4, 4, 4]}])
    assert r["high"]["net_pct"] == 0
    assert r["low"]["down_10_pct"] == 50
    assert r["mean_pp"] == 3
    assert r["high"]["loss_pct"] == -1


def test_cross_half_and_empty_side():
    groups = defaultdict(list)
    args = groups, date(2020, 12, 31), date(2021, 2, 1), 22, "bear"
    collect(*args, {"high": [1], "low": []}, False)
    assert not groups
    collect(*args, {"high": [1], "low": [3]}, True)
    assert set(groups) == {"all", "phase_1", "bear", "complete"}


def test_saved_phase_reconciliation():
    data = json.loads(study.OUTPUT.read_bytes())
    assert data["runner"] == study.checksum(study.Path(study.__file__))
    assert data["source"] == study.checksum(study.study.OUTPUT)
    standard, stress = data["results"]
    assert standard["counts"] == stress["counts"]
    for run in data["results"]:
        rows = run["samples"]
        for subset in (
            ["bear", "rally", "sideways"],
            [f"phase_{n}" for n in range(21)],
        ):
            assert sum(rows[k]["dates"] for k in subset) == rows["all"]["dates"]
            assert sum(
                rows[k]["mean_pp"] * rows[k]["dates"] for k in subset
            ) == pytest.approx(rows["all"]["mean_pp"] * rows["all"]["dates"])
        for row in rows.values():
            assert row["high"]["net_pct"] - row["low"]["net_pct"] == pytest.approx(
                row["mean_pp"]
            )
