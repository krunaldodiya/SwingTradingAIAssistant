"""Phase 3.6-3.8 risk-aware sizing, pooled comparison and financial boundary helpers.

Research-only transforms and validators. No ranking, engine, scheduled-paper,
broker or live behavior is changed.
"""

from __future__ import annotations

import statistics
import time
from collections.abc import Mapping, Sequence
from datetime import date
from math import isfinite, sqrt
from typing import Any

import delivery_costs
import portfolio_research as research
import rotation_allocations as allocation
import selective_pooled as pooled
import stock_selection_research as selection_research

ARM_NAME = "RISK_VOL_TARGET_20"
TRAILING_WINDOW = 20
TARGET_ANNUAL_VOL = 0.20
ANNUALIZATION_SESSIONS = 252
QUALITY_ARTIFACT_FILES = (
    "nifty500_quality_opportunity_audit.json",
    "nifty500_quality_triple_trace.json",
    "nifty500_quality_pdf_replay.json",
)
POOLED_SCHEMA = "selective-sizing-corrected-comparison@v1"
POOLED_STATUS = "EXPLORATORY_RECONSTRUCTED_CORRECTED_HISTORY"
QUALITY_SCOPE = "NIFTY_500"
QUALITY_WINDOW = ["2015-01-01", "2026-12-14"]
QUALITY_STATUS = "INSUFFICIENT_POINT_IN_TIME_COVERAGE"


def day_index(context: Any) -> dict[date, int]:
    days = list(context.days)
    index = {day: i for i, day in enumerate(days)}
    if len(index) != len(days) or any(not isinstance(day, date) for day in days):
        raise ValueError("invalid context session grid")
    return index


def _uncertain_evidence(context: Any) -> Mapping[date, Any]:
    if getattr(context, "panel_kind", "symmetric") != "corrected":
        return {}
    corrected = getattr(context, "corrected_ctx", None)
    if not isinstance(corrected, Mapping):
        raise ValueError("corrected context missing captured inputs")
    inputs = corrected.get("inputs")
    if not isinstance(inputs, tuple) or len(inputs) != 10:
        raise ValueError("corrected context inputs malformed")
    uncertain = inputs[8]
    if uncertain is None:
        return {}
    if not isinstance(uncertain, Mapping):
        raise ValueError("corrected context uncertain evidence malformed")
    return uncertain


def _adjusted_closes(
    context: Any, symbol: str, span: Sequence[date]
) -> list[float] | None:
    features = getattr(context, "features", None)
    if not isinstance(features, (tuple, list)) or not features:
        return None
    series_map = features[0]
    if not isinstance(series_map, Mapping):
        return None
    series = series_map.get(symbol)
    if series is None:
        return None
    end_position = series.date_to_idx.get(span[-1])
    if end_position is None or end_position < len(span) - 1:
        return None
    bars = series.bars[end_position - len(span) + 1 : end_position + 1]
    if len(bars) != len(span):
        return None
    if any(
        getattr(bar, "session", None) != expected
        for bar, expected in zip(bars, span, strict=True)
    ):
        return None
    closes: list[float] = []
    for bar in bars:
        try:
            close = float(bar.close)
        except (AttributeError, TypeError, ValueError):
            return None
        if not isfinite(close) or close <= 0:
            return None
        closes.append(close)
    return closes


def trailing_returns(
    context: Any,
    index: Mapping[date, int],
    symbol: str,
    day: date,
    *,
    window: int = TRAILING_WINDOW,
) -> list[float] | None:
    """Twenty aligned adjusted-close simple returns ending at review close T."""
    days = context.days
    idx = index.get(day)
    if idx is None or idx < window:
        return None
    span = days[idx - window : idx + 1]
    uncertain = _uncertain_evidence(context)
    if any(symbol in (uncertain.get(span_day) or ()) for span_day in span):
        return None
    closes = _adjusted_closes(context, symbol, span)
    if closes is None or len(closes) != window + 1:
        return None
    returns: list[float] = []
    for previous, current in zip(closes[:-1], closes[1:], strict=True):
        value = current / previous - 1.0
        if not isfinite(value) or value <= -1.0:
            return None
        returns.append(value)
    return returns


def annualized_volatility(
    context: Any,
    index: Mapping[date, int],
    symbol: str,
    day: date,
    *,
    window: int = TRAILING_WINDOW,
) -> float | None:
    returns = trailing_returns(context, index, symbol, day, window=window)
    if returns is None:
        return None
    value = statistics.pstdev(returns) * sqrt(ANNUALIZATION_SESSIONS)
    return value if isfinite(value) and value >= 0 else None


def new_transform_stats() -> dict[str, Any]:
    return {
        "reviews": 0,
        "triggers": 0,
        "changed_days": [],
        "unavailable_history": 0,
        "zero_volatility": 0,
        "by_year": {},
    }


def apply_risk_scaling(
    result: dict[str, float],
    context: Any,
    index: Mapping[date, int],
    day: date,
    stats: dict[str, Any],
) -> None:
    for symbol in sorted(result):
        weight = float(result[symbol])
        if not isfinite(weight) or weight <= 0:
            continue
        volatility = annualized_volatility(context, index, symbol, day)
        if volatility is None:
            stats["unavailable_history"] += 1
            continue
        if volatility <= 0:
            stats["zero_volatility"] += 1
            continue
        scale = min(1.0, TARGET_ANNUAL_VOL / volatility)
        new_weight = weight * scale
        if new_weight < weight and isfinite(new_weight):
            result[symbol] = new_weight
            stats["triggers"] += 1


def build_review_transform(
    base_review: Any,
    context: Any,
    index: Mapping[date, int],
) -> Any:
    stats = new_transform_stats()

    def review(day: date, book: dict[str, int], weights: dict[str, float]) -> Any:
        stats["reviews"] += 1
        base_result = dict(base_review(day, book, weights) or {})
        result = dict(base_result)
        triggers_before = stats["triggers"]
        apply_risk_scaling(result, context, index, day, stats)
        new_triggers = stats["triggers"] - triggers_before
        if new_triggers:
            year = str(day.year)
            stats["by_year"][year] = stats["by_year"].get(year, 0) + new_triggers
        if result != base_result:
            stats["changed_days"].append(str(day))
        return result

    review.counts = getattr(base_review, "counts", None)  # type: ignore[attr-defined]
    review.record = getattr(base_review, "record", None)  # type: ignore[attr-defined]
    review.transform_stats = stats  # type: ignore[attr-defined]
    return review


def run_risk_portfolio(
    context: Any, *, cost_bps: int
) -> tuple[allocation.ReplayResult, dict[str, Any]]:
    extra = allocation.EXTRA_BY_COST[cost_bps]
    flags = context.trigger_flags[cost_bps]
    spec = allocation.variant_spec(4)
    days = context.days
    (
        panel_run,
        features,
        _orders,
        actions,
        locks,
        blocked,
        announced,
        transfers,
        bonus,
        _,
    ) = allocation._selected_context_data(context, days)
    started = time.perf_counter()
    fills: list[tuple[Any, ...]] = []
    terminal: dict[str, Any] = {}
    events: list[dict[str, Any]] = []
    review_log: list[dict[str, Any]] = []
    with allocation.phase_context(spec.phases) as phases:
        schedule = research.daily_rank_first_schedule(days)
        base_review = pooled.make_selective_review(
            context.regimes,
            context.rankings,
            context.indices,
            context.sectors,
            flags,
            announced=context.announced if context.panel_kind == "corrected" else None,
        )
        transform = build_review_transform(base_review, context, day_index(context))

        def review(day: date, book: dict[str, int], weights: dict[str, float]) -> Any:
            result = transform(day, book, weights)
            if len(review_log) < 20000:
                review_log.append(
                    {
                        "day": day,
                        "book": dict(book),
                        "input_weights": dict(weights),
                        "target_weights": dict(result),
                        "target_exposure": float(sum(result.values())),
                    }
                )
            return result

        review.counts = base_review.counts  # type: ignore[attr-defined]
        review.record = base_review.record  # type: ignore[attr-defined]
        execution: Any = delivery_costs.DeliveryExecution(
            fills, context.security_ids, extra_bps=extra
        )
        if context.panel_kind == "corrected":
            capacity: Any = allocation.corrected.capacity
            budget: Any = capacity.AuditedBudget(context.prior_reference)
            guard: Any = capacity.VerifiedMarks(
                context.marks or {}, context.verified or {}
            )
            extra_kwargs: dict[str, Any] = {
                "gap_marks": guard,
                "delivery_capacity_v2": True,
            }
        else:
            budget = selection_research.precommitted.LiquidityBudget(
                context.prior_reference, 0.005
            )
            guard = None
            extra_kwargs = {"delivery_capacity_v2": False}
        curve, fills = research.matrix_account(
            panel_run,
            features,
            {},
            context.orders,
            "breadth_buffer",
            0,
            allocation.CAPITAL,
            actions,
            locks,
            entry_blocked=blocked,
            announced_exits=announced if context.panel_kind == "corrected" else None,
            liquidity=budget,
            reserve_by_rank=True,
            whole_shares=True,
            terminal_state=terminal,
            position_transfers=transfers if context.panel_kind == "corrected" else None,
            bonus_trade_restrictions=bonus,
            selection_events=events,
            review_schedule=schedule,
            rebalance_weights=review,
            delivery_execution=execution,
            **extra_kwargs,
        )
    replay = allocation.ReplayResult(
        allocations=4,
        variant="Rotation-4",
        cost_bps=cost_bps,
        extra_round_trip_bps=extra,
        gross=False,
        year=None,
        days=list(days),
        curve=list(curve),
        fills=list(fills),
        review=base_review,
        selection_events=events,
        terminal=terminal,
        budget=budget,
        elapsed_s=time.perf_counter() - started,
        phases=phases,
        review_record=dict(getattr(base_review, "record", {})),
        review_counts=dict(getattr(base_review, "counts", {})),
        guard=guard,
        execution=execution,
        review_targets=review_log,
    )
    return replay, transform.transform_stats


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def _finite(value: Any) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and isfinite(float(value))
    )


def _comparison_metrics(
    record: Mapping[str, Any], *, cost_bps: int, label: str
) -> dict[str, Any]:
    _require(isinstance(record, Mapping), f"{label}: missing result record")
    recovery = record.get("recovery")
    utilization = record.get("utilization")
    _require(isinstance(recovery, Mapping), f"{label}: missing recovery")
    _require(isinstance(utilization, Mapping), f"{label}: missing utilization")
    annual = record.get("annual_return_pct")
    _require(isinstance(annual, Mapping), f"{label}: missing annual returns")
    for key in (
        "ending_equity_inr",
        "net_cagr_pct",
        "win_rate_pct",
        "max_drawdown_pct",
        "mean_exposure_pct",
        "median_exposure_pct",
        "fees_inr",
        "turnover_inr",
        "closed_round_trips",
    ):
        _require(_finite(record.get(key)), f"{label}: non-finite {key}")
    for key in (
        "peak",
        "trough",
        "recovery",
        "peak_to_recovery_sessions",
        "trough_to_recovery_sessions",
        "max_drawdown_pct",
    ):
        _require(key in recovery, f"{label}: recovery missing {key}")
    return {
        "cost_bps": cost_bps,
        "ending_equity_inr": float(record["ending_equity_inr"]),
        "net_cagr_pct": float(record["net_cagr_pct"]),
        "win_rate_pct": float(record["win_rate_pct"]),
        "max_drawdown_pct": float(record["max_drawdown_pct"]),
        "mean_exposure_pct": float(record["mean_exposure_pct"]),
        "median_exposure_pct": float(record["median_exposure_pct"]),
        "sessions_95_100_pct": float(
            utilization.get("closes_in_95_100_share_pct", 0.0)
        ),
        "fees_inr": float(record["fees_inr"]),
        "turnover_inr": float(record["turnover_inr"]),
        "closed_round_trips": int(record["closed_round_trips"]),
        "fill_count": int(record.get("fill_count", 0)),
        "drawdown_peak": str(recovery["peak"]),
        "drawdown_trough": str(recovery["trough"]),
        "drawdown_recovery": recovery["recovery"],
        "drawdown_peak_to_recovery_sessions": recovery["peak_to_recovery_sessions"],
        "drawdown_trough_to_recovery_sessions": recovery["trough_to_recovery_sessions"],
        "annual_return_pct": {str(k): float(v) for k, v in annual.items()},
        "nav_sha256": str(record.get("nav_sha256", "")),
        "fills_sha256": str(record.get("fills_sha256", "")),
    }


def validate_pooled_evidence(
    artifact: Mapping[str, Any],
    retained_baseline: Mapping[str, Mapping[str, Any]],
) -> dict[str, Any]:
    """Validate and summarize matched retained corrected pooled evidence."""
    _require(isinstance(artifact, Mapping), "invalid pooled evidence payload")
    _require(artifact.get("schema") == POOLED_SCHEMA, "invalid pooled schema")
    _require(artifact.get("status") == POOLED_STATUS, "invalid pooled status")
    _require(artifact.get("window") == QUALITY_WINDOW, "invalid pooled window")
    _require(artifact.get("sessions") == 2961, "invalid pooled sessions")
    _require(artifact.get("starting_cash_inr") == 1_000_000, "invalid pooled capital")
    _require(artifact.get("cost_levels_bps") == [0, 25], "invalid pooled costs")
    _require(artifact.get("universes") == ["NIFTY_500"], "invalid pooled universe")
    arms = artifact.get("arms") or []
    _require(
        "selective-sizing-pooled" in arms and "selective-sizing-rotating" in arms,
        "pooled arms missing",
    )
    results = artifact.get("results")
    _require(isinstance(results, Mapping), "missing pooled results")
    universe = results.get("NIFTY_500")
    _require(isinstance(universe, Mapping), "missing pooled NIFTY_500 results")
    pairs: dict[str, Any] = {}
    for cost_bps, extra in ((25, "0"), (50, "25")):
        key = str(cost_bps)
        baseline = _comparison_metrics(
            universe.get(f"selective-sizing-rotating@{extra}"),
            cost_bps=cost_bps,
            label=f"rotating {cost_bps}",
        )
        pooled_row = _comparison_metrics(
            universe.get(f"selective-sizing-pooled@{extra}"),
            cost_bps=cost_bps,
            label=f"pooled {cost_bps}",
        )
        retained = retained_baseline[key]
        _require(
            baseline["nav_sha256"] == retained.get("nav_sha256")
            and baseline["fills_sha256"] == retained.get("fills_sha256"),
            f"retained rotating hashes differ at {cost_bps} bps",
        )
        _require(
            abs(baseline["ending_equity_inr"] - float(retained["ending_equity_inr"]))
            <= 0.01
            and abs(baseline["net_cagr_pct"] - float(retained["net_cagr_pct"])) <= 0.01
            and abs(baseline["win_rate_pct"] - float(retained["win_rate_pct"])) <= 0.01
            and abs(baseline["max_drawdown_pct"] - float(retained["max_drawdown_pct"]))
            <= 0.01,
            f"retained rotating metrics differ at {cost_bps} bps",
        )
        pairs[key] = {"rotating": baseline, "pooled": pooled_row}
    return {
        "source_file": "selective_sizing_corrected_comparison_v1.json",
        "schema": POOLED_SCHEMA,
        "status": POOLED_STATUS,
        "window": QUALITY_WINDOW,
        "sessions": 2961,
        "universes": ["NIFTY_500"],
        "comparison_mode": "RETAINED_CORRECTED_FULL_ACCOUNT_EVIDENCE_NOT_RERUN",
        "cost_mapping": {
            "25": "artifact extra_round_trip_bps=0",
            "50": "artifact extra_round_trip_bps=25",
        },
        "exposure_matching": "same capital, dates, marks, ranks, tariffs, caps and costs; actual exposure reported, not forcibly equalized",
        "pairs": pairs,
    }


def validate_quality_evidence(
    artifacts: Mapping[str, Mapping[str, Any]],
) -> dict[str, Any]:
    """Validate retained company-financial coverage evidence as separate boundary."""
    summaries = []
    for name in QUALITY_ARTIFACT_FILES:
        artifact = artifacts.get(name)
        _require(isinstance(artifact, Mapping), f"missing quality artifact: {name}")
        _require(artifact.get("scope") == QUALITY_SCOPE, f"{name}: invalid scope")
        _require(artifact.get("window") == QUALITY_WINDOW, f"{name}: invalid window")
        coverage = artifact.get("quality_coverage")
        _require(isinstance(coverage, Mapping), f"{name}: missing quality coverage")
        _require(
            coverage.get("status") == QUALITY_STATUS,
            f"{name}: unexpected coverage status",
        )
        _require(artifact.get("coverage_only") is True, f"{name}: coverage_only")
        annual = coverage.get("annual")
        _require(isinstance(annual, Mapping) and annual, f"{name}: missing annual")
        momentum = quality = triple = blocked = 0
        for year, row in sorted(annual.items()):
            _require(str(year).isdigit(), f"{name}: invalid year")
            _require(isinstance(row, Mapping), f"{name}: invalid year row")
            for key in ("momentum_opportunities", "quality_opportunities"):
                value = row.get(key)
                _require(
                    isinstance(value, int) and not isinstance(value, bool),
                    f"{name}: invalid {key}",
                )
            momentum += int(row["momentum_opportunities"])
            quality += int(row["quality_opportunities"])
            triple += int(row.get("triple_AVAILABLE", 0))
            blocked += int(row.get("blocked_rank_dates", 0))
        if name.endswith("pdf_replay.json"):
            _require(quality == triple, f"{name}: quality/triple mismatch")
        summaries.append(
            {
                "file": name,
                "scope": QUALITY_SCOPE,
                "window": QUALITY_WINDOW,
                "status": QUALITY_STATUS,
                "coverage_only": True,
                "momentum_opportunities": momentum,
                "quality_opportunities": quality,
                "triple_available": triple,
                "blocked_rank_dates": blocked,
                "limitations": artifact.get("limitations"),
            }
        )
    return {
        "decision": "KEEP_SEPARATE_NO_ACTIVE_FINANCIAL_ARM_INSUFFICIENT_POINT_IN_TIME_COVERAGE",
        "active_swing_scoring_uses_financial_evidence": False,
        "new_financial_arm_run": False,
        "artifacts": summaries,
        "v5_gate": {
            "issue": 560,
            "revisited": False,
            "status": "NOT_REVISITED_VALIDATION_UNRESOLVED_ISSUE_OPEN",
            "reason": "V5 failed validation remains unresolved; Phase 3.8 records the gate without changing V5 or running a V5 arm.",
        },
    }
