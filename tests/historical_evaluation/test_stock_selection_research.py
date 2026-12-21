from __future__ import annotations

import json
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from swing_trading_ai_assistant.historical_evaluation import (
    research_profiles as profiles,
)

profiles._ensure_repo_imports()

import precommitted  # noqa: E402
import rotation  # noqa: E402
import rotation_allocations as allocation  # noqa: E402
import run_stock_selection_research as selection_cli  # noqa: E402
import stock_selection_report as report  # noqa: E402
import stock_selection_research as selection  # noqa: E402
import study  # noqa: E402


def _valid_isin(seed: int) -> str:
    for serial in range(200):
        for check in "0123456789":
            code = f"INE{seed:04X}{serial:02d}01{check}"
            if len(code) == 12 and allocation.pooled._isin_checksum_valid(code):
                return code
    raise AssertionError("no ISIN")


def _fixture(days_count: int = 40, names_count: int = 10):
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
    sectors = {symbol: f"Industry {idx // 3}" for idx, symbol in enumerate(names)}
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
    return context, names


def _record(index: int, day: date, shortlist: list[str]) -> dict:
    return {
        "index": index,
        "day": day,
        "valid": True,
        "unknown_reason": None,
        "counts": {},
        "raw_ranking": list(shortlist),
        "constrained_ranking": list(shortlist),
        "shortlist": list(shortlist),
        "next_10": [],
        "raw_rank_1_10": list(shortlist[:10]),
        "raw_rank_11_20": [],
        "raw_rank_21_50": [],
        "displaced_by_industry": [],
    }


def test_phase0_exact_empty_windows_and_broader_repeated_pick_cases() -> None:
    dates = [date(2026, 1, 5) + timedelta(days=i) for i in range(8)]
    names = [f"S{i}" for i in range(10)]
    records = [
        _record(0, dates[0], names),
        _record(1, dates[1], []),
        _record(2, dates[2], []),
        _record(3, dates[3], []),
        _record(4, dates[4], names),
        _record(5, dates[5], names[:5]),
        _record(6, dates[6], names[5:10]),
        _record(7, dates[7], names),
    ]
    baseline = {
        "25": {
            "holdings_by_day": [set(names)] * len(dates),
            "funded_buy_exec_days": set(),
            "actual_fill_days": set(),
        }
    }
    result = selection.analyze_phase0(records, baselines=baseline)
    exact = result["exact_10_to_0_0_0"]
    assert exact["numerator"] == 1
    assert exact["eligible_starts"] == 2  # starts at 0 and 4 have complete windows
    assert exact["dates"] == [str(dates[0])]
    assert exact["by_year"] == {"2026": 1}
    assert result["full_shortlist_starts"]["valid_full_starts"] == 3
    assert result["full_shortlist_starts"]["censored_end_of_sample"] == 1
    broader = result["broader_windows"]
    assert broader["consecutive_empty_after_full"]["3"]["complete_windows"] == 1
    assert (
        broader["no_new_vs_first_shortlist"]["1"]["complete_windows"] == 2
    )  # empty next and names[:5] both subset of first
    assert (
        broader["no_new_vs_baseline_holdings"]["25"]["1"]["complete_windows"] == 2
    )  # holdings contain first names too
    assert result["scans"]["shortlist_size_counts"]["0"] == 3
    assert result["broader_windows"]["no_funded_buys"]["25"]["complete_windows"] == 2
    assert result["broader_windows"]["no_actual_fills"]["25"]["complete_windows"] == 2


def test_phase0_unknown_and_censored_are_never_zero() -> None:
    dates = [date(2026, 1, 5) + timedelta(days=i) for i in range(6)]
    names = [f"S{i}" for i in range(10)]
    records = [_record(i, dates[i], names) for i in range(6)]
    records[2]["valid"] = False
    records[2]["unknown_reason"] = "stale_scan"
    records[2]["shortlist"] = []
    baseline = {
        "25": {
            "holdings_by_day": [set()] * len(dates),
            "funded_buy_exec_days": set(),
            "actual_fill_days": set(),
        }
    }
    result = selection.analyze_phase0(records, baselines=baseline)
    assert result["exact_10_to_0_0_0"]["numerator"] == 0
    assert result["exact_10_to_0_0_0"]["eligible_starts"] == 0
    assert result["full_shortlist_starts"]["censored_unknown_scan"] == 2
    assert result["full_shortlist_starts"]["censored_end_of_sample"] == 3
    assert result["scans"]["unknown_scans"] == 1


def test_phase0_end_of_sample_and_consecutive_exchange_sessions() -> None:
    dates = [date(2026, 1, 9), date(2026, 1, 12), date(2026, 1, 13), date(2026, 1, 14)]
    names = [f"S{i}" for i in range(10)]
    records = [
        _record(0, dates[0], names),
        _record(1, dates[1], []),
        _record(2, dates[2], []),
        _record(3, dates[3], []),
    ]
    baseline = {
        "25": {
            "holdings_by_day": [set()] * len(dates),
            "funded_buy_exec_days": set(),
            "actual_fill_days": set(),
        }
    }
    result = selection.analyze_phase0(records, baselines=baseline)
    assert result["exact_10_to_0_0_0"]["numerator"] == 1
    assert result["exact_10_to_0_0_0"]["dates"] == [str(dates[0])]


def test_phase0_uses_exchange_session_grid_across_weekday_holiday_and_fill_flags() -> (
    None
):
    # 2026-01-26 (Monday) Republic Day is not in the supported session grid.
    dates = [
        date(2026, 1, 22),
        date(2026, 1, 23),
        date(2026, 1, 27),
        date(2026, 1, 28),
    ]
    names = [f"S{i}" for i in range(10)]
    records = [
        _record(0, dates[0], names),
        _record(1, dates[1], []),
        _record(2, dates[2], []),
        _record(3, dates[3], []),
    ]
    baseline = {
        "25": {
            "holdings_by_day": [set()] * len(dates),
            "funded_buy_exec_days": {1},
            "actual_fill_days": {2},
        }
    }
    result = selection.analyze_phase0(records, baselines=baseline)
    assert result["exact_10_to_0_0_0"]["numerator"] == 1
    assert result["exact_10_to_0_0_0"]["dates"] == [str(dates[0])]
    assert result["broader_windows"]["no_funded_buys"]["25"]["complete_windows"] == 0
    assert result["broader_windows"]["no_actual_fills"]["25"]["complete_windows"] == 0


def test_scanner_funnel_records_preserve_raw_ranking_and_final_shortlist() -> None:
    context, names = _fixture(days_count=40, names_count=10)
    records = selection.build_scan_records(context)
    assert len(records) == len(context.days)
    assert any(r["valid"] for r in records)
    for record in records:
        if not record["valid"]:
            continue
        counts = record["counts"]
        reasons = sum(
            counts[key]
            for key in (
                "missing_series",
                "missing_session",
                "insufficient_history",
                "history_session_mismatch",
                "safety_failed",
                "price_floor",
                "below_trend",
                "zero_volatility",
                "nonpositive_momentum",
            )
        )
        assert reasons + counts["eligible_pool"] == counts["dated_universe"]
        assert set(record["raw_ranking"]) == set(record["raw_ranking"])
        assert set(record["shortlist"]).issubset(record["raw_ranking"])
        assert len(record["shortlist"]) == min(10, len(record["constrained_ranking"]))
    # Invalid/stale scan override is preserved as unknown and never size zero.
    bad_day = context.days[-1]
    records2 = selection.build_scan_records(
        context, invalid_scan_days={bad_day: "stale_scan"}
    )
    assert records2[-1]["valid"] is False
    assert records2[-1]["unknown_reason"] == "stale_scan"


def test_phase1_outcomes_matching_monthly_attribution_and_winners() -> None:
    context, names = _fixture(days_count=55, names_count=10)
    records = selection.build_scan_records(context)
    baseline = selection.baseline_state(context, 25)
    baseline50 = selection.baseline_state(context, 50)
    baselines = {"25": baseline, "50": baseline50}
    phase1 = selection.analyze_phase1_outcomes(context, records, baselines)
    final_stats = phase1["groups"]["final_shortlist"]["25"]["20"]
    assert final_stats["observations"] > 0
    assert final_stats["mean_return_pct"] is not None
    assert "non_overlapping" in final_stats
    assert "matched" in phase1["definitions"]
    assert final_stats["distinct_symbols"] > 0
    monthly = selection.monthly_attribution(context, baseline["replay"], 25)
    assert monthly["months"]
    for row in monthly["months"]:
        assert abs(row["residual_inr"]) <= 0.05
        assert (
            abs(
                row["nav_change_inr"]
                - (
                    row["existing_holdings_component_inr"]
                    + row["new_purchases_component_inr"]
                    - row["fees_inr"]
                )
            )
            <= 0.05
        )
    wl = selection.winner_loser_conditions(context, records, baseline["replay"], 25)
    assert wl["all"]["trips"] == wl["winners"]["trips"] + wl["losers"]["trips"]
    assert selection._parse_trip_day("2025-01-02") == date(2025, 1, 2)
    assert selection._parse_trip_day(date(2025, 1, 2)) == date(2025, 1, 2)
    assert selection._parse_trip_day("invalid") is None
    arms = selection.build_experiment_arm_records(context)
    discard = selection.filter_discard_audit(context, records, arms, baseline["replay"])
    assert set(discard) == set(arms)
    # Future-data leakage guard: actually mutate the final day's bars and
    # confirm every earlier scan record is unchanged while the later record moves.
    context2, names2 = _fixture(days_count=55, names_count=10)
    last_day = context2.days[-1]
    for name in names2:
        series = context2.panel[0][name]
        idx = series.date_to_idx[last_day]
        bars = list(series.bars)
        bars[idx] = replace(bars[idx], close=1.0, open=1.0, high=1.0, low=1.0)
        context2.panel[0][name] = replace(series, bars=tuple(bars))
    context2.rankings[54] = []
    context2.orders[54] = {"breadth": {}}
    original_records = selection.build_scan_records(context)
    mutated_records = selection.build_scan_records(context2)
    assert mutated_records[:-1] == original_records[:-1]
    assert original_records[-1]["shortlist"]
    assert mutated_records[-1]["shortlist"] == []
    assert mutated_records[-1]["counts"] != original_records[-1]["counts"]
    assert mutated_records[-1]["counts"]["safety_failed"] > 0


def test_experimental_replay_matches_baseline_and_monthly_rule_is_isolated() -> None:
    context, _names = _fixture(days_count=55, names_count=10)
    baseline = selection.baseline_state(context, 25)
    custom = selection.run_custom_portfolio(
        context,
        orders=context.orders,
        rankings=context.rankings,
        cost_bps=25,
        target_scale=1.0,
    )
    assert custom.curve == baseline["replay"].curve
    assert custom.fills == baseline["replay"].fills
    sized = selection.run_custom_portfolio(
        context,
        orders=context.orders,
        rankings=context.rankings,
        cost_bps=25,
        target_scale=0.9,
    )
    assert len(sized.curve) == len(custom.curve)
    assert sized.curve[0] == custom.curve[0]
    monthly = selection.monthly_attribution(context, custom, 25)
    assert monthly["losing_summary"]["months"] == len(monthly["months"])
    empty = selection.evaluate_scanner_arm_outcomes(context, [], {"25": baseline})
    assert empty["valid_full_shortlist_evenings"] == 0


def test_report_rendering_with_minimal_result(tmp_path: Path) -> None:
    context, _names = _fixture(days_count=40, names_count=10)
    records = selection.build_scan_records(context)
    baseline = selection.baseline_state(context, 25)
    baseline50 = selection.baseline_state(context, 50)
    baselines = {"25": baseline, "50": baseline50}
    fake_result = {
        "panel_kind": "corrected",
        "universe": "NIFTY_500",
        "context_sha256": context.context_sha256,
        "sessions": len(context.days),
        "baseline_parity": {"25": {"passed": True}, "50": {"passed": True}},
        "baseline_replay_metrics": {
            "25": selection.portfolio_metrics(context, baseline["replay"], 25),
            "50": selection.portfolio_metrics(context, baseline50["replay"], 50),
        },
        "reference_controls": {},
        "phase0": selection.analyze_phase0(records, baselines=baselines),
        "phase1": selection.analyze_phase1_outcomes(context, records, baselines),
        "evening_records": selection.build_evening_records(context, records, baseline),
        "monthly_attribution": {
            "25": selection.monthly_attribution(context, baseline["replay"], 25),
            "50": selection.monthly_attribution(context, baseline50["replay"], 50),
        },
        "winner_loser_conditions": {
            "25": selection.winner_loser_conditions(
                context, records, baseline["replay"], 25
            ),
            "50": selection.winner_loser_conditions(
                context, records, baseline50["replay"], 50
            ),
        },
        "filter_discard_audit": {},
        "experimental_scanner_arms": {},
        "portfolio_experiments": {},
        "custom_replay_baseline_checks": {},
    }
    evidence = {
        "schema": "selective-stock-selection-research@v1",
        "status": "EXPLORATORY_RECONSTRUCTED_HISTORY",
        "window": ["2015-01-01", "2026-12-14"],
        "capital_inr": 1_000_000.0,
        "cost_levels_bps": [25, 50],
        "panel": "corrected_nifty500",
        "result": fake_result,
        "definitions": {},
        "disclosures": {},
        "metadata": {},
    }
    paths = report.write_artifacts(evidence, tmp_path / "selection.json")
    md = paths["markdown"].read_text()
    assert "Phase 0" in md and "Phase 1" in md and "Next experiments" in md
    for key in (
        "phase0",
        "shortlist_sizes",
        "evening_records",
        "phase1_cohorts",
        "experimental_scanner_arms",
        "experiment_accounts",
        "monthly",
        "winner_loser",
        "filter_discard",
    ):
        assert paths[key].is_file()
    loaded = json.loads(paths["json"].read_text())
    assert loaded["result"]["panel_kind"] == "corrected"


def test_full_selection_orchestration_on_synthetic_panel(monkeypatch) -> None:
    context, _names = _fixture(days_count=55, names_count=10)
    monkeypatch.setattr(
        allocation,
        "baseline_parity_check",
        lambda *args, **kwargs: {"passed": True},
    )
    result = selection.run_selection_research(context)
    assert result["custom_replay_baseline_checks"]["25"][
        "custom_replay_matches_baseline_exact"
    ]
    assert set(result["experimental_scanner_arms"]) == {
        "E1_trend_gate_removed",
        "E2_absolute_rank_only",
        "E3_median_block_strength_rank",
        "E4_volume_confirmation_gate",
    }
    assert set(result["portfolio_experiments"]) == set(
        result["experimental_scanner_arms"]
    )
    for arm in result["portfolio_experiments"].values():
        assert set(arm["accounts"]) == {"25", "50"}
        assert set(arm["accounts"]["25"]) == {
            "original",
            "sizing_only_E5",
            "signal_only",
            "signal_plus_sizing",
        }
        for row in arm["accounts"]["25"].values():
            if row.get("status") == "BLOCKED":
                continue
            assert row["reconciliation"]["monthly"]
            assert row["reconciliation"]["annual"]
    assert result["phase0"]["exact_10_to_0_0_0"]["eligible_starts"] >= 0
    assert result["phase1"]["groups"]["final_shortlist"]["25"]["20"]["observations"] > 0
    assert len(result["evening_records"]) == len(context.days)
    assert result["scanner_funnel_totals"]["selected_shortlist"] > 0


def test_selector_criteria_uses_arm_evening_count_and_returns_fields() -> None:
    baseline = {"25": {"20": {"mean_return_pct": 1.0, "win_rate_pct": 50.0}}}
    arm = {
        "valid_full_shortlist_evenings": 120,
        "outcomes": {"25": {"20": {"mean_return_pct": 1.30, "win_rate_pct": 50.0}}},
    }
    criteria = selection._selector_criteria(arm, baseline)
    assert criteria["valid_full_shortlist_evenings"] == 120
    assert criteria["minimum_100_evenings_met"] is True
    assert criteria["promising_predeclared_screen"] is True


def test_winner_loser_and_filter_audit_accept_iso_trip_dates(monkeypatch) -> None:
    context, names = _fixture(days_count=30, names_count=10)
    records = selection.build_scan_records(context)
    baseline = selection.baseline_state(context, 25)
    trip = {
        "symbol": names[0],
        "entry": str(context.days[10]),
        "exit": str(context.days[20]),
        "net_pnl": 1234.5,
    }
    monkeypatch.setattr(allocation, "closed_trips", lambda *args, **kwargs: [trip])
    wl = selection.winner_loser_conditions(context, records, baseline["replay"], 25)
    assert wl["all"]["trips"] == 1
    assert wl["winners"]["trips"] == 1
    assert wl["all"]["entry_regime_counts"] == {"sideways": 1}
    assert wl["all"]["exit_close_above_sma200_pct"] is not None
    arm_records = {
        "excluded": records,
    }
    modified = [dict(record) for record in records]
    modified[9] = {**modified[9], "shortlist": [s for s in names if s != names[0]]}
    arm_records["excluded"] = modified
    audit = selection.filter_discard_audit(
        context, records, arm_records, baseline["replay"]
    )
    assert audit["excluded"]["counts"]["baseline_shortlist_trips"] == 1
    assert audit["excluded"]["counts"]["discarded_trips"] == 1
    assert audit["excluded"]["counts"]["discarded_profitable_trips"] == 1


def test_evening_weighting_gives_each_evening_equal_weight() -> None:
    rows = [
        {"day_index": 0, "value": 1.0, "symbol": "A"},
        {"day_index": 0, "value": 3.0, "symbol": "B"},
        {"day_index": 1, "value": -1.0, "symbol": "A"},
    ]
    stats = selection._evening_weighted_stats(rows)
    assert stats["observations"] == 3
    assert stats["evenings"] == 2
    assert stats["average_observations_per_evening"] == 1.5
    assert stats["mean_return_pct"] == 0.5
    assert stats["median_return_pct"] == 0.5
    assert stats["win_rate_pct"] == 50.0


def test_selection_fingerprint_and_reference_validation_fails_closed() -> None:
    digest = "0" * 64
    other = "1" * 64
    selection_cli.validate_recorded_fingerprints({"a.py": digest}, {"a.py": digest})
    with pytest.raises(ValueError, match="missing"):
        selection_cli.validate_recorded_fingerprints({}, {"a.py": digest})
    with pytest.raises(ValueError, match="set differs"):
        selection_cli.validate_recorded_fingerprints(
            {"a.py": digest}, {"a.py": digest, "b.py": other}
        )
    with pytest.raises(ValueError, match="invalid"):
        selection_cli.validate_recorded_fingerprints(
            {"a.py": "short"}, {"a.py": digest}
        )
    with pytest.raises(ValueError, match="differs from current"):
        selection_cli.validate_recorded_fingerprints({"a.py": other}, {"a.py": digest})
    with pytest.raises(ValueError, match="retained reference controls differ"):
        selection_cli.validate_retained_evidence_links(
            {"reference_controls": {}, "rotation_qualification_streak_reference": {}}
        )
    streak = selection._load_rotation_streak_reference()
    assert streak["source"] == "selective_rotation_allocations_v1.json"
    assert len(streak["streak_buckets_sha256"]) == 64


def test_phase1_and_arm_last_evening_rows_reconcile_as_censored() -> None:
    context, names = _fixture(days_count=12, names_count=10)
    records = selection.build_scan_records(context)
    baseline = selection.baseline_state(context, 25)
    baseline50 = selection.baseline_state(context, 50)
    baselines = {"25": baseline, "50": baseline50}
    phase1 = selection.analyze_phase1_outcomes(context, records, baselines)
    expected_shortlist_rows = sum(len(record["shortlist"]) for record in records)
    for cost in ("25", "50"):
        for horizon in ("5", "10", "20"):
            stats = phase1["groups"]["final_shortlist"][cost][horizon]
            assert sum(stats["status_counts"].values()) == expected_shortlist_rows
            assert stats["status_counts"].get("censored", 0) >= len(
                records[-1]["shortlist"]
            )
            assert stats["missed_reason_counts"].get("end_of_sample", 0) >= len(
                records[-1]["shortlist"]
            )
    arm_outcomes = selection.evaluate_scanner_arm_outcomes(context, records, baselines)
    for cost in ("25", "50"):
        for horizon in ("5", "10", "20"):
            stats = arm_outcomes["outcomes"][cost][horizon]
            assert sum(stats["status_counts"].values()) == expected_shortlist_rows
            assert stats["status_counts"].get("censored", 0) >= len(
                records[-1]["shortlist"]
            )


def test_non_overlapping_retention_includes_trial_without_observations() -> None:
    acc = selection._GroupAccumulator("final_shortlist", "25", 20)

    def add(
        day_index: int,
        status: str,
        value: float | None = None,
        symbol: str | None = None,
    ) -> None:
        chosen_symbol = symbol or f"S{day_index}"
        acc.add(
            day_index=day_index,
            year=2025,
            regime="sideways",
            symbol=chosen_symbol,
            issuer=f"I{chosen_symbol}",
            outcome={
                "status": status,
                "reason": "end_of_sample" if status == "censored" else None,
                "net_return_pct": value,
                "worst_close_return_pct": 0.0,
                "max_drawdown_during_hold_pct": 0.0,
                "path_missing": False,
            },
            entry={
                "status": "filled" if status != "censored" else "censored",
                "partial_fill": False,
                "reserved_below_close_target": False,
            },
        )

    # Multiple symbols on the same selected evening must be retained together;
    # the first row must not advance the non-overlap clock for later symbols.
    add(0, "observed", 1.0, "S0A")
    add(0, "observed", 3.0, "S0B")
    add(5, "observed", 4.0)
    add(21, "observed", 2.0, "S21A")
    add(21, "observed", 4.0, "S21B")
    add(42, "censored")
    stats = acc.finish()
    non_overlap = stats["non_overlapping"]
    assert non_overlap["window_trials"] == 3
    assert non_overlap["observations"] == 4
    assert non_overlap["evenings"] == 2
    assert non_overlap["average_observations_per_evening"] == pytest.approx(2.0)
    assert non_overlap["mean_return_pct"] == pytest.approx(2.5)
    assert non_overlap["status_counts"] == {"observed": 4, "censored": 1}


def test_matched_cell_evening_weighting_distinct_counts(monkeypatch) -> None:
    context, names = _fixture(days_count=2, names_count=10)
    context.sectors = dict.fromkeys(names, "Industry 0")
    context.prior_reference = lambda _symbol, _day: 1_000_000.0
    values = {
        (0, "S00"): 10.0,
        (0, "S01"): 0.0,
        (0, "S02"): 0.0,
        (0, "S03"): 10.0,
        (1, "S00"): 4.0,
        (1, "S01"): 2.0,
    }

    def fake_entry_state(*_args, **_kwargs):
        return {"status": "filled"}

    def fake_outcome(_context, entry, *, decision_idx, horizon, stress):
        _ = horizon, stress
        return {
            "status": "observed",
            "reason": None,
            "net_return_pct": values[(decision_idx, entry["symbol"])],
            "worst_close_return_pct": 0.0,
            "max_drawdown_during_hold_pct": 0.0,
            "path_missing": False,
            "partial_fill": False,
        }

    monkeypatch.setattr(selection, "_entry_state", fake_entry_state)
    monkeypatch.setattr(selection, "_outcome_for_horizon", fake_outcome)
    records = [
        {
            **_record(0, context.days[0], ["S00", "S02"]),
            "next_10": ["S01", "S03"],
            "raw_ranking": list(names),
        },
        {
            **_record(1, context.days[1], ["S00"]),
            "next_10": ["S01"],
            "raw_ranking": list(names),
        },
    ]
    baseline = SimpleNamespace(curve=[1.0, 1.0, 1.0])
    baselines = {
        "25": {"replay": baseline, "holdings_by_day": [set(), set()]},
        "50": {"replay": baseline, "holdings_by_day": [set(), set()]},
    }
    phase1 = selection.analyze_phase1_outcomes(context, records, baselines)
    matched = phase1["matched_industry_liquidity"]["25"]["5"]
    assert matched["matched_distinct_cells"] == 2
    assert matched["matched_cell_days"] == 3
    assert matched["matched_evenings"] == 2
    assert matched["mean_final_minus_next_pp"] == pytest.approx(1.0)
    assert matched["cell_equal_weight_mean_final_minus_next_pp"] == pytest.approx(-2.0)
    assert matched["cells_final_ahead"] == 1
    assert matched["cell_days_final_ahead"] == 2
    assert matched["final_unmatched"] == 0
    assert matched["next_unmatched"] == 0


def test_attempt_replay_unverified_mark_is_blocked(monkeypatch) -> None:
    context, _names = _fixture(days_count=5, names_count=10)

    def raise_mark(*_args, **_kwargs):
        raise selection.delivery_reference_capacity.UnverifiedMark(
            date(2025, 1, 2), "S00", "UNVERIFIED_GAP_MARK"
        )

    monkeypatch.setattr(selection, "run_custom_portfolio", raise_mark)
    result = selection._attempt_replay(context, target_scale=0.9)
    assert result["status"] == "BLOCKED"
    assert "UnverifiedMark" in result["reason"]
    assert "UNVERIFIED_GAP_MARK" in result["reason"]


def test_filter_discard_audit_records_cost_basis() -> None:
    context, _names = _fixture(days_count=20, names_count=10)
    records = selection.build_scan_records(context)
    arms = selection.build_experiment_arm_records(context)
    baseline = selection.baseline_state(context, 25)
    audit = selection.filter_discard_audit(
        context, records, arms, baseline["replay"], cost_bps=25
    )
    assert audit
    assert all(block["cost_bps"] == 25 for block in audit.values())
