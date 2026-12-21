from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal as D
from math import isfinite
from types import SimpleNamespace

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
    securities = {
        "A": ("INE0001A0103", "Name A", "EQ"),
        "B": ("INE0002A0102", "Name B", "EQ"),
    }
    sectors = {"A": "Sector 1", "B": "Sector 2"}
    industries = {"A": "Industry 1", "B": "Industry 2"}
    execution = type(
        "Execution",
        (),
        {"stress": D("0"), "fills": []},
    )()
    planner = pooled.SelectivePooledPlanner(execution, securities, sectors, industries)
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


def test_mixed_industry_cap_uses_independent_maps() -> None:
    securities = {
        "A": ("INE0001A0103", "A", "EQ"),
        "B": ("INE0002A0102", "B", "EQ"),
        "C": ("INE0003A0101", "C", "EQ"),
    }
    sectors = {"A": "Sector 1", "B": "Sector 2", "C": "Sector 3"}
    industries = {
        "A": "Shared industry",
        "B": "Shared industry",
        "C": "Shared industry",
    }
    execution = type("Execution", (), {"stress": D("0"), "fills": []})()
    planner = pooled.SelectivePooledPlanner(execution, securities, sectors, industries)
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


def test_three_different_industries_in_one_sector_hit_sector_cap() -> None:
    securities = {
        "A": ("INE0001A0103", "A", "EQ"),
        "B": ("INE0002A0102", "B", "EQ"),
        "C": ("INE0003A0101", "C", "EQ"),
    }
    sectors = {"A": "Shared sector", "B": "Shared sector", "C": "Shared sector"}
    industries = {"A": "Industry 1", "B": "Industry 2", "C": "Industry 3"}
    execution = type("Execution", (), {"stress": D("0"), "fills": []})()
    planner = pooled.SelectivePooledPlanner(execution, securities, sectors, industries)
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
    assert set(buys) == {"A", "B", "C"}
    assert buys["A"][0] == buys["B"][0] == 970
    assert 0 < buys["C"][0] < 970
    assert sum(qty * limit for qty, limit in buys.values()) <= 250_000
    assert planner.logs["2025-01-01"]["targets"]["C"]["reason"] == "SECTOR_CAP"


def test_two_securities_sharing_issuer_code_aggregate_ceiling() -> None:
    securities = {
        "A": ("INE1234A0100", "A", "EQ"),
        "B": ("INE1234B0109", "B", "EQ"),
    }
    sectors = {"A": "Sector A", "B": "Sector B"}
    industries = {"A": "Industry A", "B": "Industry B"}
    execution = type("Execution", (), {"stress": D("0"), "fills": []})()
    planner = pooled.SelectivePooledPlanner(execution, securities, sectors, industries)
    planner.mark_review(date(2025, 1, 1))
    _, buys = planner.plan(
        {},
        1_000_000.0,
        {"A": 0.10, "B": 0.10},
        {"A": 100.0, "B": 100.0},
        1_000_000.0,
        0.0,
        reserve_by_rank=True,
        whole_shares=True,
    )
    assert list(buys) == ["A"]
    assert buys["A"] == (970, 103.0)
    assert planner.logs["2025-01-01"]["targets"]["B"]["reason"] == "ISSUER_CAP"
    assert sum(qty * limit for qty, limit in buys.values()) <= 100_000


def test_missing_or_unverified_identity_and_classification_fail_closed() -> None:
    securities = {
        "A": ("INE1234A0100", "A", "EQ"),
        "B": ("INE1234B0109", "B", "EQ"),
    }
    execution = type("Execution", (), {"stress": D("0"), "fills": []})()
    planner = pooled.SelectivePooledPlanner(
        execution, securities, {"A": "S", "B": "S"}, {"A": "I", "B": "I"}
    )
    planner.mark_review(date(2025, 1, 1))
    with pytest.raises(ValueError, match="missing or unverified security identity"):
        planner.plan(
            {},
            1_000_000.0,
            {"A": 0.10, "C": 0.10},
            {"A": 100.0, "C": 100.0},
            1_000_000.0,
            0.0,
            reserve_by_rank=True,
            whole_shares=True,
        )
    with pytest.raises(ValueError, match="missing sector classification"):
        missing_sector = pooled.SelectivePooledPlanner(
            execution, securities, {"B": "S"}, {"A": "I", "B": "I"}
        )
        missing_sector.mark_review(date(2025, 1, 1))
        missing_sector.plan(
            {},
            1_000_000.0,
            {"A": 0.10},
            {"A": 100.0},
            1_000_000.0,
            0.0,
            reserve_by_rank=True,
            whole_shares=True,
        )


def test_planner_preserves_two_percent_no_trade_band() -> None:
    securities = {"A": ("INE0001A0103", "A", "EQ")}
    sectors = {"A": "Sector A"}
    industries = {"A": "Industry A"}
    execution = type("Execution", (), {"stress": D("0"), "fills": []})()
    planner = pooled.SelectivePooledPlanner(execution, securities, sectors, industries)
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


def test_issuer_code_validation_and_missing_identity_fail_closed() -> None:
    assert pooled.issuer_code("INE1234A0100") == "1234"
    assert pooled.issuer_code("IN91234A0108") == "1234"
    for bad in ("INE1234A010", "XX1234A0101", "INE1234A0100X", None, 123, " ISA "):
        with pytest.raises(ValueError, match="missing or unverified security ISIN"):
            pooled.issuer_code(bad)
    securities = {
        "A": "INE1234A0100",
        "B": ("INE1234B0109", "B", "EQ"),
        "C": ("BAD", "C", "EQ"),
    }
    assert pooled.security_isin(securities, "A") == "INE1234A0100"
    assert pooled.security_isin(securities, "B") == "INE1234B0109"
    with pytest.raises(ValueError, match="missing or unverified security identity"):
        pooled.security_isin(securities, "C")
    with pytest.raises(ValueError, match="missing or unverified security identity"):
        pooled.security_isin(securities, "MISSING")
    assert pooled.classification_label({"A": " Sector One "}, "A", "sector") == (
        "Sector One"
    )
    with pytest.raises(ValueError, match="missing industry classification"):
        pooled.classification_label({"A": "   "}, "A", "industry")


def test_held_issuer_exposure_blocks_reservations_and_keeps_separate_quantities() -> (
    None
):
    securities = {
        "A": ("INE1234A0100", "A", "EQ"),
        "B": ("INE1234B0109", "B", "EQ"),
    }
    sectors = {"A": "Sector A", "B": "Sector B"}
    industries = {"A": "Industry A", "B": "Industry B"}
    execution = type("Execution", (), {"stress": D("0"), "fills": []})()
    planner = pooled.SelectivePooledPlanner(execution, securities, sectors, industries)
    planner.mark_review(date(2025, 1, 1))
    sells, buys = planner.plan(
        {"A": 400, "B": 600},
        500_000.0,
        {"A": 0.10, "B": 0.10},
        {"A": 100.0, "B": 100.0},
        1_000_000.0,
        0.0,
        reserve_by_rank=True,
        whole_shares=True,
    )
    # 100,000 of issuer exposure is already held; no additional reservation fits.
    assert sells == {} and buys == {}
    assert planner.logs["2025-01-01"]["targets"]["A"]["reason"] == "ISSUER_CAP"
    assert planner.logs["2025-01-01"]["targets"]["B"]["reason"] == "ISSUER_CAP"
    assert planner.logs["2025-01-01"]["targets"]["A"]["issuer"] == "1234"
    assert planner.logs["2025-01-01"]["targets"]["B"]["issuer"] == "1234"
    planner.mark_review(date(2025, 1, 2))
    sells, buys = planner.plan(
        {"A": 400, "B": 600},
        700_000.0,
        {},
        {"A": 100.0, "B": 100.0},
        1_000_000.0,
        0.0,
        reserve_by_rank=True,
        whole_shares=True,
    )
    assert sells == {"A": 400, "B": 600}
    assert buys == {}


def test_first_open_attribution_reconciles_reservations_to_cash() -> None:
    d1, d2 = date(2025, 1, 1), date(2025, 1, 2)
    securities = {
        "A": ("INE0001A0103", "A", "EQ"),
        "B": ("INE0002A0102", "B", "EQ"),
    }
    sectors = {"A": "Sector 1", "B": "Sector 2"}
    industries = {"A": "Industry 1", "B": "Industry 2"}
    execution = type("Execution", (), {"stress": D("0"), "fills": []})()
    planner = pooled.SelectivePooledPlanner(execution, securities, sectors, industries)
    planner.mark_review(d1)
    _, buys = planner.plan(
        {},
        1_000_000.0,
        {"A": 0.10, "B": 0.10},
        {"A": 100.0, "B": 100.0},
        1_000_000.0,
        0.0,
        reserve_by_rank=True,
        whole_shares=True,
    )
    assert buys == {"A": (970, 103.0), "B": (970, 103.0)}
    fills = [
        (d2, "OPEN", "A", "BUY", 600, 101.0, 120.0, "0"),
        (d2, "OPEN", "B", "BUY", 300, 101.0, 60.0, "0"),
    ]
    data = {
        symbol: SimpleNamespace(
            bars=[
                SimpleNamespace(session=d1, open=100.0, close=100.0),
                SimpleNamespace(session=d2, open=101.0, close=102.0),
            ],
            date_to_idx={d1: 0, d2: 1},
        )
        for symbol in ("A", "B")
    }
    attribution = pooled.first_open_capital_attribution(
        [d1, d2], [1_000_000.0, 1_090_000.0], fills, planner.logs, data
    )
    assert attribution is not None
    assert attribution["starting_equity_inr"] == 1_000_000.0
    assert attribution["invested_at_open_inr"] == 90_900.0
    assert attribution["fees_inr"] == 180.0
    assert attribution["idle_cash_after_open_inr"] == 908_920.0
    components = attribution["components_inr"]
    assert components["strategy_weight_shortfall_inr"] == 800_000.0
    assert components["whole_share_rounding_inr"] == 0.0
    assert components["review_close_to_open_price_move_inr"] == -2_000.0
    assert components["pooled_cap_clipping_inr"] == 6_060.0
    assert components["cash_reservation_clipping_inr"] == 0.0
    assert components["unfilled_reservation_or_execution_inr"] == 105_040.0
    assert components["fees_inr"] == -180.0
    assert abs(sum(components.values()) - 908_920.0) < 1e-6
    assert attribution["strategy_weight_shortfall_detail"] == (
        "insufficient_eligible_names"
    )
    assert attribution["per_symbol"]["A"]["filled_shares"] == 600
    assert attribution["per_symbol"]["B"]["filled_shares"] == 300
    with pytest.raises(ValueError, match="fills outside reviewed targets"):
        pooled.first_open_capital_attribution(
            [d1, d2],
            [1_000_000.0, 1_090_000.0],
            [*fills, (d2, "OPEN", "C", "BUY", 1, 101.0, 1.0, "0")],
            planner.logs,
            data,
        )


def test_pooled_fill_validation_rejects_off_session_or_action_fills() -> None:
    d1, d2 = date(2025, 1, 1), date(2025, 1, 2)
    series = SimpleNamespace(
        bars=[
            SimpleNamespace(session=d1, open=100.0, high=102.0, low=99.0, close=101.0),
            SimpleNamespace(session=d2, open=101.0, high=103.0, low=100.0, close=102.0),
        ],
        date_to_idx={d1: 0, d2: 1},
    )
    panel = ({"A": series}, None, None, None, [d1, d2])
    good = [(d2, "OPEN", "A", "BUY", 10, 101.0, 1.0, "0")]
    pooled.verify_pooled_fills(panel, good, {}, {}, {})
    with pytest.raises(ValueError, match="inconsistent with raw session"):
        pooled.verify_pooled_fills(
            panel, [(d2, "OPEN", "A", "BUY", 10, 101.5, 1.0, "0")], {}, {}, {}
        )
    with pytest.raises(ValueError, match="inconsistent with raw session"):
        pooled.verify_pooled_fills(panel, good, {d2: {"A": 2}}, {}, {})
    with pytest.raises(ValueError, match="lacks raw session bar"):
        pooled.verify_pooled_fills(
            panel,
            [(date(2025, 1, 3), "OPEN", "A", "BUY", 10, 101.0, 1.0, "0")],
            {},
            {},
            {},
        )


def test_turnover_fee_audit_classifies_selection_and_rebalancing() -> None:
    d1, d2, d3 = date(2025, 1, 1), date(2025, 1, 2), date(2025, 1, 3)
    fills = [
        (d1, "OPEN", "A", "BUY", 10, 100.0, 5.0, "0"),
        (d2, "OPEN", "A", "BUY", 5, 110.0, 3.0, "0"),
        (d2, "OPEN", "A", "SELL", 5, 112.0, 3.0, "0"),
        (d3, "OPEN", "A", "SELL", 10, 120.0, 4.0, "0"),
    ]
    audit = pooled.turnover_fee_audit([d1, d2, d3], [1_000_000.0] * 4, fills)
    assert audit["fills"] == 4
    assert audit["days_with_fills"] == 3
    assert audit["gross_turnover_inr"] == 3_310.0
    assert audit["fees_inr"] == 15.0
    assert audit["selection_entry_exit"]["fills"] == 2
    assert audit["selection_entry_exit"]["turnover_inr"] == 2_200.0
    assert audit["selection_entry_exit"]["fees_inr"] == 9.0
    assert audit["rebalancing_add_trim"]["fills"] == 2
    assert audit["rebalancing_add_trim"]["turnover_inr"] == 1_110.0
    assert audit["rebalancing_add_trim"]["fees_inr"] == 6.0
    assert audit["by_kind"]["selection_entry_exit:entry"]["fills"] == 1
    assert audit["by_kind"]["selection_entry_exit:exit"]["fills"] == 1
    assert audit["by_kind"]["rebalancing_add_trim:add"]["fills"] == 1
    assert audit["by_kind"]["rebalancing_add_trim:trim"]["fills"] == 1


def test_gap_marked_holding_counts_toward_issuer_cap() -> None:
    day = date(2025, 1, 1)
    securities = {
        "A": ("INE1234A0100", "A", "EQ"),
        "B": ("INE1234B0109", "B", "EQ"),
    }
    sectors = {"A": "Sector A", "B": "Sector B"}
    industries = {"A": "Industry A", "B": "Industry B"}
    execution = type("Execution", (), {"stress": D("0"), "fills": []})()
    planner = pooled.SelectivePooledPlanner(
        execution,
        securities,
        sectors,
        industries,
        held_mark=lambda _day, symbol: 100.0 if symbol == "A" else 0.0,
    )
    planner.mark_review(day, {"A": 1000})
    # A is held but lacks a current-session bar/quote (only its gap mark exists).
    sells, buys = planner.plan(
        {},
        900_000.0,
        {"B": 0.10},
        {"B": 100.0},
        1_000_000.0,
        0.0,
        reserve_by_rank=True,
        whole_shares=True,
    )
    assert sells == {} and buys == {}
    row = planner.logs["2025-01-01"]["targets"]["B"]
    assert row["reason"] == "ISSUER_CAP"
    assert row["issuer_room_inr"] == 0.0

    no_mark = pooled.SelectivePooledPlanner(execution, securities, sectors, industries)
    no_mark.mark_review(day, {"A": 1000})
    with pytest.raises(ValueError, match="lacks mark for held security"):
        no_mark.plan(
            {},
            900_000.0,
            {"B": 0.10},
            {"B": 100.0},
            1_000_000.0,
            0.0,
            reserve_by_rank=True,
            whole_shares=True,
        )
