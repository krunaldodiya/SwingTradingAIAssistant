import json
from math import fsum
from types import SimpleNamespace

import delivery_loss_timing as study
import pytest
from delivery_loss_timing import session, summarize, transition


def series(price, close):
    bar = SimpleNamespace(open=price, close=close, volume=10)
    return SimpleNamespace(date_to_idx={1: 0}, bars=[bar])


def test_split_sell_purchase_and_fees():
    carried = transition({"A": 5}, {"A": 100}, {"A": 2}, {})
    trades = [
        (1, "OPEN", "A", "SELL", 4, 55, 2, "0"),
        (1, "OPEN", "B", "BUY", 2, 20, 1, "5"),
    ]
    book, _, r = session(
        1, {"A": series(55, 53), "B": series(20, 21)}, carried, trades, {}, {}
    )
    assert book == {"A": 6, "B": 2}
    assert r == {
        "overnight": 50,
        "held_intraday": -12,
        "buy_intraday": 2,
        "fees": -3,
        "unresolved": 0,
        "missing": 0,
    }
    report = summarize([1], [500, 537], [1], [r], 0, 1)
    assert report["net_pct"] == pytest.approx(7.4)
    with pytest.raises(ValueError, match="drift"):
        summarize([1], [500, 536], [1], [r], 0, 1)


def test_transfer_and_no_open_remain_unsplit():
    carried = transition({"A": 10, "B": 1}, {"A": 10, "B": 20}, {}, {"A": "C"})
    raw = {"C": series(50, 11), "B": SimpleNamespace(date_to_idx={})}
    _, _, r = session(1, raw, carried, [], {1: {"B": 17}}, {1: {"B": True}})
    assert r["missing"] == 2
    assert r["unresolved"] == 7
    assert r["overnight"] == r["held_intraday"] == 0


def test_reject_impossible_execution():
    with pytest.raises(ValueError, match="trade"):
        session(
            1,
            {"A": series(50, 53)},
            {},
            [(1, "OPEN", "A", "BUY", 2, 52, 1, "0")],
            {},
            {},
        )
    with pytest.raises(ValueError, match="oversold"):
        session(
            1,
            {"A": series(50, 53)},
            {"A": ("A", 1, 51)},
            [(1, "OPEN", "A", "SELL", 2, 50, 1, "0")],
            {},
            {},
        )


def test_matching_benchmark_close_dates():
    _, _, r = session(1, {"A": series(12, 10)}, {"A": ("A", 1, 8)}, [], {}, {})
    row = summarize([0, 1], [8, 8, 10], [100, 110], [{}, r], 1, 2)
    assert row["index_tri_pct"] == pytest.approx(10)
    assert row["net_pct"] == 25


def test_all_matched_accounts_and_declines():
    source = json.loads(study.study.OUTPUT.read_bytes())
    saved = json.loads(study.OUTPUT.read_bytes())
    assert saved["source"] == study.checksum(study.study.OUTPUT)
    assert saved["runner"] == study.checksum(study.Path(study.__file__))
    ref = {
        (r["cohort"], r["extra_round_trip_bps"]): r
        for r in source["results"]
        if r["cap_fraction"]
    }
    for a in saved["accounts"]:
        original = ref.pop((a["cohort"], a["extra"]))
        assert a["full"]["sessions"] == source["sessions"]
        assert len(a["drawdowns"]) == 3
        assert a["drawdowns"][0]["net_pct"] == pytest.approx(original["metrics"]["dd"])
        for year, row in a["annual"].items():
            assert row["net_pct"] == pytest.approx(
                original["annual"][year]["period_return_pct"]
            )
        for row in [
            a["full"],
            a["early"],
            a["late"],
            *a["drawdowns"],
            *a["annual"].values(),
        ]:
            assert fsum(row["contributions_pp"].values()) == pytest.approx(
                row["net_pct"], abs=1e-6
            )
    assert not ref
