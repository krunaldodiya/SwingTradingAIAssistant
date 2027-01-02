"""Synthetic tests for the pre-registered WIN-PYR-01 winner-scaling rule."""

from __future__ import annotations

import ast
import copy
import math
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from swing_trading_ai_assistant.historical_evaluation import (
    research_profiles as profiles,
)

profiles._ensure_repo_imports()

import delivery_costs  # noqa: E402
import precommitted  # noqa: E402
import rotation_allocations as allocation  # noqa: E402
import winner_holding_experiment as exp  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
MODULE_PATH = ROOT / "research" / "rotation_challenger" / "winner_holding_experiment.py"


def _days(count: int = 61) -> list[date]:
    start = date(2025, 1, 1)
    return [start + timedelta(days=i) for i in range(count)]


def _bar(day: date, close: float) -> SimpleNamespace:
    return SimpleNamespace(
        session=day,
        open=close,
        high=close,
        low=close,
        close=close,
        volume=1_000_000.0,
    )


def _series(days: list[date], closes: list[float]) -> SimpleNamespace:
    bars = [_bar(day, close) for day, close in zip(days, closes, strict=True)]
    return SimpleNamespace(
        bars=bars, date_to_idx={day: i for i, day in enumerate(days)}
    )


def _context(
    closes_by_symbol: dict[str, list[float]],
    *,
    days: list[date] | None = None,
    regimes: dict[date, tuple[Any, ...]] | None = None,
    panel_kind: str = "symmetric",
    uncertain: dict[date, set[str]] | None = None,
    actions: Any = None,
    locks: Any = None,
    blocked: Any = None,
    announced: Any = None,
    transfers: Any = None,
) -> SimpleNamespace:
    context_days = days or _days(len(next(iter(closes_by_symbol.values()))))
    series_map = {
        symbol: _series(context_days, closes)
        for symbol, closes in closes_by_symbol.items()
    }
    if regimes is None:
        regimes = dict.fromkeys(context_days, ("rally", 10, 10, 1.0))
    corrected_ctx = None
    if panel_kind == "corrected":
        corrected_ctx = {
            "inputs": (
                None,
                None,
                None,
                None,
                None,
                None,
                None,
                None,
                uncertain or {},
                None,
            )
        }
    return SimpleNamespace(
        panel_kind=panel_kind,
        days=context_days,
        features=(series_map,),
        regimes=regimes,
        actions=actions or {},
        locks=locks or {},
        blocked=blocked or {},
        announced=announced or {},
        transfers=transfers or {},
        corrected_ctx=corrected_ctx,
    )


def _winner_closes(count: int = 61) -> list[float]:
    closes = [100.0] * count
    closes[-1] = 130.0
    return closes


def _loser_closes(count: int = 61) -> list[float]:
    closes = [100.0] * count
    closes[-1] = 90.0
    return closes


def _index(context: SimpleNamespace) -> dict[date, int]:
    return {day: i for i, day in enumerate(context.days)}


def test_frozen_constants_and_rule_spec_match_preregistration() -> None:
    assert exp.SCHEMA == "winner-holding-experiment@v1"
    assert exp.EXPERIMENT_ID == "WIN-PYR-01"
    assert exp.RULE_VERSION == "winner-pyramid-rule@v1"
    assert exp.MOMENTUM_WINDOW == 60
    assert exp.MOMENTUM_THRESHOLD == 0.20
    assert exp.TREND_WINDOW == 50
    assert exp.HISTORY_SPAN == 61
    assert exp.ADDON_MULTIPLIER == 1.25
    assert exp.MAX_SLEEVE_WEIGHT == 0.125
    assert frozenset({"sideways", "rally"}) == exp.SCALED_REGIMES
    assert date(2015, 1, 1) == exp.WINDOW_START
    assert date(2026, 12, 14) == exp.WINDOW_END
    assert exp.EXPECTED_SESSIONS == 2961
    assert exp.COST_LEVELS == (25, 50)
    assert exp.CONTROL_PROFILE == "NOVOL25_RETAIN"
    assert exp.canonical_digest(exp.RULE_SPEC) == exp.RULE_SPEC_SHA256
    assert exp.CONTROL_HASHES["25"]["nav_sha256"] == (
        "1f23f68574c31c74bf017b873342175f70c8241fa6cc182b25d68b93ef67f7b4"
    )
    assert exp.CONTROL_HASHES["25"]["fills_sha256"] == (
        "9e63e2e70f5b96a33f325ae05f4901a8814dd3068b7e8b15fef5952d649a88a4"
    )
    assert exp.CONTROL_HASHES["50"]["nav_sha256"] == (
        "843d8751b389526036ab868bd0ee8264215e431d5f652bb696e036f7a0283434"
    )
    assert exp.CONTROL_HASHES["50"]["fills_sha256"] == (
        "1475a5a763917efe12b2ed1aaa67f16172d9c7daecbe9a350368cf4b0ef6c71b"
    )


def test_scaled_weight_formula_and_validation() -> None:
    assert exp.scaled_weight(0.10) == pytest.approx(0.125, abs=0.0)
    assert exp.scaled_weight(0.05) == pytest.approx(0.0625, abs=0.0)
    assert exp.scaled_weight(0.12) == pytest.approx(0.125, abs=0.0)
    assert exp.scaled_weight(0.01) == pytest.approx(0.0125, abs=0.0)
    for invalid in (0.0, -0.1, float("nan"), float("inf")):
        with pytest.raises(ValueError):
            exp.scaled_weight(invalid)


def test_proven_winner_thresholds_and_trend_boundaries() -> None:
    days = _days(61)
    # Just above +20% qualifies and close > SMA50 (100.4).
    exact = [100.0] * 60 + [120.0001]
    context = _context({"A": exact})
    proof = exp.winner_proof(context, _index(context), "A", days[-1])
    assert proof is not None
    assert proof["r60"] == pytest.approx(0.200001, abs=1e-12)
    assert proof["momentum_ok"] is True
    assert proof["trend_ok"] is True
    assert proof["qualified"] is True
    # Just below +20% fails momentum (strict no-epsilon comparison).
    below = [100.0] * 60 + [119.999999]
    context_below = _context({"A": below})
    proof_below = exp.winner_proof(context_below, _index(context_below), "A", days[-1])
    assert proof_below is not None
    assert proof_below["momentum_ok"] is False
    assert proof_below["qualified"] is False
    # Binary-float 120/100 - 1 is slightly below 0.20 and fails exact threshold.
    exact_binary = [100.0] * 60 + [120.0]
    context_binary = _context({"A": exact_binary})
    proof_binary = exp.winner_proof(
        context_binary, _index(context_binary), "A", days[-1]
    )
    assert proof_binary is not None
    assert proof_binary["r60"] < 0.20
    assert proof_binary["momentum_ok"] is False
    # Close exactly equal to SMA50 fails strict trend condition.
    flat_top = [80.0] + [100.0] * 60
    context_flat = _context({"A": flat_top})
    proof_flat = exp.winner_proof(context_flat, _index(context_flat), "A", days[-1])
    assert proof_flat is not None
    assert proof_flat["r60"] == pytest.approx(0.25, abs=1e-12)
    assert proof_flat["momentum_ok"] is True
    assert proof_flat["trend_ok"] is False
    assert proof_flat["qualified"] is False


def test_scaling_only_held_proven_winners_preserves_set_and_deterministic_order() -> (
    None
):
    days = _days(61)
    context = _context(
        {
            "A": _winner_closes(),
            "B": _loser_closes(),
            "C": _winner_closes(),
            "D": _winner_closes(),
        }
    )
    stats = exp.new_rule_stats()
    base = {"B": 0.10, "A": 0.10, "C": 0.05}
    book = {"A": 40, "B": 20, "D": 10}
    result = exp.apply_winner_scaling(
        base, book, days[-1], context, _index(context), stats
    )
    # B failed momentum, C not held, only A scales; scaled A moves to front.
    assert list(result) == ["A", "B", "C"]
    assert result == {"A": 0.125, "B": 0.10, "C": 0.05}
    assert base == {"B": 0.10, "A": 0.10, "C": 0.05}
    assert set(result) == set(base)
    summary = exp.summarize_rule_stats(stats)
    assert summary["reviews"] == 1
    assert summary["scaled_symbol_days"] == 1
    assert summary["distinct_scaled_symbols"] == 1
    assert summary["changed_review_days"] == 1
    assert summary["changed_days_2021_2026"] == 1
    assert summary["momentum_failed"] == 1
    assert summary["not_held"] == 1
    # Two winners scale in base order; 0.05 target scales to 0.0625.
    stats2 = exp.new_rule_stats()
    base2 = {"B": 0.10, "D": 0.05, "A": 0.10}
    book2 = {"A": 1, "D": 2, "B": 3}
    result2 = exp.apply_winner_scaling(
        base2, book2, days[-1], context, _index(context), stats2
    )
    assert list(result2) == ["D", "A", "B"]
    assert result2 == {"D": 0.0625, "A": 0.125, "B": 0.10}
    assert base2 == {"B": 0.10, "D": 0.05, "A": 0.10}


def test_bear_unknown_missing_and_other_regimes_leave_control_unchanged() -> None:
    days = _days(61)
    for label, counter in (
        ("bear", "skipped_bear"),
        ("unknown", "skipped_unknown_regime"),
        (None, "skipped_unknown_regime"),
        ("weird", "skipped_other_regime"),
    ):
        regimes: dict[date, tuple[Any, ...]] = dict.fromkeys(
            days, ("rally", 10, 10, 1.0)
        )
        if label is None:
            regimes.pop(days[-1])
        else:
            regimes[days[-1]] = (label, 10, 10, 1.0)
        context = _context({"A": _winner_closes()}, regimes=regimes)
        stats = exp.new_rule_stats()
        base = {"A": 0.10, "B": 0.05}
        result = exp.apply_winner_scaling(
            base, {"A": 50, "B": 10}, days[-1], context, _index(context), stats
        )
        assert list(result.items()) == list(base.items())
        assert stats[counter] == 1
        assert stats["scaled_symbol_days"] == 0


def test_mandatory_events_skip_symbol_or_fail_closed_day() -> None:
    days = _days(61)
    day = days[-1]
    for kwargs in (
        {"actions": {day: {"A"}}},
        {"actions": {day: {"A": 0.5}}},
        {"locks": {day: {"A"}}},
        {"blocked": {day: {"A"}}},
        {"announced": {day: {"A"}}},
        {"transfers": {day: {"OLD": "A"}}},
        {"transfers": {day: {"A": "NEW"}}},
    ):
        context = _context({"A": _winner_closes()}, **kwargs)
        stats = exp.new_rule_stats()
        base = {"A": 0.10}
        result = exp.apply_winner_scaling(
            base, {"A": 50}, day, context, _index(context), stats
        )
        assert result == base
        assert stats["skipped_event_symbol"] == 1
        assert stats["scaled_symbol_days"] == 0
    # Malformed event container fails the whole day closed.
    for kwargs in (
        {"actions": ["malformed"]},
        {"actions": {day: [123]}},
        {"transfers": {day: {"OLD": 123}}},
    ):
        context = _context({"A": _winner_closes()}, **kwargs)
        stats = exp.new_rule_stats()
        base = {"A": 0.10}
        result = exp.apply_winner_scaling(
            base, {"A": 50}, day, context, _index(context), stats
        )
        assert result == base
        assert stats["skipped_event_malformed"] == 1
        assert stats["scaled_symbol_days"] == 0


def test_history_fail_closed_without_imputation() -> None:
    day = _days(61)[-1]
    base = {"A": 0.10}
    book = {"A": 50}

    # Too-short session grid (idx < 60).
    short_days = _days(60)
    short_ctx = _context({"A": _winner_closes(60)}, days=short_days)
    stats = exp.new_rule_stats()
    assert (
        exp.apply_winner_scaling(
            base, book, short_days[-1], short_ctx, _index(short_ctx), stats
        )
        == base
    )
    assert stats["unavailable_history"] == 1

    # Session alignment mismatch inside the 61-session span.
    days = _days(61)
    ctx = _context({"A": _winner_closes()}, days=days)
    ctx.features[0]["A"].bars[10].session = days[10] + timedelta(days=1)
    stats = exp.new_rule_stats()
    assert exp.apply_winner_scaling(base, book, day, ctx, _index(ctx), stats) == base
    assert stats["unavailable_history"] == 1

    # Non-positive / non-finite close.
    for bad in (0.0, -5.0, float("nan"), float("inf")):
        closes = _winner_closes()
        closes[30] = bad
        ctx_bad = _context({"A": closes}, days=days)
        stats = exp.new_rule_stats()
        assert (
            exp.apply_winner_scaling(base, book, day, ctx_bad, _index(ctx_bad), stats)
            == base
        )
        assert stats["unavailable_history"] == 1

    # Missing symbol series and missing date in series index.
    ctx_missing = _context({"B": _winner_closes()}, days=days)
    stats = exp.new_rule_stats()
    assert (
        exp.apply_winner_scaling(
            base, book, day, ctx_missing, _index(ctx_missing), stats
        )
        == base
    )
    assert stats["unavailable_history"] == 1
    ctx_idx = _context({"A": _winner_closes()}, days=days)
    ctx_idx.features[0]["A"].date_to_idx.pop(day)
    stats = exp.new_rule_stats()
    assert (
        exp.apply_winner_scaling(base, book, day, ctx_idx, _index(ctx_idx), stats)
        == base
    )
    assert stats["unavailable_history"] == 1

    # Truncated bars with same index map still fail alignment/length.
    ctx_short_bars = _context({"A": _winner_closes()}, days=days)
    ctx_short_bars.features[0]["A"].bars.pop(5)
    stats = exp.new_rule_stats()
    assert (
        exp.apply_winner_scaling(
            base, book, day, ctx_short_bars, _index(ctx_short_bars), stats
        )
        == base
    )
    assert stats["unavailable_history"] == 1

    # Retained unresolved corporate-action uncertainty anywhere in span.
    for offset in (0, 30, 60):
        uncertain = {days[offset]: {"A"}}
        ctx_unc = _context(
            {"A": _winner_closes()},
            days=days,
            panel_kind="corrected",
            uncertain=uncertain,
        )
        stats = exp.new_rule_stats()
        assert (
            exp.apply_winner_scaling(base, book, day, ctx_unc, _index(ctx_unc), stats)
            == base
        )
        assert stats["unavailable_history"] == 1


def test_insufficient_history_falls_back_for_only_that_symbol() -> None:
    days = _days(61)
    context = _context(
        {
            "A": _winner_closes(),
            "B": _winner_closes(),
        }
    )
    context.features[0]["B"].bars[5].session = days[5] + timedelta(days=1)
    base = {"B": 0.10, "A": 0.10}
    stats = exp.new_rule_stats()
    result = exp.apply_winner_scaling(
        base, {"A": 10, "B": 10}, days[-1], context, _index(context), stats
    )
    assert result == {"A": 0.125, "B": 0.10}
    assert list(result) == ["A", "B"]
    assert stats["unavailable_history"] == 1
    assert stats["scaled_symbol_days"] == 1


def test_prefix_and_future_perturbation_invariance() -> None:
    probe = exp._synthetic_causal_probe()
    assert probe["prefix_invariance"] is True
    assert probe["future_perturbation_invariance"] is True
    days = _days(70)
    target = days[60]
    closes = [100.0 * (1.01**i) for i in range(61)] + [999.0] * 9
    context = _context({"A": closes}, days=days)
    baseline_stats = exp.new_rule_stats()
    baseline = exp.apply_winner_scaling(
        {"A": 0.10}, {"A": 50}, target, context, _index(context), baseline_stats
    )
    perturbed_closes = copy.deepcopy(closes)
    for i in range(61, 70):
        perturbed_closes[i] = 1.0 + i
    perturbed_regimes = dict.fromkeys(days[:61], ("rally", 10, 10, 1.0)) | (
        dict.fromkeys(days[61:], ("bear", 10, 10, -5.0))
    )
    perturbed_ctx = _context(
        {"A": perturbed_closes}, days=days, regimes=perturbed_regimes
    )
    stats = exp.new_rule_stats()
    perturbed = exp.apply_winner_scaling(
        {"A": 0.10},
        {"A": 50},
        target,
        perturbed_ctx,
        _index(perturbed_ctx),
        stats,
    )
    assert perturbed == baseline == {"A": 0.125}
    assert stats["changed_review_days"] == baseline_stats["changed_review_days"] == 1
    # Truncated prefix context gives the same decision at target.
    prefix_days = days[:61]
    prefix_closes = closes[:61]
    prefix_ctx = _context({"A": prefix_closes}, days=prefix_days)
    prefix_stats = exp.new_rule_stats()
    prefix = exp.apply_winner_scaling(
        {"A": 0.10},
        {"A": 50},
        target,
        prefix_ctx,
        _index(prefix_ctx),
        prefix_stats,
    )
    assert prefix == baseline


def test_review_wrapper_copies_attributes_and_transforms() -> None:
    days = _days(61)
    context = _context({"A": _winner_closes()})
    calls: list[tuple[date, dict[str, int], dict[str, float]]] = []

    def base_review(
        day: date, book: dict[str, int], weights: dict[str, float]
    ) -> dict[str, float]:
        calls.append((day, dict(book), dict(weights)))
        return {"A": 0.10}

    base_review.counts = {"reviews": 7}  # type: ignore[attr-defined]
    base_review.record = {"reviews": 7}  # type: ignore[attr-defined]
    stats = exp.new_rule_stats()
    review = exp.build_rule_review(base_review, context, _index(context), stats)
    result = review(days[-1], {"A": 50}, {"A": 0.10, "B": 0.10})
    assert result == {"A": 0.125}
    assert len(calls) == 1
    assert review.counts == {"reviews": 7}
    assert review.record == {"reviews": 7}
    assert review.transform_stats is stats
    assert stats["symbol_set_unchanged_checks"] == 1
    assert stats["symbol_set_violations"] == []
    assert stats["weight_violations"] == []


def _planner_case(cash: float) -> dict[str, Any]:
    fills: list[tuple[Any, ...]] = []
    execution = delivery_costs.DeliveryExecution(
        fills,
        {
            "A": "INE000000001",
            "B": "INE000000002",
            "C": "INE000000003",
            "D": "INE000000004",
            "E": "INE000000005",
            "F": "INE000000006",
            "G": "INE000000007",
            "H": "INE000000008",
            "I": "INE000000009",
        },
        extra_bps=0,
    )
    plan_fn = execution.planner(precommitted.plan)
    weights = dict.fromkeys("ABCDEFGHI", 0.125)
    closes = dict.fromkeys("ABCDEFGHI", 100.0)
    book = {"A": 0, "B": 0}
    sells, buys = plan_fn(
        book,
        cash,
        weights,
        closes,
        20_000.0,
        0.0,
        reserve_by_rank=True,
        whole_shares=True,
    )
    total_limit_cost = sum(qty * limit for qty, limit in buys.values())
    return {
        "sells": sells,
        "buys": buys,
        "total_limit_cost": total_limit_cost,
        "cash": cash,
        "weights_sum": sum(weights.values()),
    }


def test_planner_clips_addon_buys_to_available_cash_no_leverage() -> None:
    # Target weight sum 1.125 > 1.0 is cash-clipped; actual spend cannot exceed cash.
    case = _planner_case(cash=1_000.0)
    assert case["weights_sum"] > 1.0
    assert case["sells"] == {}
    assert case["total_limit_cost"] <= case["cash"] + 1e-9
    assert sum(qty for qty, _ in case["buys"].values()) * 100.0 <= case["cash"] + 1e-9
    # Worst-case opening at the limit leaves non-negative residual cash.
    residual = case["cash"] - sum(qty * limit for qty, limit in case["buys"].values())
    assert residual >= -1e-9
    zero_cash = _planner_case(cash=0.0)
    assert zero_cash["buys"] == {}
    assert zero_cash["sells"] == {}


def _passing_metrics(cost_bps: int, *, arm: bool) -> dict[str, Any]:
    if not arm:
        base = 16.177030 if cost_bps == 25 else 14.213170
        return {
            "net_cagr_pct": base,
            "win_rate_pct": 46.74 if cost_bps == 25 else 44.93,
            "max_drawdown_pct": 26.07 if cost_bps == 25 else 27.34,
            "expectancy_per_trade_inr": 2700.0,
            "profit_factor": 1.6,
            "fees_inr": 846_000.0,
            "turnover_inr": 435_000_000.0,
            "worst_day_return_pct": -9.5,
            "cvar_95_daily_pct": -2.8,
            "largest_losing_trade_inr": -160_000.0,
            "reconciliation": {
                "monthly_matches_ending_equity": True,
                "annual_matches_ending_equity": True,
            },
        }
    base = 16.177030 if cost_bps == 25 else 14.213170
    return {
        "net_cagr_pct": base + 1.50,
        "win_rate_pct": (46.74 if cost_bps == 25 else 44.93) + 0.50,
        "max_drawdown_pct": 24.50,
        "expectancy_per_trade_inr": 2800.0,
        "profit_factor": 1.7,
        "fees_inr": 900_000.0,
        "turnover_inr": 480_000_000.0,
        "worst_day_return_pct": -9.6,
        "cvar_95_daily_pct": -2.9,
        "largest_losing_trade_inr": -170_000.0,
        "reconciliation": {
            "monthly_matches_ending_equity": True,
            "annual_matches_ending_equity": True,
        },
    }


def _gate_inputs() -> dict[str, Any]:
    control = {str(c): _passing_metrics(c, arm=False) for c in (25, 50)}
    arm = {str(c): _passing_metrics(c, arm=True) for c in (25, 50)}
    activity = {
        str(c): {
            "changed_review_days": 150,
            "changed_days_2015_2020": 60,
            "changed_days_2021_2026": 90,
            "distinct_scaled_symbols": 35,
        }
        for c in (25, 50)
    }
    invariants = dict.fromkeys(("25", "50"), {"passed": True})
    splits = {
        str(c): {
            name: {
                "arm_net_cagr_pct": 5.0,
                "control_net_cagr_pct": 4.0,
                "net_cagr_delta_pp": 1.0,
            }
            for name in ("2015_2020", "2021_2026", "ex_2021")
        }
        for c in (25, 50)
    }
    return {
        "parity_ok": True,
        "causality_ok": True,
        "invariants_by_cost": invariants,
        "activity_by_cost": activity,
        "control_by_cost": control,
        "arm_by_cost": arm,
        "split_deltas_by_cost": splits,
    }


def test_gates_pass_boundary_and_outcome_mapping() -> None:
    inputs = _gate_inputs()
    result = exp.evaluate_gates(**inputs)
    assert result["outcome"] == "BEATS_CANDIDATE"
    assert result["failed_gates"] == []
    assert all(result["gate_booleans"].values())

    # Exact +1.00 pp CAGR boundary at both costs passes G4.
    boundary = copy.deepcopy(inputs)
    for cost in ("25", "50"):
        boundary["control_by_cost"][cost]["net_cagr_pct"] = 16.0
        boundary["arm_by_cost"][cost]["net_cagr_pct"] = 17.0
    assert exp.evaluate_gates(**boundary)["outcome"] == "BEATS_CANDIDATE"

    # Win-rate route: +1.00 pp both costs with flat CAGR passes G4.
    win_route = copy.deepcopy(inputs)
    for cost in ("25", "50"):
        win_route["arm_by_cost"][cost]["net_cagr_pct"] = win_route["control_by_cost"][
            cost
        ]["net_cagr_pct"]
        win_route["arm_by_cost"][cost]["win_rate_pct"] = (
            win_route["control_by_cost"][cost]["win_rate_pct"] + 1.00
        )
    # Splits delta currently +1.0; reduce to 0.0 non-negative.
    for cost in ("25", "50"):
        for row in win_route["split_deltas_by_cost"][cost].values():
            row["arm_net_cagr_pct"] = row["control_net_cagr_pct"]
            row["net_cagr_delta_pp"] = 0.0
    assert exp.evaluate_gates(**win_route)["outcome"] == "BEATS_CANDIDATE"

    # Exactly -1.00 pp regression passes G5 (only worse than 1 pp fails).
    edge = copy.deepcopy(inputs)
    for cost in ("25", "50"):
        edge["arm_by_cost"][cost]["net_cagr_pct"] = (
            edge["control_by_cost"][cost]["net_cagr_pct"] - 1.00
        )
        edge["arm_by_cost"][cost]["win_rate_pct"] = (
            edge["control_by_cost"][cost]["win_rate_pct"] - 1.00
        )
    # Force G4 to pass via win route impossible with -1.00, so expect rejection
    # only from G4 while G5 stays true.
    edge_result = exp.evaluate_gates(**edge)
    assert edge_result["gate_booleans"]["G5_NO_MATERIAL_REGRESSION"] is True
    assert edge_result["gate_booleans"]["G4_MATERIAL_IMPROVEMENT"] is False
    assert edge_result["outcome"] == "REJECTED"


def _assert_rejected(mutator: Any, gate: str) -> None:
    inputs = _gate_inputs()
    mutator(inputs)
    result = exp.evaluate_gates(**inputs)
    assert result["gate_booleans"][gate] is False
    assert gate in result["failed_gates"]
    assert result["outcome"] == "REJECTED"


def test_each_hard_gate_triggers_rejection() -> None:  # noqa: C901 - explicit gate matrix
    def dd_fail(i: dict[str, Any]) -> None:
        i["arm_by_cost"]["25"]["max_drawdown_pct"] = 25.001

    _assert_rejected(dd_fail, "G3_DRAWDOWN_CEILING")

    def dd_worse_control(i: dict[str, Any]) -> None:
        i["arm_by_cost"]["25"]["max_drawdown_pct"] = 26.5

    _assert_rejected(dd_worse_control, "G3_DRAWDOWN_CEILING")

    def material_fail(i: dict[str, Any]) -> None:
        for cost in ("25", "50"):
            i["arm_by_cost"][cost]["net_cagr_pct"] = (
                i["control_by_cost"][cost]["net_cagr_pct"] + 0.99
            )
            i["arm_by_cost"][cost]["win_rate_pct"] = (
                i["control_by_cost"][cost]["win_rate_pct"] + 0.99
            )

    _assert_rejected(material_fail, "G4_MATERIAL_IMPROVEMENT")

    def regression_fail(i: dict[str, Any]) -> None:
        i["arm_by_cost"]["50"]["win_rate_pct"] = (
            i["control_by_cost"]["50"]["win_rate_pct"] - 1.001
        )

    _assert_rejected(regression_fail, "G5_NO_MATERIAL_REGRESSION")

    def split_fail(i: dict[str, Any]) -> None:
        i["split_deltas_by_cost"]["25"]["ex_2021"]["net_cagr_delta_pp"] = -0.01

    _assert_rejected(split_fail, "G6_SPLITS")

    def split_negative_arm(i: dict[str, Any]) -> None:
        i["split_deltas_by_cost"]["50"]["2021_2026"]["arm_net_cagr_pct"] = 0.0

    _assert_rejected(split_negative_arm, "G6_SPLITS")

    def tail_fail(i: dict[str, Any]) -> None:
        i["arm_by_cost"]["25"]["cvar_95_daily_pct"] = -3.301

    _assert_rejected(tail_fail, "G7_EXPECTANCY_AND_TAIL")

    def expectancy_fail(i: dict[str, Any]) -> None:
        i["arm_by_cost"]["25"]["expectancy_per_trade_inr"] = 0.0

    _assert_rejected(expectancy_fail, "G7_EXPECTANCY_AND_TAIL")

    def largest_loss_fail(i: dict[str, Any]) -> None:
        i["arm_by_cost"]["25"]["largest_losing_trade_inr"] = -180_000.0

    _assert_rejected(largest_loss_fail, "G7_EXPECTANCY_AND_TAIL")

    def fee_fail(i: dict[str, Any]) -> None:
        i["arm_by_cost"]["50"]["fees_inr"] = (
            i["control_by_cost"]["50"]["fees_inr"] * 1.1001
        )

    _assert_rejected(fee_fail, "G8_TURNOVER_FEE_STRESS")

    def turnover_fail(i: dict[str, Any]) -> None:
        i["arm_by_cost"]["25"]["turnover_inr"] = (
            i["control_by_cost"]["25"]["turnover_inr"] * 1.2501
        )

    _assert_rejected(turnover_fail, "G8_TURNOVER_FEE_STRESS")

    def recon_fail(i: dict[str, Any]) -> None:
        i["arm_by_cost"]["25"]["reconciliation"]["monthly_matches_ending_equity"] = (
            False
        )

    _assert_rejected(recon_fail, "G8_TURNOVER_FEE_STRESS")


def test_sample_floor_and_blocker_gates_return_insufficient() -> None:
    for key, value in (
        ("changed_review_days", 99),
        ("changed_days_2015_2020", 29),
        ("changed_days_2021_2026", 29),
        ("distinct_scaled_symbols", 19),
    ):
        inputs = _gate_inputs()
        inputs["activity_by_cost"]["50"][key] = value
        result = exp.evaluate_gates(**inputs)
        assert result["gate_booleans"]["G1_SAMPLE_FLOOR"] is False
        assert result["outcome"] == "INSUFFICIENT_EVIDENCE"
    for key in ("parity_ok", "causality_ok"):
        inputs = _gate_inputs()
        inputs[key] = False
        result = exp.evaluate_gates(**inputs)
        assert result["outcome"] == "INSUFFICIENT_EVIDENCE"
    inputs = _gate_inputs()
    inputs["invariants_by_cost"]["25"]["passed"] = False
    result = exp.evaluate_gates(**inputs)
    assert result["gate_booleans"]["G2_NO_LEVERAGE_INVARIANTS"] is False
    assert result["outcome"] == "INSUFFICIENT_EVIDENCE"


def test_exposure_matched_diagnostic_formula() -> None:
    days = [date(2025, 1, 1), date(2025, 1, 2)]
    curve = [100.0, 110.0, 99.0]
    diag = exp.exposure_matched_diagnostic(
        curve,
        days,
        control_mean_exposure_pct=50.0,
        arm_mean_exposure_pct=60.0,
        control_cagr_pct=0.0,
        arm_cagr_pct=0.0,
    )
    assert diag["status"] == "DIAGNOSTIC_ONLY"
    assert diag["exposure_scale_k"] == pytest.approx(1.2)
    scaled = [100.0, 100.0 * (1 + 1.2 * 0.10), 112.0 * (1 + 1.2 * -0.10)]
    assert diag["scaled_control_cagr_pct"] == pytest.approx(
        allocation.cagr_pct(scaled, days)
    )
    assert diag["scaled_control_max_drawdown_pct"] == pytest.approx(
        allocation.max_drawdown_pct(scaled)
    )
    assert (
        exp.exposure_matched_diagnostic(
            curve,
            days,
            control_mean_exposure_pct=0.0,
            arm_mean_exposure_pct=50.0,
            control_cagr_pct=0.0,
            arm_cagr_pct=0.0,
        )["status"]
        == "UNAVAILABLE"
    )


def test_changed_fill_accounting_counts_and_notional() -> None:
    d1, d2 = date(2025, 1, 2), date(2025, 1, 3)
    control = SimpleNamespace(
        fills=[
            (d1, "OPEN", "A", "BUY", 10, 100.0, 5.0, 0),
            (d2, "OPEN", "B", "SELL", 5, 200.0, 7.0, 0),
            (d2, "OPEN", "A", "BUY", 10, 100.0, 5.0, 0),
        ]
    )
    arm = SimpleNamespace(
        fills=[
            (d1, "OPEN", "A", "BUY", 12, 100.0, 6.0, 0),
            (d2, "OPEN", "C", "BUY", 2, 50.0, 1.0, 0),
            (d2, "OPEN", "A", "BUY", 10, 100.0, 5.0, 0),
        ]
    )
    result = exp.changed_fill_accounting(control, arm, scaled_symbols={"A"})
    assert result["control_fill_count"] == 3
    assert result["arm_fill_count"] == 3
    assert result["extra_fills_in_arm"] == 2
    assert result["missing_fills_in_arm"] == 2
    assert result["changed_fill_events_symmetric_difference"] == 4
    assert result["modified_fill_keys"] == 1
    assert result["changed_fill_days"] == 2
    assert result["incremental_buy_notional_inr"] == pytest.approx(
        (12 * 100.0 + 2 * 50.0 + 10 * 100.0) - (10 * 100.0 + 10 * 100.0)
    )
    assert result["incremental_sell_notional_inr"] == pytest.approx(-5 * 200.0)
    assert result["incremental_fees_inr"] == pytest.approx((6 + 1 + 5) - (5 + 7 + 5))
    assert result["scaled_symbol_arm_buy_fills"] == 2
    assert result["scaled_symbol_arm_buy_notional_inr"] == pytest.approx(2200.0)


def test_invariant_checker_flags_no_leverage_symbol_and_weight_violations() -> None:
    def _replay(weights: dict[str, float]) -> SimpleNamespace:
        return SimpleNamespace(
            review_targets=[
                {
                    "day": date(2025, 1, 2),
                    "target_weights": weights,
                }
            ],
            budget=object(),
            terminal={},
            execution=object(),
        )

    base = {"A": 0.125, "B": 0.10}
    stats = exp.new_rule_stats()
    stats["scaled_symbols"].add("A")
    stats["scaled_symbol_days"] = 1
    stats["symbol_set_unchanged_checks"] = 1
    metrics = {"maximum_invested_pct": 99.9, "minimum_cash_inr": 0.0}
    ok = exp.check_invariants(
        _replay(base), _replay({"A": 0.125, "B": 0.10}), metrics, stats
    )
    assert ok["passed"] is True
    assert ok["max_target_weight"] == pytest.approx(0.125)
    assert ok["max_target_names"] == 2
    # Downstream book-driven target-symbol difference is recorded, not treated as
    # a transform violation when every per-review check passed.
    downstream = exp.check_invariants(
        _replay(base), _replay({"A": 0.125, "B": 0.10, "C": 0.05}), metrics, stats
    )
    assert downstream["passed"] is True
    assert downstream["downstream_target_symbol_set_differences"] == 1

    transform_added = copy.deepcopy(stats)
    transform_added["symbol_set_violations"] = ["2025-01-02"]
    added = exp.check_invariants(
        _replay(base), _replay({"A": 0.125, "B": 0.10}), metrics, transform_added
    )
    assert added["passed"] is False
    assert "transform_symbol_set_changed" in added["violations"]
    missing_checks = copy.deepcopy(stats)
    missing_checks["symbol_set_unchanged_checks"] = 0
    missing = exp.check_invariants(
        _replay(base), _replay({"A": 0.125, "B": 0.10}), metrics, missing_checks
    )
    assert "symbol_set_check_count_mismatch" in missing["violations"]

    too_heavy = exp.check_invariants(
        _replay(base), _replay({"A": 0.15, "B": 0.10}), metrics, stats
    )
    assert "target_weight_out_of_bounds" in too_heavy["violations"]

    leveraged = exp.check_invariants(
        _replay(base),
        _replay(base),
        {"maximum_invested_pct": 100.5, "minimum_cash_inr": -1.0},
        stats,
    )
    assert "invested_exposure_above_100" in leveraged["violations"]
    assert "negative_cash" in leveraged["violations"]


def test_sanitizer_digest_and_report_renderer() -> None:
    payload = {
        "b": 2,
        "a": 1,
        "path": exp.sanitize_message("error at /secret/root/x", Path("/secret/root")),
    }
    first = exp.canonical_digest(payload)
    second = exp.canonical_digest({"a": 1, "b": 2, "path": payload["path"]})
    assert first == second
    assert payload["path"].startswith("error at <DATA_ROOT>")
    finalized = exp._finalize_payload({"experiment_id": "X", "value": 1})
    assert finalized["payload_sha256"] == exp.canonical_digest(
        {"experiment_id": "X", "value": 1}
    )
    refinalized = exp._finalize_payload(dict(finalized))
    assert refinalized["payload_sha256"] == finalized["payload_sha256"]
    minimal = {
        "experiment_id": "WIN-PYR-01",
        "issue": 638,
        "status": "INSUFFICIENT_EVIDENCE",
        "outcome": "INSUFFICIENT_EVIDENCE",
        "generated_date": "2027-01-02",
        "baseline_revision": "base",
        "prd_commit": "prd",
        "prd_file": "docs/prd/x.md",
        "panel": "corrected_nifty500",
        "window": {"start": "2015-01-01", "end": "2026-12-14", "sessions": 2961},
        "capital_inr": 1_000_000.0,
        "control_profile": "GATE_RANK_NOVOL_PLUS_RETAIN",
        "control_alias": "NOVOL25_RETAIN",
        "rule": {"id": "WIN-PYR-01", "spec": {"version": "v1"}, "spec_sha256": "0"},
        "payload_sha256": "0",
        "control_parity": {
            "passed": False,
            "context_sha256": None,
            "context_data_sha256": None,
            "per_cost": {},
        },
        "failed_gates": ["G0_CONTROL_PARITY"],
    }
    report = exp.render_report(minimal)
    assert "Run stopped before arm evaluation" in report
    assert "WIN-PYR-01" in report


def test_production_module_has_no_forbidden_imports_or_secret_markers() -> None:
    source = MODULE_PATH.read_text(encoding="utf-8")
    tree = ast.parse(source)
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module)
    forbidden = {
        "pickle",
        "unittest",
        "mock",
        "requests",
        "urllib",
        "http",
        "socket",
        "subprocess",
        "ftplib",
        "telnetlib",
    }
    assert not {
        name
        for name in imported
        for bad in forbidden
        if name == bad or name.startswith(f"{bad}.")
    }
    assert "/home/" not in source
    assert "Closes #638" not in source
    assert "Fixes #638" not in source
    assert "Resolves #638" not in source
    fingerprints = exp.source_fingerprints()
    assert set(fingerprints) == set(exp.SOURCE_FILES)
    assert all(
        len(digest) == 64 and all(ch in "0123456789abcdef" for ch in digest)
        for digest in fingerprints.values()
    )
    assert exp._synthetic_causal_probe()["prefix_invariance"] is True
    assert math.isfinite(exp.RULE_SPEC["momentum_threshold_return"])
