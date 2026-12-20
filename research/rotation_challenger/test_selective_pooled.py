from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal as D
from math import isfinite

import pytest
import selective_pooled as pooled
from selective_universe_comparison import _monthly_year_rows


@pytest.mark.parametrize("stress", [0, 25])
def test_q01_actual_fills_reach_95_to_100_percent(stress: int) -> None:
    result = pooled.run_q01_fixture(stress=stress)
    assert result["status"] == "Q01_FILLED"
    assert result["within_target_band"] is True
    assert 95 <= result["invested_pct"] <= 100
    assert result["fill_count"] == 10
    assert len(set(result["filled_symbols"])) == 10
    assert result["fees_inr"] > 0
    assert result["ending_cash_inr"] >= 0
    assert result["total_spent_inr"] <= result["starting_cash_inr"] + 0.01
    assert all(fill["side"] == "BUY" and fill["shares"] > 0 for fill in result["fills"])
    assert all(fill["day"] == "2026-01-06" for fill in result["fills"])
    assert all(
        fill["shares"] * fill["price_inr"] + fill["fee_inr"]
        <= result["starting_cash_inr"]
        for fill in result["fills"]
    )
    daily = result["daily"]
    assert abs(daily[-1]["nav"] - result["ending_equity_inr"]) < 0.01
    assert abs(daily[-1]["cash"] - result["ending_cash_inr"]) < 0.01
    assert (
        abs(
            result["ending_cash_inr"]
            + result["invested_value_inr"]
            - result["ending_equity_inr"]
        )
        < 0.01
    )


def test_q01_quarter_reservation_fails_95_percent_target() -> None:
    result = pooled.run_q01_fixture(reserve_fraction=D("0.25"), per_name_weight=0.025)
    assert result["status"] == "Q01_NOT_MET"
    assert result["within_target_band"] is False
    assert 20 < result["invested_pct"] <= 25
    assert result["fill_count"] == 10
    assert result["ending_cash_inr"] > 700_000


def test_tick_limit_matches_pr_564_reference() -> None:
    assert pooled.tick_limit(100.12) == D("103.15")
    assert pooled.tick_limit(100.0) == D("103.00")


def test_reference_states_warmup_and_future_invariance() -> None:
    days = [date(2025, 1, 1) + timedelta(days=i) for i in range(320)]
    curve = [1_000_000.0]
    for i in range(len(days)):
        ret = 0.001 if i % 2 == 0 else -0.001
        if i >= 270:
            ret = 0.02 if i % 2 == 0 else -0.02
        curve.append(curve[-1] * (1 + ret))
    regimes = dict.fromkeys(days, ("sideways", 0, 0, 0.0))
    flags, diagnostics = pooled.eligibility_decisions(days, curve, regimes)
    assert diagnostics["warmup_sessions"] == 251
    assert diagnostics["eligible_during_warmup"] == 0
    assert all(flags[day] is False for day in days[:251])
    assert any(flags[day] for day in days[251:])
    assert diagnostics["eligible_sessions"] == sum(flags.values())
    assert diagnostics["first_eligible_session"] == next(
        str(day) for day in days if flags[day]
    )
    altered = list(curve)
    for i in range(290, len(altered)):
        altered[i] *= 1.7
    flags2, _ = pooled.eligibility_decisions(days, altered, regimes)
    assert [flags[d] for d in days[:290]] == [flags2[d] for d in days[:290]]


def test_sideways_elevated_trigger_application_and_weak_market_rules() -> None:
    days = [date(2025, 1, 1) + timedelta(days=i) for i in range(4)]
    sectors = {s: f"Sector{s}" for s in "ABCDEFGHIJ"}
    rankings = {i: list("ABCDEFGHIJ") for i in range(4)}
    indexes = {day: i for i, day in enumerate(days)}
    regimes = {
        days[0]: ("sideways", 10, 10, 0.0),
        days[1]: ("bear", 10, 10, -3.0),
        days[2]: ("rally", 10, 10, 3.0),
    }
    flags = {days[0]: True, days[1]: False, days[2]: False}
    review = pooled.make_selective_review(regimes, rankings, indexes, sectors, flags)
    thin = dict.fromkeys("ABCDEFGHIJ", 0.05)
    result = review(days[0], {}, thin)
    assert result == dict.fromkeys("ABCDEFGHIJ", 0.1)
    assert review.record["trigger_invoked"] == 1
    assert review.record["changed_days"] == [str(days[0])]
    bear = dict.fromkeys("ABCDEFGHIJ", 0.1)
    result_bear = review(days[1], {}, bear)
    assert all(abs(v - 0.08) < 1e-12 for v in result_bear.values())
    review_no_trigger = pooled.make_selective_review(
        regimes, rankings, indexes, sectors, dict.fromkeys(days, False)
    )
    result_bear_control = review_no_trigger(days[1], {}, bear)
    assert all(abs(v - 0.08) < 1e-12 for v in result_bear_control.values())
    assert review_no_trigger.record["trigger_invoked"] == 0


def test_planner_caps_and_uses_closing_cash_not_sale_proceeds() -> None:
    securities = {s: (f"ISIN{s}", f"Name {s}", "EQ") for s in "AB"}
    sectors = {"A": "Sector 1", "B": "Sector 2"}
    execution = type(
        "Execution",
        (),
        {"stress": D("0"), "fills": []},
    )()
    planner = pooled.SelectivePooledPlanner(execution, securities, sectors)
    planner.mark_review(date(2025, 1, 1))
    sells, buys = planner.plan(
        {"A": 100},
        0.0,
        {"B": 0.1},
        {"A": 100.0, "B": 100.0},
        100_000.0,
        0.0,
        reserve_by_rank=True,
        whole_shares=True,
    )
    assert sells == {"A": 100}
    assert buys == {}  # no same-open reuse of sale proceeds
    assert planner.logs["2025-01-01"]["targets"]["B"]["reason"] == "CASH_LIMIT"
    planner.mark_review(date(2025, 1, 2))
    _, buys = planner.plan(
        {},
        1_000_000.0,
        {"A": 0.10},
        {"A": 100.0},
        1_000_000.0,
        0.0,
        reserve_by_rank=True,
        whole_shares=True,
    )
    assert buys["A"][0] <= 970  # 10% cap at tick-rounded 103 limit


def test_mixed_tick_sector_industry_and_issuer_caps() -> None:
    securities = {
        "A": ("ISIN-A", "A", "EQ"),
        "B": ("ISIN-B", "B", "EQ"),
        "C": ("ISIN-C", "C", "EQ"),
    }
    sectors = {"A": "Shared", "B": "Shared", "C": "Shared"}
    execution = type("Execution", (), {"stress": D("0"), "fills": []})()
    planner = pooled.SelectivePooledPlanner(execution, securities, sectors)
    planner.mark_review(date(2025, 1, 1))
    _, buys = planner.plan(
        {},
        1_000_000.0,
        {"A": 0.10, "B": 0.10, "C": 0.10},
        {"A": 100.0, "B": 100.0, "C": 100.0},
        1_000_000.0,
        0.0,
        reserve_by_rank=True,
        whole_shares=True,
    )
    assert "A" in buys and "B" in buys and "C" not in buys
    assert planner.logs["2025-01-01"]["targets"]["C"]["reason"] == "INDUSTRY_CAP"


def test_planner_preserves_two_percent_no_trade_band() -> None:
    securities = {"A": ("ISINA", "A", "EQ")}
    sectors = {"A": "Sector A"}
    execution = type("Execution", (), {"stress": D("0"), "fills": []})()
    planner = pooled.SelectivePooledPlanner(execution, securities, sectors)
    planner.mark_review(date(2025, 1, 1))
    sells, buys = planner.plan(
        {"A": 980},
        902_000.0,
        {"A": 0.10},
        {"A": 100.0},
        1_000_000.0,
        0.0,
        reserve_by_rank=True,
        whole_shares=True,
    )
    assert sells == {} and buys == {}  # 2% band preserved: 100k - 98k = 2k < 2% equity
    assert planner.logs["2025-01-01"]["buffered_weights"]["A"] < 0.1


def test_monthly_and_annual_year_boundary_reconciles_to_ending_equity() -> None:
    days = [date(2024, 12, 30), date(2024, 12, 31), date(2025, 1, 1)]
    daily = [
        {
            "day": "2024-12-30",
            "nav": 1_000_000.0,
            "cash": 1_000_000.0,
            "exposure_pct": 0.0,
            "fees": 0.0,
            "turnover": 0.0,
            "buy_fills": 0,
            "sell_fills": 0,
        },
        {
            "day": "2024-12-31",
            "nav": 1_010_000.0,
            "cash": 900_000.0,
            "exposure_pct": 10.89,
            "fees": 100.0,
            "turnover": 100_000.0,
            "buy_fills": 1,
            "sell_fills": 0,
        },
        {
            "day": "2025-01-01",
            "nav": 1_020_100.0,
            "cash": 900_000.0,
            "exposure_pct": 11.77,
            "fees": 50.0,
            "turnover": 10_000.0,
            "buy_fills": 1,
            "sell_fills": 0,
        },
    ]
    monthly, annual = _monthly_year_rows(days, daily, 1_000_000.0)
    assert [row["year"] for row in annual] == ["2024", "2025"]
    assert annual[0]["starting_nav_inr"] == 1_000_000.0
    assert annual[0]["ending_nav_inr"] == 1_010_000.0
    assert annual[1]["starting_nav_inr"] == 1_010_000.0
    assert annual[1]["ending_nav_inr"] == 1_020_100.0
    assert annual[1]["partial"] is True
    assert all(isfinite(row["net_return_pct"]) for row in annual)
    product = 1.0
    for row in monthly:
        product *= 1 + row["net_return_pct"] / 100
    assert abs(1_000_000.0 * product - 1_020_100.0) < 1e-6
