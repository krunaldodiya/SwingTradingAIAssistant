import json
from datetime import date
from pathlib import Path

import delivery_deployment as audit
import pytest
from delivery_deployment import summarize


def test_whole_book_reuses_only_net_cash():
    days = [date(2025, 1, i) for i in (1, 2, 3)]
    orders = {i: {"breadth": ["A"] * n} for i, n in enumerate((1, 2, 0))}
    fills = [
        (days[1], "OPEN", "A", "BUY", 2, 10, 1, "0"),
        (days[1], "OPEN", "A", "BUY", 1, 10, 1, "5"),
        (days[2], "OPEN", "A", "SELL", 1, 12, 1, "0"),
    ]
    result = summarize(days, [100, 100, 98, 103], fills, orders)
    assert [row["cash"] for row in result["initial"]] == [100, 68, 79]
    assert result["initial"][1]["buy_symbols"] == 1
    assert result["at_least_75pct_cash"] == 2
    assert result["shortlist_sizes"] == {0: 1, 1: 1, 2: 1}


def test_inconsistent_balance_rejected():
    day = date(2025, 1, 2)
    with pytest.raises(ValueError, match="invalid account"):
        summarize([day], [100, 90], [], {0: {"breadth": []}})


def test_recorded_exposure_agrees_with_account_and_marked_holdings():
    root = Path(__file__).parent
    report = json.loads(audit.OUTPUT.read_bytes())
    control = root / "delivery_bear_hold_capacity_v2.json"
    assert audit.checksum(control) == report["source"] == audit.REFERENCE
    assert audit.checksum(Path(audit.__file__)) == report["runner"]
    expected = {
        (r["cohort"], r["extra_round_trip_bps"]): r["metrics"]
        for r in json.loads(control.read_bytes())["results"]
        if r["cap_fraction"]
    }
    risk = json.loads((root / "delivery_portfolio_risk_v1.json").read_bytes())
    shock = {
        r["extra"]: r["all"]["levels"]["shock_pct"]["mean"]
        for r in risk["reports"]
        if r["arm"] == "control"
    }
    for row in report["accounts"]:
        metrics = expected.pop((row["cohort"], row["extra"]))
        assert sum(row["shortlist_sizes"].values()) == row["sessions"] == 2961
        for key in ("mean_cash_pct", "median_cash_pct"):
            assert row[key] == pytest.approx(metrics[key], abs=1e-8)
        if row["cohort"] == "bear_hold":
            assert 100 - row["mean_cash_pct"] == pytest.approx(
                10 * shock[row["extra"]], abs=1e-8
            )
    assert not expected
