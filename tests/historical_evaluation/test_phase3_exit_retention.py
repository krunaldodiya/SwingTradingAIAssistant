from __future__ import annotations

from datetime import date, timedelta
from types import SimpleNamespace

import pytest

from swing_trading_ai_assistant.historical_evaluation import (
    research_profiles as profiles,
)

profiles._ensure_repo_imports()

import phase3_backtest as backtest  # noqa: E402
import phase3_exit_retention as exit_retention  # noqa: E402
import phase3_exit_retention_report as exit_report  # noqa: E402
import precommitted  # noqa: E402
import rotation  # noqa: E402
import rotation_allocations as allocation  # noqa: E402
import run_phase3_exit_retention as runner  # noqa: E402
import stock_selection_research as selection_research  # noqa: E402
import study  # noqa: E402


def _days(count: int) -> list[date]:
    return [date(2025, 1, 1) + timedelta(days=i) for i in range(count)]


def _series_data(
    days: list[date], opens: dict[str, list[float]], closes: dict[str, list[float]]
):
    data = {}
    for symbol, close_values in closes.items():
        bars = [
            SimpleNamespace(
                session=day,
                open=open_value,
                close=close_value,
                high=max(open_value, close_value),
                low=min(open_value, close_value),
                volume=1_000_000,
            )
            for day, open_value, close_value in zip(
                days, opens[symbol], close_values, strict=True
            )
        ]
        data[symbol] = SimpleNamespace(
            date_to_idx={day: i for i, day in enumerate(days)},
            bars=bars,
        )
    return data


def _context(opens: dict[str, list[float]], closes: dict[str, list[float]]):
    days = _days(len(next(iter(closes.values()))))
    data = _series_data(days, opens, closes)
    features = _series_data(days, opens, closes)
    rankings = {i: [f"N{j:02d}" for j in range(1, 26)] for i in range(len(days))}
    return SimpleNamespace(
        panel_kind="symmetric",
        days=days,
        panel=(data, {}, {}, None, days),
        features=(features, {}, {}, None, days),
        rankings=rankings,
        indices={day: i for i, day in enumerate(days)},
        regimes=dict.fromkeys(days, ("rally", 0, 0, 0.0)),
    )


def _base_review(result):
    def review(day, book, weights):
        return dict(result)

    review.counts = {"reviews": 1}
    review.record = {"reviews": 1}
    return review


def test_trailing_return_window_alignment_and_missing_history():
    days = _days(25)
    opens = {"A": [100.0] * 25, "B": [100.0] * 25, "C": [100.0] * 25}
    closes = {"A": [100.0] * 25, "B": [100.0] * 25, "C": [100.0] * 25}
    closes["A"][4] = 100.0
    closes["A"][24] = 120.0
    closes["B"][4] = 100.0
    closes["B"][24] = 120.0
    closes["C"][4] = 100.0
    closes["C"][24] = 120.0
    context = _context(opens, closes)
    index = exit_retention.day_index(context)
    value = exit_retention.trailing_return(context, index, "A", days[24])
    assert value == pytest.approx(0.20)
    assert exit_retention.trailing_return(context, index, "A", days[23]) is not None
    assert exit_retention.trailing_return(context, index, "A", days[19]) is None
    # Raw panel differences do not leak into the adjusted feature-panel return.
    context.panel[0]["A"].bars[4].close = 1.0
    context.panel[0]["A"].bars[24].close = 1_000.0
    assert exit_retention.trailing_return(
        context, index, "A", days[24]
    ) == pytest.approx(0.20)
    # Any missing/misaligned intermediate span session fails closed.
    context.features[0]["B"].bars[12].session = days[11]
    assert exit_retention.trailing_return(context, index, "B", days[24]) is None
    # A symbol listed as uncertain on any span day is unavailable.
    context.features[0]["C"].bars[4].session = days[3]
    assert exit_retention.trailing_return(context, index, "C", days[24]) is None
    context = _context(opens, closes)
    context.panel_kind = "corrected"
    context.corrected_ctx = {
        "inputs": (
            None,
            None,
            None,
            None,
            None,
            None,
            None,
            None,
            {days[10]: {"A"}},
            {},
        )
    }
    assert exit_retention.trailing_return(context, index, "A", days[24]) is None


def test_review_transform_profit_trim_and_missing_history():
    days = _days(25)
    closes = {symbol: [100.0] * 25 for symbol in ("A", "B", "C")}
    opens = {symbol: [100.0] * 25 for symbol in closes}
    closes["A"][4] = 100.0
    closes["A"][24] = 115.0  # exactly +15% -> trim to 5%
    closes["B"][4] = 100.0
    closes["B"][24] = 105.0  # +5% -> unchanged
    context = _context(opens, closes)
    index = exit_retention.day_index(context)
    day = days[24]
    base = _base_review({"A": 0.1, "B": 0.1, "C": 0.1})
    review = exit_retention.build_review_transform(
        base,
        context,
        index,
        "PROFIT_TRIM_TRAIL20_15",
    )
    result = review(day, {"A": 10, "B": 10}, {"A": 0.1, "B": 0.1, "C": 0.1})
    assert result == {"A": 0.05, "B": 0.1, "C": 0.1}
    assert review.counts is base.counts
    assert review.record is base.record
    stats = review.transform_stats
    assert stats["reviews"] == 1
    assert stats["triggers"] == 1
    assert stats["changed_days"] == [str(day)]
    assert stats["by_year"] == {"2025": 1}
    # Already at 5% is unchanged; short history is unavailable but unchanged.
    review2 = exit_retention.build_review_transform(
        _base_review({"A": 0.05}), context, index, "PROFIT_TRIM_TRAIL20_15"
    )
    assert review2(day, {"A": 10}, {"A": 0.05}) == {"A": 0.05}
    assert review2.transform_stats["triggers"] == 0
    review3 = exit_retention.build_review_transform(
        _base_review({"C": 0.1}), context, index, "PROFIT_TRIM_TRAIL20_15"
    )
    # C has 25 closes; artificially truncate feature alignment by changing one session.
    context.features[0]["C"].bars[4].session = days[3]
    assert review3(day, {"C": 10}, {"C": 0.1}) == {"C": 0.1}
    assert review3.transform_stats["unavailable_history"] == 1
    assert review3.transform_stats["triggers"] == 0


def test_review_transform_loss_exit_only_held_targets():
    days = _days(25)
    closes = {symbol: [100.0] * 25 for symbol in ("A", "B", "C")}
    opens = {symbol: [100.0] * 25 for symbol in closes}
    closes["A"][4] = 100.0
    closes["A"][24] = 90.0  # exactly -10% held -> removed
    closes["B"][4] = 100.0
    closes["B"][24] = 85.0  # -15% but not held -> stays target
    closes["C"][4] = 100.0
    closes["C"][24] = 95.0  # -5% held -> stays
    context = _context(opens, closes)
    index = exit_retention.day_index(context)
    day = days[24]
    review = exit_retention.build_review_transform(
        _base_review({"A": 0.1, "B": 0.1, "C": 0.1}),
        context,
        index,
        "EXIT_TRAIL20_LOSS_10",
    )
    result = review(day, {"A": 10, "C": 10}, {"A": 0.1, "C": 0.1})
    assert result == {"B": 0.1, "C": 0.1}
    assert review.transform_stats["triggers"] == 1
    assert review.transform_stats["changed_days"] == [str(day)]


def test_review_transform_retention_replaces_lowest_new_target_with_top20_incumbent():
    days = _days(25)
    closes = {symbol: [100.0] * 25 for symbol in ("N01", "N02", "N12", "N13", "N15")}
    opens = {symbol: [100.0] * 25 for symbol in closes}
    context = _context(opens, closes)
    index = exit_retention.day_index(context)
    day = days[24]
    # N12 (rank 12) and N13 (rank 13) are held but absent from baseline targets.
    review = exit_retention.build_review_transform(
        _base_review({"N01": 0.1, "N02": 0.1, "N15": 0.1}),
        context,
        index,
        "RETAIN_TOP20_REPLACEMENT",
    )
    result = review(
        day,
        {"N12": 5, "N13": 5, "N15": 5},
        {"N01": 0.1, "N02": 0.1, "N15": 0.1},
    )
    assert result == {"N01": 0.1, "N12": 0.1, "N15": 0.1}
    assert review.transform_stats["triggers"] == 1
    assert review.transform_stats["changed_days"] == [str(day)]
    # No new target left -> unchanged.
    review2 = exit_retention.build_review_transform(
        _base_review({"N15": 0.1}),
        context,
        index,
        "RETAIN_TOP20_REPLACEMENT",
    )
    assert review2(day, {"N12": 5, "N15": 5}, {"N15": 0.1}) == {"N15": 0.1}
    assert review2.transform_stats["no_new_target"] == 1
    assert review2.transform_stats["triggers"] == 0
    # Held rank 21 is outside the retained window -> unchanged.
    context.rankings[index[day]] = [f"N{j:02d}" for j in range(1, 26)]
    review3 = exit_retention.build_review_transform(
        _base_review({"N01": 0.1}), context, index, "RETAIN_TOP20_REPLACEMENT"
    )
    assert review3(day, {"N21": 5}, {"N01": 0.1}) == {"N01": 0.1}
    assert review3.transform_stats["no_candidate"] == 1
    # Missing raw rank for new target fails closed unchanged.
    review4 = exit_retention.build_review_transform(
        _base_review({"UNKNOWN": 0.1}), context, index, "RETAIN_TOP20_REPLACEMENT"
    )
    assert review4(day, {"N12": 5}, {"UNKNOWN": 0.1}) == {"UNKNOWN": 0.1}
    assert review4.transform_stats["missing_rank"] == 1


def test_review_transform_none_preserves_baseline_and_stats():
    days = _days(25)
    closes = {"A": [100.0] * 25}
    context = _context({"A": [100.0] * 25}, closes)
    index = exit_retention.day_index(context)
    review = exit_retention.build_review_transform(
        _base_review({"A": 0.1}), context, index, None
    )
    assert review(days[24], {"A": 1}, {"A": 0.1}) == {"A": 0.1}
    assert review.transform_stats["triggers"] == 0
    assert review.transform_stats["changed_days"] == []
    assert review.transform_stats["reviews"] == 1


def test_strict_json_and_retained_subset_validation(tmp_path):
    current = runner.source_fingerprints()
    expected = {
        name: current[name] for name in runner.selection_cli.expected_source_files()
    }
    assert len(expected) == 78
    assert len(current) == 83
    assert len(runner.expected_source_files()) == 83
    assert "phase3_exit_retention.py" in current
    assert "phase3_exit_retention_report.py" in current
    runner.validate_retained_source_subset(expected, current)
    subset = {next(iter(expected)): expected[next(iter(expected))]}
    with pytest.raises(ValueError, match="fingerprint set differs"):
        runner.validate_retained_source_subset(subset, current)
    nan_file = tmp_path / "nan.json"
    nan_file.write_text('{"x": NaN}\n')
    with pytest.raises(ValueError, match="non-finite JSON"):
        runner.load_json_strict(nan_file)
    overflow = tmp_path / "overflow.json"
    overflow.write_text('{"x": 1e400}\n')
    with pytest.raises(ValueError, match="non-finite JSON"):
        runner.load_json_strict(overflow)
    duplicate = tmp_path / "duplicate.json"
    duplicate.write_text('{"x": 1, "x": 2}\n')
    with pytest.raises(ValueError, match="duplicate JSON key"):
        runner.load_json_strict(duplicate)
    assert not hasattr(runner, "render")


def test_atomic_output_staging_leaves_targets_untouched_on_staging_failure(tmp_path):
    good = tmp_path / "good.txt"
    good.write_text("old", encoding="utf-8")
    blocker = tmp_path / "blocker"
    blocker.write_text("file", encoding="utf-8")
    bad = blocker / "out.txt"
    with pytest.raises(OSError):
        exit_report._atomic_write_all([(good, "new"), (bad, "bad")])
    assert good.read_text(encoding="utf-8") == "old"
    assert sorted(path.name for path in tmp_path.iterdir()) == ["blocker", "good.txt"]


def test_validate_context_hashes_uses_data_sha256_and_rejects_mismatch():
    context = SimpleNamespace(context_sha256="a" * 64, data_sha256="b" * 64)
    retained = {
        "context_sha256": "a" * 64,
        "data_content_sha256": "b" * 64,
    }
    rotation = {
        "context_sha256": "a" * 64,
        "data_content_sha256": "b" * 64,
    }
    runner.validate_context_hashes(context, retained, rotation)
    bad = SimpleNamespace(context_sha256="a" * 64, data_content_sha256="b" * 64)
    with pytest.raises(ValueError, match="data_content_sha256 differs"):
        runner.validate_context_hashes(bad, retained, rotation)
    with pytest.raises(ValueError, match="hashes malformed"):
        runner.validate_context_hashes(
            context,
            {"context_sha256": "short", "data_content_sha256": "b" * 64},
            rotation,
        )


def test_monthly_attribution_includes_open_holdings_and_losing_month_recovery():
    days = [
        date(2025, 1, 30),
        date(2025, 1, 31),
        date(2025, 2, 3),
        date(2025, 2, 4),
        date(2025, 2, 5),
    ]
    base = {
        "cost_bps": 25,
        "months": [
            {
                "month": "2025-01",
                "partial": False,
                "nav_start_inr": 100000.0,
                "nav_end_inr": 98000.0,
                "nav_change_inr": -2000.0,
                "existing_holdings_component_inr": -1200.0,
                "new_purchases_component_inr": -800.0,
                "realized_existing_gross_inr": -700.0,
                "realized_new_gross_inr": -1000.0,
                "unrealized_change_existing_inr": -500.0,
                "unrealized_new_end_inr": 200.0,
                "fees_inr": 0.0,
                "residual_inr": 0.0,
            },
            {
                "month": "2025-02",
                "partial": True,
                "nav_start_inr": 98000.0,
                "nav_end_inr": 100500.0,
                "nav_change_inr": 2500.0,
                "existing_holdings_component_inr": 2500.0,
                "new_purchases_component_inr": 0.0,
                "realized_existing_gross_inr": 0.0,
                "realized_new_gross_inr": 0.0,
                "unrealized_change_existing_inr": 2500.0,
                "unrealized_new_end_inr": 0.0,
                "fees_inr": 0.0,
                "residual_inr": 0.0,
            },
        ],
        "losing_summary": {
            "months": 2,
            "losing_months": 1,
            "losing_months_existing_component_inr": -1200.0,
            "losing_months_new_purchases_component_inr": -800.0,
            "losing_months_fees_inr": 0.0,
            "losing_months_realized_existing_inr": -700.0,
            "losing_months_realized_new_inr": -1000.0,
            "max_abs_residual_inr": 0.0,
        },
    }
    daily = [
        {"day": "2025-01-30", "holdings": 4, "invested": 60000.0},
        {"day": "2025-01-31", "holdings": 5, "invested": 65000.0},
        {"day": "2025-02-03", "holdings": 5, "invested": 72000.0},
        {"day": "2025-02-04", "holdings": 6, "invested": 75000.0},
        {"day": "2025-02-05", "holdings": 6, "invested": 76000.0},
    ]
    curve = [100000.0, 99000.0, 98000.0, 97500.0, 100000.0, 100500.0]
    enriched = exit_retention.enrich_monthly_attribution(base, daily, curve, days)
    jan = enriched["months"][0]
    feb = enriched["months"][1]
    assert jan["losing"] is True
    assert jan["month_end_open_positions"] == 5
    assert jan["month_end_invested_inr"] == 65000.0
    assert jan["open_holdings_unrealized_change_inr"] == pytest.approx(-300.0)
    assert jan["recovery_sessions_to_pre_month_nav"] == 2
    assert feb["losing"] is False
    assert feb["recovery_sessions_to_pre_month_nav"] is None
    summary = enriched["losing_summary"]
    assert summary[
        "losing_months_open_holdings_unrealized_component_inr"
    ] == pytest.approx(-300.0)
    assert summary["losing_months_recovered_count"] == 1
    assert summary["losing_months_unrecovered_count"] == 0
    assert summary["median_recovery_sessions"] == 2.0
    assert summary["max_recovery_sessions"] == 2
    assert summary["losing_months_mean_month_end_open_positions"] == 5.0
    assert summary["losing_months_max_month_end_open_positions"] == 5
    assert summary["losing_months_mean_month_end_invested_inr"] == 65000.0
    assert summary["losing_months_unrealized_existing_inr"] == pytest.approx(-500.0)
    assert summary["losing_months_unrealized_new_end_inr"] == pytest.approx(200.0)
    # Unrecovered losing month remains explicitly unrecovered.
    base["months"][0]["nav_end_inr"] = 97000.0
    unrecovered = exit_retention.enrich_monthly_attribution(
        base, daily, [100000.0, 99000.0, 97000.0, 97000.0, 98000.0, 99000.0], days
    )
    assert unrecovered["months"][0]["recovery_sessions_to_pre_month_nav"] is None
    assert unrecovered["losing_summary"]["losing_months_unrecovered_count"] == 1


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
        regimes=dict.fromkeys(dates, ("sideways", 0, 0, 0.0)),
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
        prior_reference=precommitted.prior_traded_value(series, cross[0]),
        cross=cross,
        symmetric_data={"symbols": symbols},
        context_sha256="fixture-exit",
    )
    flags = dict.fromkeys(dates, False)
    context.trigger_flags = {25: flags, 50: flags}
    context.trigger_diagnostics = {25: {}, 50: {}}
    context.daily_reference_curves = {
        25: [1_000_000.0] * (len(dates) + 1),
        50: [1_000_000.0] * (len(dates) + 1),
    }
    return context


def test_review_transform_replay_matches_baseline_when_disabled_and_runs_arm():
    context = _engine_fixture()
    baseline = selection_research.run_custom_portfolio(
        context,
        orders=context.orders,
        rankings=context.rankings,
        cost_bps=25,
        target_scale=1.0,
    )
    unchanged, stats = exit_retention.run_review_transform_portfolio(
        context, cost_bps=25, arm=None
    )
    assert unchanged.curve == baseline.curve
    assert unchanged.fills == baseline.fills
    assert unchanged.review_record == baseline.review_record
    assert unchanged.review_targets == baseline.review_targets
    assert unchanged.selection_events == baseline.selection_events
    assert stats["reviews"] > 0
    assert stats["triggers"] == 0
    for arm in exit_retention.ARM_NAMES:
        arm_replay, arm_stats = exit_retention.run_review_transform_portfolio(
            context, cost_bps=25, arm=arm
        )
        assert len(arm_replay.curve) == len(context.days) + 1
        assert arm_replay.curve[-1] > 0
        assert arm_stats["reviews"] == stats["reviews"] == len(context.days)
        assert arm_stats["triggers"] >= 0
    with pytest.raises(ValueError, match="unsupported Phase 3.3-3.5 arm"):
        exit_retention.run_review_transform_portfolio(
            context, cost_bps=25, arm="UNKNOWN"
        )
    with pytest.raises(ValueError, match="unsupported Phase 3.3-3.5 arm"):
        exit_retention.build_review_transform(None, context, {}, "UNKNOWN")


def test_delivery_cost_reference_used_by_bootstrap_is_valid():
    curve = [1_000_000.0]
    days = _days(40)
    for i in range(len(days)):
        curve.append(curve[-1] * (1.002 if i % 3 else 0.999))
    first = backtest.bootstrap_curve_metrics(curve, days, draws=50)
    second = backtest.bootstrap_curve_metrics(curve, days, draws=50)
    assert first == second
    assert first["draws"] == 50
    assert first["seed"] == 20261226


def _compact_metrics(cagr: float = 14.8326, win: float = 46.6914, dd: float = 26.1853):
    annual = {str(year): 10.0 for year in range(2015, 2026)}
    annual["2026"] = 5.0
    return {
        "ending_equity_inr": 5_000_000.0,
        "net_cagr_pct": cagr,
        "win_rate_pct": win,
        "max_drawdown_pct": dd,
        "mean_exposure_pct": 70.0,
        "median_exposure_pct": 72.0,
        "sessions_95_100_pct": 20.0,
        "fees_inr": 800_000.0,
        "turnover_inr": 400_000_000.0,
        "closed_round_trips": 2_000,
        "drawdown_peak": "2020-01-01",
        "drawdown_trough": "2020-03-01",
        "drawdown_recovery": None,
        "drawdown_peak_to_trough_sessions": 40,
        "drawdown_trough_to_recovery_sessions": None,
        "drawdown_peak_to_recovery_sessions": None,
        "annual_return_pct": annual,
        "nav_sha256": "a" * 64,
        "fills_sha256": "b" * 64,
    }


def _synthetic_result() -> dict:
    baseline_metrics = _compact_metrics()
    baseline_metrics_50 = _compact_metrics(12.4, 44.7, 28.8)
    baseline_thresholds = backtest.annual_thresholds(
        baseline_metrics["annual_return_pct"]
    )
    baseline_bootstrap = {
        "days": 2961,
        "block_sessions": 20,
        "draws": 1000,
        "seed": 20261226,
        "cagr_pct": {"observed": 14.8326, "ci95_low": 10.0, "ci95_high": 19.0},
        "max_drawdown_pct": {"observed": 26.1853, "ci95_low": 18.0, "ci95_high": 33.0},
    }
    losing_summary = {
        "months": 144,
        "losing_months": 1,
        "losing_months_existing_component_inr": -100.0,
        "losing_months_new_purchases_component_inr": 50.0,
        "losing_months_fees_inr": 60.0,
        "losing_months_realized_existing_inr": -20.0,
        "losing_months_realized_new_inr": 10.0,
        "losing_months_unrealized_existing_inr": -80.0,
        "losing_months_unrealized_new_end_inr": 40.0,
        "losing_months_open_holdings_unrealized_component_inr": -40.0,
        "losing_months_recovered_count": 0,
        "losing_months_unrecovered_count": 1,
        "median_recovery_sessions": None,
        "mean_recovery_sessions": None,
        "max_recovery_sessions": None,
        "min_recovery_sessions": None,
        "losing_months_mean_month_end_open_positions": 5.0,
        "losing_months_max_month_end_open_positions": 5,
        "losing_months_mean_month_end_invested_inr": 70000.0,
        "max_abs_residual_inr": 0.0,
    }
    result = {
        "backtest_arms": {
            "baseline": {
                "25": {
                    "metrics": baseline_metrics,
                    "annual_thresholds": baseline_thresholds,
                    "bootstrap": baseline_bootstrap,
                },
                "50": {
                    "metrics": baseline_metrics_50,
                    "annual_thresholds": baseline_thresholds,
                    "bootstrap": {
                        **baseline_bootstrap,
                        "cagr_pct": {
                            "observed": 12.4,
                            "ci95_low": 8.0,
                            "ci95_high": 17.0,
                        },
                        "max_drawdown_pct": {
                            "observed": 28.8,
                            "ci95_low": 20.0,
                            "ci95_high": 35.0,
                        },
                    },
                },
            },
            "arms": {},
        },
        "monthly_attribution": {
            "BASELINE_R4": {
                "25": {
                    "cost_bps": 25,
                    "months": [{}],
                    "losing_summary": losing_summary,
                },
                "50": {
                    "cost_bps": 50,
                    "months": [{}],
                    "losing_summary": losing_summary,
                },
            }
        },
    }
    for arm in exit_retention.ARM_NAMES:
        result["backtest_arms"]["arms"][arm] = {
            "costs": {
                "25": {
                    "status": "COMPLETE",
                    "cost_bps": 25,
                    "metrics": baseline_metrics,
                    "annual_thresholds": baseline_thresholds,
                    "bootstrap": baseline_bootstrap,
                    "transform_stats": exit_retention.new_transform_stats(),
                },
                "50": {"status": "BLOCKED", "reason": "synthetic unverified mark"},
            },
            "summary": backtest.gate_summary(
                {
                    "25": baseline_metrics,
                    "50": baseline_metrics_50,
                },
                {"25": baseline_metrics},
                blocked_reasons={"50": "synthetic unverified mark"},
            ),
        }
        result["monthly_attribution"][arm] = {
            "25": {"cost_bps": 25, "months": [{}], "losing_summary": losing_summary},
            "50": {
                "status": "BLOCKED",
                "reason": "synthetic unverified mark",
                "cost_bps": 50,
            },
        }
    return result


def test_gate_summary_mixed_blocked_and_markdown_render_rows():
    result = _synthetic_result()
    rows = exit_report._arm_summary_rows(result)
    arm_blocked_rows = [
        row
        for row in rows
        if row["account"] != "BASELINE_R4" and row["status"] == "BLOCKED"
    ]
    assert len(arm_blocked_rows) == len(exit_retention.ARM_NAMES)
    assert all(
        row["summary"]["disposition"] == "blocked_unverified_marks"
        for row in arm_blocked_rows
    )
    evidence = {
        "result": result,
        "evidence_files": [{"path": "phase3_exit_arm_summary.csv", "sha256": "c" * 64}],
    }
    markdown = exit_report._markdown_text(evidence)
    assert "blocked_unverified_marks" in markdown
    assert "BLOCKED: synthetic unverified mark" in markdown
    assert "Positive years" in markdown
    assert "Open-holdings unrealized" in markdown
    assert "phase3_exit_arm_summary.csv" in markdown


def _valid_monthly_attribution():
    months = []
    nav = 1_000_000.0
    for i in range(144):
        change = -100.0 if i == 0 else 0.0
        end = nav + change
        months.append(
            {
                "month": f"{2015 + i // 12:04d}-{i % 12 + 1:02d}",
                "partial": i == 143,
                "nav_start_inr": nav,
                "nav_end_inr": end,
                "nav_change_inr": change,
                "existing_holdings_component_inr": change,
                "new_purchases_component_inr": 0.0,
                "realized_existing_gross_inr": 0.0,
                "realized_new_gross_inr": 0.0,
                "unrealized_change_existing_inr": change,
                "unrealized_new_end_inr": 0.0,
                "fees_inr": 0.0,
                "residual_inr": 0.0,
                "losing": change < 0,
                "month_end_open_positions": 1,
                "month_end_invested_inr": 100_000.0,
                "open_holdings_unrealized_change_inr": change,
                "recovery_sessions_to_pre_month_nav": 1 if i == 0 else None,
            }
        )
        nav = end
    return {
        "cost_bps": 25,
        "months": months,
        "losing_summary": {
            "months": 144,
            "losing_months": 1,
            "losing_months_existing_component_inr": -100.0,
            "losing_months_new_purchases_component_inr": 0.0,
            "losing_months_fees_inr": 0.0,
            "losing_months_realized_existing_inr": 0.0,
            "losing_months_realized_new_inr": 0.0,
            "losing_months_unrealized_existing_inr": -100.0,
            "losing_months_unrealized_new_end_inr": 0.0,
            "losing_months_open_holdings_unrealized_component_inr": -100.0,
            "losing_months_recovered_count": 1,
            "losing_months_unrecovered_count": 0,
            "median_recovery_sessions": 1,
            "mean_recovery_sessions": 1.0,
            "max_recovery_sessions": 1,
            "min_recovery_sessions": 1,
            "losing_months_mean_month_end_open_positions": 1.0,
            "losing_months_max_month_end_open_positions": 1,
            "losing_months_mean_month_end_invested_inr": 100_000.0,
            "max_abs_residual_inr": 0.0,
        },
    }


def test_internal_monthly_validation_accepts_reconciled_and_rejects_tampering():
    attribution = _valid_monthly_attribution()
    exit_report._validate_monthly_attribution(
        attribution, expected_ending_equity=999_900.0, label="fixture"
    )
    bad_nav = _valid_monthly_attribution()
    bad_nav["months"][-1]["nav_end_inr"] += 1.0
    with pytest.raises(ValueError, match="nav change mismatch"):
        exit_report._validate_monthly_attribution(
            bad_nav, expected_ending_equity=999_901.0, label="fixture"
        )
    bad_summary = _valid_monthly_attribution()
    bad_summary["losing_summary"]["losing_months_unrealized_existing_inr"] = 0.0
    with pytest.raises(ValueError, match="unrealized_existing"):
        exit_report._validate_monthly_attribution(
            bad_summary, expected_ending_equity=999_900.0, label="fixture"
        )
    blocked = {"status": "BLOCKED", "reason": "synthetic", "cost_bps": 50}
    exit_report._validate_monthly_attribution(
        blocked, expected_ending_equity=None, label="blocked"
    )
    with pytest.raises(ValueError, match="BLOCKED monthly reason"):
        exit_report._validate_monthly_attribution(
            {"status": "BLOCKED", "reason": " "},
            expected_ending_equity=None,
            label="blocked",
        )


def test_internal_transform_validation_rejects_inconsistent_stats():
    stats = exit_retention.new_transform_stats()
    stats.update(
        {
            "reviews": 2961,
            "triggers": 1,
            "changed_days": ["2025-01-02"],
            "by_year": {"2025": 1},
        }
    )
    exit_report._validate_transform_stats(stats, "fixture", "PROFIT_TRIM_TRAIL20_15")
    unsorted = dict(stats)
    unsorted.update(
        {
            "triggers": 2,
            "changed_days": ["2025-01-03", "2025-01-02"],
            "by_year": {"2025": 2},
        }
    )
    exit_report._validate_transform_stats(unsorted, "fixture", "PROFIT_TRIM_TRAIL20_15")
    duplicate = dict(stats)
    duplicate["changed_days"] = ["2025-01-02", "2025-01-02"]
    duplicate["triggers"] = 2
    duplicate["by_year"] = {"2025": 2}
    with pytest.raises(ValueError, match="invalid changed_days"):
        exit_report._validate_transform_stats(
            duplicate, "fixture", "PROFIT_TRIM_TRAIL20_15"
        )
    bad = dict(stats)
    bad["changed_days"] = []
    with pytest.raises(ValueError, match="trigger/changed-day"):
        exit_report._validate_transform_stats(bad, "fixture", "PROFIT_TRIM_TRAIL20_15")
    bad_reviews = dict(stats)
    bad_reviews["reviews"] = 2960
    with pytest.raises(ValueError, match="reviews mismatch"):
        exit_report._validate_transform_stats(
            bad_reviews, "fixture", "PROFIT_TRIM_TRAIL20_15"
        )
    retention = exit_retention.new_transform_stats()
    retention.update(
        {
            "reviews": 2961,
            "unavailable_history": 1,
        }
    )
    with pytest.raises(ValueError, match="unexpected unavailable"):
        exit_report._validate_transform_stats(
            retention, "fixture", "RETAIN_TOP20_REPLACEMENT"
        )
