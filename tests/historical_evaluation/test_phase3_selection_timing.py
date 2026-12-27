from __future__ import annotations

import json
import tempfile
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest

from swing_trading_ai_assistant.historical_evaluation import (
    research_profiles as profiles,
)

profiles._ensure_repo_imports()

import delivery_costs  # noqa: E402
import phase3_backtest as backtest  # noqa: E402
import phase3_selection_report as report  # noqa: E402
import phase3_selection_timing as phase3  # noqa: E402
import precommitted  # noqa: E402
import research_gates_v2 as gates_v2  # noqa: E402
import rotation  # noqa: E402
import rotation_allocations as allocation  # noqa: E402
import run_phase3_selection_timing as runner  # noqa: E402
import stock_selection_research as selection_research  # noqa: E402
import study  # noqa: E402


def _days(count: int) -> list[date]:
    return [date(2025, 1, 1) + timedelta(days=i) for i in range(count)]


def _context(
    opens: dict[str, list[float | None]],
    closes: dict[str, list[float | None]] | None = None,
    *,
    actions: dict[date, dict[str, float]] | None = None,
    locks: dict[date, set[str]] | None = None,
    blocked: dict[date, set[str]] | None = None,
    announced: dict[date, set[str]] | None = None,
    prior: float = 1e12,
):
    days = _days(len(next(iter(opens.values()))))
    data = {}
    for symbol, values in opens.items():
        close_values = closes[symbol] if closes and symbol in closes else list(values)
        bars = []
        for day, open_value, close_value in zip(
            days, values, close_values, strict=True
        ):
            bars.append(
                SimpleNamespace(open=open_value, close=close_value, session=day)
            )
        data[symbol] = SimpleNamespace(
            date_to_idx={day: i for i, day in enumerate(days)}, bars=bars
        )
    panel = (data, {}, {}, None, days)
    regimes = dict.fromkeys(days, ("rally", 0, 0, 0.0))
    return SimpleNamespace(
        days=days,
        panel=panel,
        features=panel,
        actions=actions or {},
        locks=locks or {},
        blocked=blocked or {},
        announced=announced or {},
        regimes=regimes,
        prior_reference=lambda symbol, day: prior,
    )


def _event(day, sleeve, held, shortlist, requested, reserved):
    return {
        "review": day,
        "sleeve": str(sleeve),
        "held": frozenset(held),
        "shortlist": tuple(shortlist),
        "requested": dict(requested),
        "reserved": dict(reserved),
    }


def _fill(day, sleeve, symbol, qty, price, fee=0.0, side="BUY"):
    return (day, "OPEN", symbol, side, qty, price, fee, str(sleeve))


def _replay(events, fills, days):
    return SimpleNamespace(
        selection_events=list(events),
        fills=list(fills),
        days=list(days),
        curve=[1_000_000.0] * (len(days) + 1),
    )


def test_normalized_forward_outcome_handles_winner_above_limit_and_censoring():
    days = _days(26)
    opens = {
        "GOOD": [100.0] * 26,
        "GAP": [100.0] * 26,
        "ACTION": [100.0] * 26,
        "MISSING": [100.0] * 26,
    }
    # Decision close is 100; day1 open 100. Exit day21 open 120.
    opens["GOOD"][21] = 120.0
    opens["GAP"][1] = 104.0  # above 3% tick limit over decision close 100
    opens["GAP"][21] = 120.0
    opens["ACTION"][21] = 120.0
    opens["MISSING"][21] = None
    opens["MISSING"][1] = 100.0
    context = _context(
        opens,
        closes={symbol: [100.0] * 26 for symbol in opens},
        actions={days[5]: {"ACTION": 2.0}},
    )
    index = phase3.day_index(context)
    stress = Decimal(0)
    good = phase3.normalized_forward_outcome(
        context, index, "GOOD", days[0], 20, stress
    )
    assert good["status"] == "observed"
    assert good["net_return_pct"] > 0
    assert good["above_limit"] is False
    gap = phase3.normalized_forward_outcome(context, index, "GAP", days[0], 20, stress)
    assert gap["status"] == "observed"
    assert gap["above_limit"] is True
    assert gap["net_return_pct"] > 0
    action = phase3.normalized_forward_outcome(
        context, index, "ACTION", days[0], 20, stress
    )
    assert action["status"] == "censored"
    assert action["reason"] == "action_in_window"
    assert action["net_return_pct"] is None
    missing = phase3.normalized_forward_outcome(
        context, index, "MISSING", days[0], 20, stress
    )
    assert missing["status"] == "censored"
    assert missing["reason"] == "missing_exit_open"


def test_order_census_disjoint_fill_states_shortfall_and_shares():
    days = _days(5)
    context = _context(
        {
            "A": [100.0] * 5,
            "B": [100.0] * 5,
            "C": [100.0] * 5,
            "D": [100.0] * 5,
            "E": [100.0, 100.0, 100.0, 104.0, 100.0],
            "F": [100.0] * 5,
        }
    )
    events = [
        _event(
            days[0],
            0,
            ["A"],
            ["A", "B", "C"],
            {"A": 10, "B": 20, "C": 5},
            {"A": 10, "B": 10},
        ),
        _event(days[1], 5, [], ["D"], {"D": 10}, {}),
        _event(days[2], 10, [], ["E"], {"E": 5}, {"E": 5}),
        _event(days[4], 15, [], ["F"], {"F": 3}, {"F": 3}),
    ]
    fills = [
        _fill(days[1], 0, "A", 10, 100.0, 1.0),
        _fill(days[1], 0, "B", 10, 100.0, 1.0),
        _fill(days[2], 5, "B", 2, 100.0, 0.0, side="SELL"),
    ]
    replay = _replay(events, fills, days)
    census = phase3.order_census(context, replay, 25)
    summary = census["summary"]
    assert summary["requested_orders"] == 6
    assert summary["censored_end_of_sample_orders"] == 1
    assert summary["active_requested_orders"] == 5
    assert summary["fill_states"] == {
        "filled_full": 2,
        "partial_filled": 0,
        "reserved_unfilled": 1,
        "unfunded": 2,
    }
    assert sum(summary["fill_states"].values()) == summary["active_requested_orders"]
    assert summary["shortfall_states"] == {
        "fully_reserved": 3,
        "partially_reserved": 1,
        "unfunded": 2,
    }
    assert summary["active_shortfall_states"] == {
        "fully_reserved": 2,
        "partially_reserved": 1,
        "unfunded": 2,
    }
    assert summary["requested_gt_reserved_orders"] == 3
    assert summary["active_requested_gt_reserved_orders"] == 3
    assert summary["reserved_unfilled_reasons"] == {"above_limit": 1}
    addition_group = summary["by_kind"]["addition"]
    assert addition_group["requested_orders"] == 1
    assert addition_group["shortfall_states"] == {
        "fully_reserved": 1,
        "partially_reserved": 0,
        "unfunded": 0,
    }
    assert addition_group["requested_gt_reserved_orders"] == 0
    assert summary["by_year"]["2025"]["requested_orders"] == 6
    assert summary["shares"] == {
        "requested": 53,
        "reserved": 28,
        "filled": 20,
        "unfilled": 33,
        "clipped_before_reservation": 25,
    }
    assert summary["by_kind"]["addition"]["requested_orders"] == 1
    assert summary["by_kind"]["new_entry"]["requested_orders"] == 5
    rows = {r["symbol"] + r["day"]: r for r in census["rows"]}
    assert rows["A2025-01-01"]["fill_state"] == "filled_full"
    assert rows["A2025-01-01"]["kind"] == "addition"
    assert rows["B2025-01-01"]["shortfall_state"] == "partially_reserved"
    assert rows["C2025-01-01"]["fill_state"] == "unfunded"
    assert rows["E2025-01-03"]["reason"] == "above_limit"
    assert rows["F2025-01-05"]["fill_state"] == "censored_end_of_sample"


def test_unfilled_reason_priority_and_liquidity_capacity():
    days = _days(4)
    opens_all = {"A": [100.0] * 4, "B": [100.0] * 4, "C": [100.0] * 4, "D": [100.0] * 4}
    context = _context(
        opens_all,
        closes={symbol: [100.0] * 4 for symbol in opens_all},
        locks={days[1]: {"A"}},
    )
    # B has missing next open; C has tiny prior reference so capacity rounds to zero.
    context.panel[0]["B"].bars[1].open = None
    context.prior_reference = lambda symbol, day: 1.0 if symbol == "C" else 1e12
    assert phase3.unfilled_reason(context, days[0], "A", 100.0) == "vetoed"
    assert phase3.unfilled_reason(context, days[0], "B", 100.0) == "missing_open"
    assert phase3.unfilled_reason(context, days[0], "C", 100.0) == "liquidity_capacity"
    assert phase3.unfilled_reason(context, days[0], "D", 99.0) == "above_limit"
    assert phase3.unfilled_reason(context, days[0], "D", 100.0) == "other_unfilled"


def test_missed_winners_separates_missed_partial_no_order_and_selection_alternative():
    days = _days(26)
    opens = {
        "A": [100.0] * 26,  # missed new entry, positive to day21
        "B": [100.0] * 26,  # partial new entry, positive
        "C": [100.0] * 26,  # no-order candidate, positive
        "D": [100.0] * 26,  # missed addition, positive
        "N": [100.0] * 26,  # next-10 selection alternative, positive
        "L": [100.0] * 26,  # missed new entry but lock censors outcome
    }
    opens["A"][21] = 120.0
    opens["B"][21] = 118.0
    opens["C"][21] = 115.0
    opens["D"][21] = 130.0
    opens["N"][21] = 122.0
    opens["L"][21] = 140.0
    context = _context(
        opens,
        closes={symbol: [100.0] * 26 for symbol in opens},
        locks={days[10]: {"L"}},
    )
    events = [
        _event(
            days[0],
            0,
            ["D"],
            ["A", "B", "C", "D", "L"],
            {"A": 10, "B": 10, "D": 10, "L": 10},
            {"A": 0, "B": 5, "D": 0, "L": 0},
        )
    ]
    fills = [_fill(days[1], 0, "B", 5, 100.0, 1.0)]
    replay = _replay(events, fills, days)
    census = phase3.order_census(context, replay, 25)
    missed = phase3.build_missed_winners(
        context, phase3.day_index(context), census, replay, 25
    )
    summary = missed["summary"]
    assert summary["missed_order"]["20"]["rows"] == 3
    assert summary["missed_order"]["20"]["observed"] == 2
    assert summary["missed_order"]["20"]["winners"] == 2  # A and D; L censored
    assert summary["missed_order"]["20"]["censored"] == 1
    assert summary["partial"]["20"]["rows"] == 1
    assert summary["partial"]["20"]["winners"] == 1
    assert summary["no_order"]["20"]["rows"] == 1
    assert summary["no_order"]["20"]["winners"] == 1
    assert summary["missed_order_by_kind"]["new_entry"]["20"]["winners"] == 1
    assert summary["missed_order_by_kind"]["addition"]["20"]["winners"] == 1
    assert summary["missed_order_by_kind"]["new_entry"]["20"][
        "share_of_active_requested_new_entry_orders_pct"
    ] == pytest.approx(100.0 / 3)
    assert (
        summary["missed_order_by_kind"]["addition"]["20"][
            "share_of_active_requested_new_entry_orders_pct"
        ]
        is None
    )
    assert missed["denominators"]["active_requested_new_entry_orders"] == 3
    assert missed["denominators"]["missed_new_entry_orders"] == 2
    assert missed["denominators"]["partial_new_entry_orders"] == 1
    assert missed["denominators"]["no_order_new_candidates"] == 1
    categories = {(r["category"], r["symbol"]) for r in missed["rows"]}
    assert ("missed_order", "A") in categories
    assert ("partial", "B") in categories
    assert ("no_order", "C") in categories
    assert ("missed_order", "D") in categories
    assert ("missed_order", "L") in categories

    evening_records = [
        {
            "day": str(days[0]),
            "valid": True,
            "next_10_eligible_alternatives": ["N"],
        }
    ]
    selection = phase3.selection_missed_winners(
        context, phase3.day_index(context), evening_records, 25
    )
    assert selection["summary"]["20"]["rows"] == 1
    assert selection["summary"]["20"]["winners"] == 1
    assert selection["summary"]["20"]["distinct_symbols"] == 1
    assert selection["summary"]["20"]["mean_return_pct"] > 0
    assert selection["overlap_with_final10_rows"] == 0
    assert selection["overlap_with_final10_pct"] == 0.0


def test_block_bootstrap_deterministic_bounds_and_sensitivity():
    days = _days(50)
    values = {day: (0.5 if i % 2 == 0 else -0.2) for i, day in enumerate(days)}
    first = phase3.block_bootstrap_mean(days, values)
    second = phase3.block_bootstrap_mean(days, values)
    assert first == second
    assert first["block_sessions"] == 20
    assert first["draws"] == 1000
    assert first["seed"] == 20261226
    assert first["ci95_low"] <= first["mean"] <= first["ci95_high"]
    changed = dict(values)
    changed[days[0]] = 100.0
    third = phase3.block_bootstrap_mean(days, changed)
    assert third["mean"] != first["mean"]
    with pytest.raises(ValueError):
        phase3.block_bootstrap_mean(days, values, draws=0)


def test_delayed_entry_confirmation_rules_are_causal_and_fail_closed():
    days = _days(26)
    opens = {
        "A": [100.0] * 26,  # fills after confirmation
        "B": [100.0] * 26,  # no follow-through on T+1
        "C": [100.0] * 26,  # above refreshed limit at T+2
        "D": [100.0] * 26,  # lock on T+2 vetoes
        "E": [100.0] * 26,  # T+2 open missing -> unknown
    }
    closes = {symbol: [100.0] * 26 for symbol in opens}
    closes["A"][1] = 101.0
    opens["A"][2] = 101.0
    closes["B"][1] = 99.0
    closes["C"][1] = 101.0
    opens["C"][2] = 110.0
    closes["D"][1] = 102.0
    opens["D"][2] = 101.0
    closes["E"][1] = 102.0
    opens["E"][2] = None
    for values in opens.values():
        values[22] = 130.0
    context = _context(opens, closes, locks={days[2]: {"D"}})
    index = phase3.day_index(context)
    stress = Decimal(0)
    # T1 timing only: A, B, C, D resolved; E unknown.
    a = phase3.delayed_entry_outcome(
        context, index, days[1], days[0], "A", 10, 20, stress, confirm=False
    )
    b = phase3.delayed_entry_outcome(
        context, index, days[1], days[0], "B", 10, 20, stress, confirm=True
    )
    c = phase3.delayed_entry_outcome(
        context, index, days[1], days[0], "C", 10, 20, stress, confirm=False
    )
    d = phase3.delayed_entry_outcome(
        context, index, days[1], days[0], "D", 10, 20, stress, confirm=False
    )
    e = phase3.delayed_entry_outcome(
        context, index, days[1], days[0], "E", 10, 20, stress, confirm=False
    )
    assert a["status"] == "observed"
    assert a["entry_day"] == days[2]
    assert a["net_return_pct"] > 0
    assert b["status"] == "resolved_nonfill"
    assert b["reason"] == "no_confirmation"
    assert b["net_return_pct"] == 0.0
    assert c["status"] == "resolved_nonfill"
    assert c["reason"] == "missed_above_limit"
    assert d["status"] == "resolved_nonfill"
    assert d["reason"] == "vetoed"
    assert e["status"] == "unknown"
    assert e["reason"] == "missing_entry_open"
    assert e["net_return_pct"] is None
    # Causal check: changing T+3+ prices cannot change T+1/T+2 entry rule status.
    original_context = _context(
        {k: list(v) for k, v in opens.items()},
        {k: list(v) for k, v in closes.items()},
        locks={days[2]: {"D"}},
    )
    for symbol in original_context.panel[0].values():
        for bar in symbol.bars[3:]:
            bar.open = 50.0 if bar.open is not None else None
            bar.close = 50.0 if bar.close is not None else None
    changed_index = phase3.day_index(original_context)
    c_again = phase3.delayed_entry_outcome(
        original_context,
        changed_index,
        days[1],
        days[0],
        "C",
        10,
        20,
        stress,
        confirm=False,
    )
    assert c_again["status"] == "resolved_nonfill"
    assert c_again["reason"] == "missed_above_limit"
    a_changed = phase3.delayed_entry_outcome(
        original_context,
        changed_index,
        days[1],
        days[0],
        "A",
        10,
        20,
        stress,
        confirm=False,
    )
    assert a_changed["status"] == "observed"
    assert a_changed["entry_open"] == 101.0


def test_entry_timing_summary_counts_arms_additions_and_horizons():
    days = _days(26)
    opens = {
        "A": [100.0] * 26,
        "B": [100.0] * 26,
        "H": [100.0] * 26,
    }
    closes = {symbol: [100.0] * 26 for symbol in opens}
    # A confirms and rises; B fails confirmation but rises on T+2.
    closes["A"][1] = 101.0
    opens["A"][2] = 101.0
    closes["B"][1] = 99.0
    opens["B"][2] = 98.0
    for symbol, values in opens.items():
        for i in range(3, 26):
            values[i] = 100.0 + (i - 2)
            closes[symbol][i] = 100.0 + (i - 2)
    context = _context(opens, closes)
    events = [
        _event(
            days[0],
            0,
            ["H"],
            ["A", "B", "H"],
            {"A": 10, "B": 10, "H": 10},
            {"A": 10, "B": 10, "H": 10},
        )
    ]
    fills = [
        _fill(days[1], 0, "A", 10, 100.0, 1.0),
        _fill(days[1], 0, "B", 10, 100.0, 1.0),
        _fill(days[1], 0, "H", 10, 100.0, 1.0),
    ]
    replay = _replay(events, fills, days)
    result = phase3.entry_timing(context, phase3.day_index(context), replay, 25)
    assert result["counts"]["baseline_buy_fills"] == 3
    assert result["counts"]["baseline_new_entry_fills"] == 2
    assert result["counts"]["baseline_additions_excluded"] == 1
    h20 = result["summary"]["20"]
    assert {"T1", "C1"} <= set(h20)
    for arm in ("T1", "C1"):
        data = h20[arm]["equal"]
        assert data["opportunities"] == 2
        assert data["arm"]["all_opportunity"]["rows"] == 2
    assert h20["T1"]["equal"]["arm"]["all_opportunity"]["mean_delta_pp"] is not None
    assert h20["C1"]["equal"]["arm"]["all_opportunity"]["rows"] == 2
    # C1 has one no-confirmation non-fill (B) and one observed fill (A).
    assert h20["C1"]["equal"]["arm"]["filled"]["rows"] == 1
    assert h20["C1"]["equal"]["arm"]["resolved_nonfill_counts"] == {
        "no_confirmation": 1
    }
    screen = phase3.timing_screen({"25": result, "50": result})
    assert set(screen) == {"T1", "C1"}
    for arm_name in ("T1", "C1"):
        assert screen[arm_name]["promotion"].startswith("none")
        assert screen[arm_name]["disposition"] in {
            "eligible_for_separate_validation",
            "rejected_for_this_milestone",
        }
        assert screen[arm_name]["passed"] == (
            screen[arm_name]["count_ok"]
            and screen[arm_name]["screen_25bps"]
            and screen[arm_name]["directional_50bps"]
            and screen[arm_name]["paired_fill_no_material_regression"]
        )
    # Common-calendar exit is present for all horizons and arms.
    assert "common" in result["summary"]["5"]["T1"]
    assert "common" in result["summary"]["5"]["C1"]
    assert "bootstrap" in result["summary"]["20"]["T1"]["equal"]["arm"]


def test_selection_evidence_extracts_carried_controls_and_rejects_bad_schema():
    artifact = {
        "schema": "selective-stock-selection-research@v1",
        "status": "EXPLORATORY_RECONSTRUCTED_HISTORY",
        "window": ["2015-01-01", "2026-12-14"],
        "panel": "corrected_nifty500",
        "result": {
            "panel_kind": "corrected",
            "universe": "NIFTY_500",
            "sessions": 2961,
            "baseline_parity": {"25": {"passed": True}, "50": {"passed": True}},
            "baseline_replay_metrics": {
                "25": {
                    "net_cagr_pct": 14.8,
                    "win_rate_pct": 46.6,
                    "max_drawdown_pct": 26.1,
                },
                "50": {
                    "net_cagr_pct": 12.4,
                    "win_rate_pct": 44.7,
                    "max_drawdown_pct": 28.8,
                },
            },
            "phase1": {
                "groups": {
                    "final_shortlist": {"25": {"20": {"mean_return_pct": 1.4}}},
                    "next_10_eligible_alternatives": {
                        "25": {"20": {"mean_return_pct": 1.3}}
                    },
                },
                "matched_industry_liquidity": {
                    "25": {"20": {"mean_final_minus_next_pp": -0.48}}
                },
            },
            "portfolio_experiments": {
                "E1_trend_gate_removed": {
                    "accounts": {
                        "25": {
                            "original": {},
                            "signal_only": {},
                            "signal_plus_sizing": {},
                        }
                    },
                    "deltas": {"25": {}},
                }
            },
            "filter_discard_audit": {
                "E1_trend_gate_removed": {"25": {"discarded_trips": 203}}
            },
        },
        "metadata": {
            "source_fingerprints": {"a.py": "0" * 64},
            "recorded_partial_source_fingerprints": {"corrected": {"a.py": "0" * 64}},
        },
    }
    selection = phase3.selection_evidence(artifact)
    assert selection["baseline_parity"]["25"]["passed"] is True
    assert (
        selection["matched_final_minus_next"]["25"]["20"]["mean_final_minus_next_pp"]
        == -0.48
    )
    assert (
        selection["arms"]["E1_trend_gate_removed"]["discard_25"]["discarded_trips"]
        == 203
    )
    bad = {**artifact, "schema": "wrong"}
    with pytest.raises(ValueError, match="schema"):
        phase3.selection_evidence(bad)


def test_report_csv_serialization_handles_nested_cells(tmp_path):
    # Explicit nested-cell JSON serialization contract used by the report writer.
    assert report._csv_value({"b": 1, "a": 2}) == '{"a":2,"b":1}'
    rows = [{"day": "2025-01-01", "detail": {"x": 1}, "value": 1.5}]
    path = tmp_path / "rows.csv"
    report.write_csv(path, rows)
    text = path.read_text()
    assert '"{""x"":1}"' in text
    assert text.endswith("\n")


def test_unfilled_csv_groups_use_group_totals_and_monthly_reconciliation():
    days = _days(5)
    context = _context(
        {
            "A": [100.0] * 5,
            "B": [100.0] * 5,
            "C": [100.0] * 5,
            "D": [100.0] * 5,
            "E": [100.0, 100.0, 100.0, 104.0, 100.0],
            "F": [100.0] * 5,
        }
    )
    events = [
        _event(
            days[0],
            0,
            ["A"],
            ["A", "B", "C"],
            {"A": 10, "B": 20, "C": 5},
            {"A": 10, "B": 10},
        ),
        _event(days[1], 5, [], ["D"], {"D": 10}, {}),
        _event(days[2], 10, [], ["E"], {"E": 5}, {"E": 5}),
        _event(days[4], 15, [], ["F"], {"F": 3}, {"F": 3}),
    ]
    fills = [
        _fill(days[1], 0, "A", 10, 100.0, 1.0),
        _fill(days[1], 0, "B", 10, 100.0, 1.0),
    ]
    replay = _replay(events, fills, days)
    census = phase3.order_census(context, replay, 25)
    summary = census["summary"]
    rows = report.unfilled_csv_rows({"unfilled_orders": {"25": summary, "50": summary}})
    addition = next(
        row
        for row in rows
        if row["cost_bps"] == 25
        and row["dimension"] == "by_kind"
        and row["value"] == "addition"
    )
    assert addition["requested_orders"] == 1
    assert addition["fully_reserved"] == 1
    assert addition["partially_reserved"] == 0
    assert addition["unfunded_shortfall"] == 0
    assert addition["requested_gt_reserved"] == 0
    assert addition["reserved_unfilled_reasons"] == {}
    year_row = next(
        row
        for row in rows
        if row["cost_bps"] == 25
        and row["dimension"] == "by_year"
        and row["value"] == "2025"
    )
    assert year_row["requested_orders"] == 6
    assert year_row["censored_end_of_sample_orders"] == 1
    assert year_row["fully_reserved"] == 3
    months = [
        {
            "missed_order_counts": {
                "unfunded_requested_orders": 2,
                "unfilled_reserved_orders": 1,
                "end_of_sample_censored_orders": 1,
                "reservation_clipped_orders": 3,
            }
        }
    ]
    reconciled = phase3.reconcile_monthly_counters(months, summary)
    assert reconciled["passed"] is True
    assert all(reconciled["checks"].values())
    bad_months = [{"missed_order_counts": {"unfunded_requested_orders": 9}}]
    assert phase3.reconcile_monthly_counters(bad_months, summary)["passed"] is False


def test_retained_source_subset_requires_exact_78_modules_and_strict_json(tmp_path):
    current = runner.source_fingerprints()
    expected = {
        name: current[name] for name in runner.selection_cli.expected_source_files()
    }
    assert len(expected) == 78
    runner.validate_retained_source_subset(expected, current)
    one_key = {next(iter(expected)): expected[next(iter(expected))]}
    with pytest.raises(ValueError, match="fingerprint set differs"):
        runner.validate_retained_source_subset(one_key, current)
    nan_file = tmp_path / "nan.json"
    nan_file.write_text('{"x": NaN}\n')
    with pytest.raises(ValueError, match="non-finite JSON"):
        runner.load_json_strict(nan_file)
    overflow_file = tmp_path / "overflow.json"
    overflow_file.write_text('{"x": 1e400}\n')
    with pytest.raises(ValueError, match="non-finite JSON"):
        runner.load_json_strict(overflow_file)
    assert not hasattr(runner, "render")
    with pytest.raises(SystemExit):
        runner.main(["render"])


def test_renderer_rejects_forged_partial_without_writing_and_mixed_blocked_csv():
    research = Path(__file__).resolve().parents[2] / "research" / "rotation_challenger"
    stock_path = research / "stock_selection_research_v1.json"
    rotation_path = research / "selective_rotation_allocations_v1.json"
    stock = json.loads(stock_path.read_text())
    rotation = json.loads(rotation_path.read_text())
    expected = runner.source_fingerprints()
    stock_sha = runner.sha256_file(stock_path)
    forged = {
        "schema": report.PARTIAL_SCHEMA,
        "source_fingerprints": expected,
        "stock_selection_evidence": {
            "file": stock_path.name,
            "sha256": stock_sha,
            "schema": stock["schema"],
        },
        "result": {
            "panel_kind": "corrected",
            "universe": "NIFTY_500",
            "sessions": 2961,
            "context_sha256": "0" * 64,
            "data_content_sha256": "0" * 64,
            "selection_evidence": phase3.selection_evidence(stock),
        },
    }
    with pytest.raises(ValueError, match="context_sha256"):
        report.validate_partial(
            forged,
            stock_selection_artifact=stock,
            rotation_evidence=rotation,
            expected_source_fingerprints=expected,
            stock_selection_evidence_file=stock_path.name,
            stock_selection_evidence_sha256=stock_sha,
        )
    with tempfile.TemporaryDirectory() as directory:
        output = Path(directory) / "out.json"
        with pytest.raises(ValueError, match="context_sha256"):
            report.write_artifacts(
                forged,
                output,
                stock_selection_artifact=stock,
                rotation_evidence=rotation,
                expected_source_fingerprints=expected,
                stock_selection_evidence_file=stock_path.name,
                stock_selection_evidence_sha256=stock_sha,
            )
        assert list(Path(directory).iterdir()) == []
    mixed = {
        "backtest_arms": {
            "baseline": {
                cost: {
                    "metrics": {},
                    "annual_thresholds": {},
                    "bootstrap": {},
                }
                for cost in ("25", "50")
            },
            "arms": {
                "T_EXTENSION_PAUSE": {
                    "block_stats": {"blocked_dates": 1, "blocked_symbol_days": 2},
                    "costs": {
                        "25": {
                            "status": "COMPLETE",
                            "metrics": {},
                            "annual_thresholds": {},
                            "bootstrap": {},
                        },
                        "50": {
                            "status": "BLOCKED",
                            "reason": "UnverifiedMark: gap",
                        },
                    },
                    "summary": {
                        "per_cost": {
                            "25": {
                                "net_cagr_delta_pp": 0.0,
                                "win_rate_delta_pp": 0.0,
                                "drawdown_improvement_pp": 0.0,
                            },
                            "50": {
                                "status": "BLOCKED",
                                "reason": "UnverifiedMark: gap",
                            },
                        },
                        "disposition": "blocked_unverified_marks",
                        "continuation_candidate": False,
                        "failed_gates": ["50:blocked_unverified_mark"],
                    },
                }
            },
        }
    }
    rows = report.backtest_csv_rows(mixed)
    blocked = [row for row in rows if row["arm"] == "T_EXTENSION_PAUSE"]
    assert {row["status"] for row in blocked} == {"COMPLETE", "BLOCKED"}
    assert blocked[0]["cost_bps"] == 25 or blocked[1]["cost_bps"] == 25


def test_delivery_cost_reference_matches_used_stress_definition():
    stress = phase3.COST_STRESS["50"]
    assert stress == Decimal(25) / Decimal(20000)
    assert phase3.COST_STRESS["25"] == Decimal(0)
    assert delivery_costs.buy_total(
        Decimal("100"), 10, stress
    ) > delivery_costs.buy_total(Decimal("100"), 10, Decimal(0))


def test_purchase_pause_blocks_and_merged_entry_blocked():
    days = _days(22)
    base = [100.0] * 22
    opens = {
        "A": list(base),
        "B": list(base),
        "C": list(base),
        "D": list(base),
    }
    closes = {symbol: list(base) for symbol in opens}
    closes["B"][20] = 130.0  # above mean + 2 population std
    closes["C"][20] = 99.0  # at/below SMA20
    context = _context(opens, closes)
    context.orders = {20: {"breadth": {"A": 0.1, "B": 0.1, "C": 0.1, "D": 0.1}}}
    context.blocked = {days[21]: {"X"}}
    index = phase3.day_index(context)
    timing_blocks = backtest.purchase_pause_blocks(context, index, "T_EXTENSION_PAUSE")
    confirmation_blocks = backtest.purchase_pause_blocks(
        context, index, "C_SMA20_CONFIRMATION"
    )
    assert timing_blocks == {days[21]: frozenset({"B"})}
    # D blocks confirmation because close == mean; T timing leaves it unblocked.
    assert confirmation_blocks == {days[21]: frozenset({"A", "C", "D"})}
    merged = backtest.merged_entry_blocked(context, timing_blocks)
    assert merged == {days[21]: {"X", "B"}}
    timing_missing = backtest.pause_decision(
        context, index, "D", days[5], "T_EXTENSION_PAUSE"
    )
    confirm_missing = backtest.pause_decision(
        context, index, "D", days[5], "C_SMA20_CONFIRMATION"
    )
    assert timing_missing["block"] is False
    assert timing_missing["reason"] == "insufficient_history"
    assert confirm_missing["block"] is True
    assert confirm_missing["reason"] == "insufficient_history"
    with pytest.raises(ValueError, match="unsupported"):
        backtest.purchase_pause_blocks(context, index, "UNKNOWN")


def test_gate_summary_requires_both_costs_and_no_material_regression():
    baseline = {
        "25": {
            "net_cagr_pct": 14.8326,
            "win_rate_pct": 46.6914,
            "max_drawdown_pct": 26.1853,
        },
        "50": {
            "net_cagr_pct": 12.4283,
            "win_rate_pct": 44.7094,
            "max_drawdown_pct": 28.7967,
        },
    }
    improved = {
        "25": {"net_cagr_pct": 16.0, "win_rate_pct": 48.0, "max_drawdown_pct": 24.5},
        "50": {"net_cagr_pct": 15.2, "win_rate_pct": 46.0, "max_drawdown_pct": 24.8},
    }
    result = backtest.gate_summary(baseline, improved)
    assert result["continuation_candidate"] is True
    assert result["disposition"] == "continuation_candidate"
    win_only = {
        "25": {"net_cagr_pct": 15.1, "win_rate_pct": 48.0, "max_drawdown_pct": 24.5},
        "50": {"net_cagr_pct": 15.2, "win_rate_pct": 46.0, "max_drawdown_pct": 24.8},
    }
    assert backtest.gate_summary(baseline, win_only)["continuation_candidate"] is True
    regress_win = {
        "25": {"net_cagr_pct": 16.0, "win_rate_pct": 43.0, "max_drawdown_pct": 24.5},
        "50": {"net_cagr_pct": 15.2, "win_rate_pct": 44.0, "max_drawdown_pct": 24.8},
    }
    bad = backtest.gate_summary(baseline, regress_win)
    assert bad["disposition"] == "rejected_for_this_milestone"
    assert "25:win_regressed_1pp" in bad["failed_gates"]
    dd_bad = {
        "25": {"net_cagr_pct": 16.0, "win_rate_pct": 46.8, "max_drawdown_pct": 26.5},
        "50": {"net_cagr_pct": 15.2, "win_rate_pct": 45.0, "max_drawdown_pct": 24.8},
    }
    bad_dd = backtest.gate_summary(baseline, dd_bad)
    assert bad_dd["disposition"] == "rejected_for_this_milestone"
    assert "25:drawdown_above_25pct" in bad_dd["failed_gates"]
    blocked = backtest.gate_summary(
        baseline,
        {
            "50": {
                "net_cagr_pct": 15.2,
                "win_rate_pct": 46.0,
                "max_drawdown_pct": 24.8,
            }
        },
        blocked_reasons={"25": "UnverifiedMark: gap"},
    )
    assert blocked["disposition"] == "blocked_unverified_marks"
    assert blocked["continuation_candidate"] is False
    assert blocked["failed_gates"] == ["25:blocked_unverified_mark"]
    assert blocked["per_cost"]["25"]["status"] == "BLOCKED"
    assert "net_cagr_pct" in blocked["per_cost"]["50"]


def test_gate_summary_v2_retains_beats_baseline_without_weakening_promotion():
    baseline = {
        "25": {
            "net_cagr_pct": 14.8326,
            "win_rate_pct": 46.6914,
            "max_drawdown_pct": 26.1853,
        },
        "50": {
            "net_cagr_pct": 12.4283,
            "win_rate_pct": 44.7094,
            "max_drawdown_pct": 28.7967,
        },
    }
    # RETAIN_TOP20_REPLACEMENT improves CAGR and DD at both costs without a
    # >=1 pp win regression, yet still misses <=25% DD and >=1 pp materiality.
    retain_top20 = {
        "25": {
            "net_cagr_pct": 15.3715,
            "win_rate_pct": 46.2979,
            "max_drawdown_pct": 26.0948,
        },
        "50": {
            "net_cagr_pct": 13.1578,
            "win_rate_pct": 45.1031,
            "max_drawdown_pct": 27.0901,
        },
    }
    # v1 remains unchanged for pinned Phase 3 artifacts.
    assert backtest.gate_summary(baseline, retain_top20)["disposition"] == (
        "rejected_for_this_milestone"
    )
    v2_retain = gates_v2.gate_summary_v2(baseline, retain_top20)
    assert v2_retain["schema"] == "phase3-gate-summary@v2"
    assert v2_retain["disposition"] == "beats_baseline_candidate"
    assert v2_retain["beats_baseline_candidate"] is True
    assert v2_retain["continuation_candidate"] is False
    assert "25:drawdown_above_25pct" in v2_retain["failed_gates"]
    assert "50:cagr_below_15pct" in v2_retain["failed_gates"]
    assert "25:no_material_improvement" in v2_retain["failed_gates"]
    assert v2_retain["promotion"].startswith("none;")

    # Strict absolute-target pass remains continuation_candidate.
    improved = {
        "25": {"net_cagr_pct": 16.0, "win_rate_pct": 48.0, "max_drawdown_pct": 24.5},
        "50": {"net_cagr_pct": 15.2, "win_rate_pct": 46.0, "max_drawdown_pct": 24.8},
    }
    v2_pass = gates_v2.gate_summary_v2(baseline, improved)
    assert v2_pass["disposition"] == "continuation_candidate"
    assert v2_pass["continuation_candidate"] is True
    assert v2_pass["beats_baseline_candidate"] is True

    # Lower CAGR (even with lower DD) stays rejected.
    lower_cagr = {
        "25": {
            "net_cagr_pct": 14.0031,
            "win_rate_pct": 47.5610,
            "max_drawdown_pct": 25.5594,
        },
        "50": {
            "net_cagr_pct": 11.6298,
            "win_rate_pct": 45.1637,
            "max_drawdown_pct": 28.0758,
        },
    }
    v2_lower_cagr = gates_v2.gate_summary_v2(baseline, lower_cagr)
    assert v2_lower_cagr["disposition"] == "rejected_for_this_milestone"
    assert v2_lower_cagr["beats_baseline_candidate"] is False

    # Higher CAGR with worse DD than baseline stays rejected.
    worse_dd = {
        "25": {"net_cagr_pct": 16.0, "win_rate_pct": 46.8, "max_drawdown_pct": 26.5},
        "50": {"net_cagr_pct": 15.2, "win_rate_pct": 45.0, "max_drawdown_pct": 24.8},
    }
    v2_worse_dd = gates_v2.gate_summary_v2(baseline, worse_dd)
    assert v2_worse_dd["disposition"] == "rejected_for_this_milestone"
    assert v2_worse_dd["beats_baseline_candidate"] is False

    # Higher CAGR and lower DD with >=1 pp win regression stays rejected.
    win_reg = {
        "25": {"net_cagr_pct": 15.5, "win_rate_pct": 45.0, "max_drawdown_pct": 25.5},
        "50": {"net_cagr_pct": 13.0, "win_rate_pct": 44.5, "max_drawdown_pct": 27.5},
    }
    v2_win_reg = gates_v2.gate_summary_v2(baseline, win_reg)
    assert v2_win_reg["disposition"] == "rejected_for_this_milestone"
    assert v2_win_reg["beats_baseline_candidate"] is False

    # Blocked cost path remains fail-closed.
    v2_blocked = gates_v2.gate_summary_v2(
        baseline,
        {"50": retain_top20["50"]},
        blocked_reasons={"25": "UnverifiedMark: gap"},
    )
    assert v2_blocked["disposition"] == "blocked_unverified_marks"
    assert v2_blocked["beats_baseline_candidate"] is False
    assert v2_blocked["continuation_candidate"] is False


def test_bootstrap_curve_metrics_deterministic_and_annual_thresholds():
    days = _days(60)
    curve = [1_000_000.0]
    for i in range(len(days)):
        # Deterministic oscillation with mild upward drift.
        step = 0.002 if i % 3 else -0.001
        curve.append(curve[-1] * (1 + step))
    first = backtest.bootstrap_curve_metrics(curve, days, draws=100, block_sessions=10)
    second = backtest.bootstrap_curve_metrics(curve, days, draws=100, block_sessions=10)
    assert first == second
    assert first["draws"] == 100
    assert first["block_sessions"] == 10
    assert first["seed"] == 20261226
    assert first["cagr_pct"]["ci95_low"] <= first["cagr_pct"]["ci95_high"]
    assert (
        first["max_drawdown_pct"]["ci95_low"] <= first["max_drawdown_pct"]["ci95_high"]
    )
    thresholds = backtest.annual_thresholds(
        {"2015": 4.0, "2016": -1.0, "2017": 1.5, "2018": 6.0, "2026": 20.0}
    )
    assert thresholds["complete_year_count"] == 4
    assert thresholds["positive_years"] == 3
    assert thresholds["years_ge_1pct"] == 3
    assert thresholds["years_ge_2pct"] == 2
    assert thresholds["years_ge_5pct"] == 1
    assert thresholds["partial_2026_pct"] == 20.0
    with pytest.raises(ValueError):
        backtest.bootstrap_curve_metrics(curve[:-1], days)


def _valid_isin(seed: int) -> str:
    for serial in range(200):
        for check in "0123456789":
            code = f"INE{seed:04X}{serial:02d}01{check}"
            if len(code) == 12 and allocation.pooled._isin_checksum_valid(code):
                return code
    raise AssertionError("no ISIN")


def _engine_fixture(days_count: int = 30, names_count: int = 6):
    total_days = 340 + days_count
    all_dates = [date(2025, 1, 1) + timedelta(days=i) for i in range(total_days)]
    dates = all_dates[-days_count:]
    names = [f"S{i:02d}" for i in range(names_count)]
    series = {}
    for idx, symbol in enumerate(names):
        base = 100.0 + 10 * idx
        bars = [
            study.w.DailyBar(
                day,
                base + i * 0.12,
                base + 2.0 + i * 0.12,
                base - 1.0 + i * 0.12,
                base + 1.0 + i * 0.12,
                5_000_000 + idx * 1000 + i,
            )
            for i, day in enumerate(all_dates)
        ]
        series[symbol] = study.w.prepare_symbol_series(bars)
    cross = study.w.compute_daily_cross_section(series)
    sectors = {symbol: f"Industry {idx // 2}" for idx, symbol in enumerate(names)}
    membership = SimpleNamespace(snapshot_for=lambda _day: None)
    panel = (series, cross, sectors, membership, dates)
    features = (series, cross, sectors, membership, all_dates)
    orders = {}
    rankings = {}
    offset = total_days - days_count
    for k in range(days_count):
        captured: list[str] = []

        def overlay(model, scores, industries, _day, captured=captured):
            rank = rotation.peer_relative_rank(scores, industries)
            if model == "breadth":
                captured.extend(
                    sorted(rank, key=lambda symbol: (-rank[symbol], symbol))
                )
            return rank

        orders[k] = rotation.targets(
            features, offset + k, raw_series=series, rank_overlay=overlay
        )
        rankings[k] = list(captured)
    indexes = {day: i for i, day in enumerate(dates)}
    regimes = dict.fromkeys(dates, ("sideways", 0, 0, 0.0))
    prior = precommitted.prior_traded_value(series, cross[0])
    symbols = {
        name: (_valid_isin(idx + 1), f"Company {name}", "EQ")
        for idx, name in enumerate(names)
    }
    context = allocation.RotationContext(
        panel_kind="symmetric",
        universe="NIFTY_500",
        panel=panel,
        features=features,
        orders=orders,
        rankings=rankings,
        regimes=regimes,
        indices=indexes,
        days=list(dates),
        sectors=sectors,
        actions={},
        locks={},
        blocked={},
        announced={},
        transfers={},
        bonus={},
        marks=None,
        verified=None,
        security_ids={name: value[0] for name, value in symbols.items()},
        prior_reference=prior,
        cross=cross,
        symmetric_data={"symbols": symbols},
        context_sha256="fixture-selection",
    )
    flags = dict.fromkeys(dates, False)
    context.trigger_flags = {25: flags, 50: flags}
    context.trigger_diagnostics = {25: {}, 50: {}}
    context.daily_reference_curves = {
        25: [1_000_000.0] * (len(dates) + 1),
        50: [1_000_000.0] * (len(dates) + 1),
    }
    return context


def test_pause_portfolio_empty_blocks_matches_frozen_custom_replay_exactly():
    context = _engine_fixture()
    baseline = selection_research.run_custom_portfolio(
        context,
        orders=context.orders,
        rankings=context.rankings,
        cost_bps=25,
        target_scale=1.0,
    )
    empty_blocks = backtest.run_pause_portfolio(context, cost_bps=25, blocks={})
    assert empty_blocks.curve == baseline.curve
    assert empty_blocks.fills == baseline.fills
    assert empty_blocks.review_record == baseline.review_record
    assert empty_blocks.selection_events == baseline.selection_events
    assert empty_blocks.review_targets == baseline.review_targets
    if context.panel_kind == "symmetric":
        base_metrics = selection_research.portfolio_metrics(context, baseline, 25)
        empty_metrics = selection_research.portfolio_metrics(context, empty_blocks, 25)
        assert base_metrics["net_cagr_pct"] == empty_metrics["net_cagr_pct"]
        assert (
            base_metrics["mean_planned_target_exposure_pct"]
            == (empty_metrics["mean_planned_target_exposure_pct"])
        )
        assert base_metrics["nav_sha256"] == empty_metrics["nav_sha256"]
        assert base_metrics["fills_sha256"] == empty_metrics["fills_sha256"]
    # A block on the first executable session pauses a purchase but preserves
    # the engine's exact accounting and returns a complete replay.
    first_day = context.days[1]
    blocked = backtest.run_pause_portfolio(
        context,
        cost_bps=25,
        blocks={first_day: frozenset({"S00", "S01", "S02", "S03", "S04", "S05"})},
    )
    assert len(blocked.curve) == len(context.days) + 1
    assert blocked.curve[-1] > 0
    assert blocked.review_record["reviews"] == baseline.review_record["reviews"]
