#!/usr/bin/env python3
"""Portable read-only runner for exact BASELINE_R4 and NOVOL25_RETAIN parity.

This runner reconstructs the corrected Nifty 500 Rotation-4 panel from a
caller-supplied ``--data-root`` and replays both frozen controls at 25 and
50 bps.  It prints deterministic JSON summary hashes for NAV, fills and
ordered review decisions, and compares them with retained expected hashes when
available.  It never writes into the data root, never touches broker/paper
state and contains no hardcoded private paths.

The optional ``polars`` dependency and private OHLCV data are reported
explicitly when absent.  Use ``--expected-controls PATH`` to supply full
expected hashes (including decisions) for strict verification.
"""

from __future__ import annotations

import argparse
import copy
import datetime as dt
import hashlib
import json
import math
import statistics
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, Final

ROOT = Path(__file__).resolve().parents[2]
for _path in (ROOT, ROOT / "src", ROOT / "research" / "rotation_challenger"):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

SCHEMA = "reference-parity-runner@v1"
KERNEL_CONTRACT = "reference-parity-novol25@v1"
WINDOW_START = dt.date(2015, 1, 1)
WINDOW_END = dt.date(2026, 12, 14)
EXPECTED_SESSIONS = 2961
CAPITAL_INR = 1_000_000.0

PROFILE_BASELINE = "BASELINE_R4"
PROFILE_NOVOL = "NOVOL25_RETAIN"
SUPPORTED_PROFILES: Final[tuple[str, ...]] = (PROFILE_BASELINE, PROFILE_NOVOL)
PROFILE_ALIASES: Final[dict[str, str]] = {
    "BASELINE_R4": PROFILE_BASELINE,
    "NOVOL25_RETAIN": PROFILE_NOVOL,
    "GATE_RANK_NOVOL_PLUS_RETAIN": PROFILE_NOVOL,
}

# Full retained corrected-panel baseline and frozen NOVOL25_RETAIN hashes.
DEFAULT_EXPECTED_CONTROLS: Final[dict[str, dict[str, dict[str, str]]]] = {
    PROFILE_BASELINE: {
        "25": {
            "nav_sha256": (
                "cc12a6a1ad9b2e6e667c784cba4ee3ba922c29435b281da23b5de4d0c070f494"
            ),
            "fills_sha256": (
                "95ca2c9262e65ec379fc71cef0fb4a7dd7e83003d471a7b78d078e05c30a59de"
            ),
        },
        "50": {
            "nav_sha256": (
                "5e81465e04cf462310f8a2256da9876837dadbed9c9ecedbfb4e71e63c7d5037"
            ),
            "fills_sha256": (
                "24f7174c67911318ffc8d3b79ecee397967a1450bd9632157e039cae0981fc6b"
            ),
        },
    },
    PROFILE_NOVOL: {
        "25": {
            "nav_sha256": (
                "1f23f68574c31c74bf017b873342175f70c8241fa6cc182b25d68b93ef67f7b4"
            ),
            "fills_sha256": (
                "9e63e2e70f5b96a33f325ae05f4901a8814dd3068b7e8b15fef5952d649a88a4"
            ),
        },
        "50": {
            "nav_sha256": (
                "843d8751b389526036ab868bd0ee8264215e431d5f652bb696e036f7a0283434"
            ),
            "fills_sha256": (
                "1475a5a763917efe12b2ed1aaa67f16172d9c7daecbe9a350368cf4b0ef6c71b"
            ),
        },
    },
}


def _canonical_json(payload: Any) -> str:
    return json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
        ensure_ascii=True,
    )


def _canonical_digest(payload: Any) -> str:
    return hashlib.sha256(_canonical_json(payload).encode("utf-8")).hexdigest()


def _json_safe(value: Any) -> Any:
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, (dt.date, dt.datetime)):
        return value.isoformat()
    if isinstance(value, Mapping):
        return {
            str(key): _json_safe(item)
            for key, item in sorted(value.items(), key=lambda pair: str(pair[0]))
        }
    if isinstance(value, (list, tuple, set, frozenset)):
        return [_json_safe(item) for item in value]
    return repr(value)


def normalize_profile(name: str) -> str:
    normalized = PROFILE_ALIASES.get(name)
    if normalized is None:
        raise ValueError(f"unsupported reference profile: {name}")
    return normalized


def normalize_costs(values: Sequence[int]) -> tuple[int, ...]:
    costs: list[int] = []
    for value in values:
        if value not in {25, 50}:
            raise ValueError(f"unsupported cost profile: {value}")
        if value not in costs:
            costs.append(value)
    if not costs:
        raise ValueError("at least one cost profile is required")
    return tuple(sorted(costs))


def inspect_environment(data_root: Path | None) -> dict[str, Any]:
    """Report optional Polars and private OHLCV availability without raising."""
    import polars_backtest_kernel as kernel  # noqa: PLC0415 - optional dependency metadata

    metadata = kernel.polars_engine_metadata()
    root = None if data_root is None else Path(data_root)
    root_present = bool(root is not None and root.is_dir())
    adjusted_present = bool(root_present and (root / "adjusted_daily").is_dir())
    parquet_count = 0
    if adjusted_present and root is not None:
        adjusted_root = root / "adjusted_daily"
        parquet_count = sum(
            1
            for pattern in (
                "provider=*/req=*/data.parquet",
                "provider=*/request=*/data.parquet",
            )
            for _ in adjusted_root.glob(pattern)
        )
    missing: list[str] = []
    if not metadata["polars_available"]:
        missing.append("OPTIONAL_POLARS_DEPENDENCY")
    if data_root is None:
        missing.append("PRIVATE_DATA_ROOT_NOT_PROVIDED")
    elif not root_present:
        missing.append("PRIVATE_DATA_ROOT_ABSENT")
    elif not adjusted_present or parquet_count == 0:
        missing.append("PRIVATE_ADJUSTED_OHLCV_ABSENT")
    return {
        "polars_available": bool(metadata["polars_available"]),
        "polars_version": metadata["polars_version"],
        "kernel_version": metadata["kernel_version"],
        "ranking_contract_version": metadata["ranking_contract_version"],
        "data_root_present": root_present,
        "adjusted_daily_present": adjusted_present,
        "adjusted_daily_parquet_files": parquet_count,
        "missing_components": missing,
    }


def load_expected_controls(  # noqa: C901 - closed expected-hash schema
    path: Path | None,
) -> dict[str, dict[str, dict[str, Any]]]:
    """Return expected hash specs, optionally overriding documented defaults."""
    expected: dict[str, dict[str, dict[str, Any]]] = copy.deepcopy(
        DEFAULT_EXPECTED_CONTROLS
    )
    if path is None:
        return expected
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(raw, Mapping):
        raise ValueError("expected controls file must be a JSON object")
    for raw_profile, by_cost in raw.items():
        profile = normalize_profile(str(raw_profile))
        if not isinstance(by_cost, Mapping):
            raise ValueError(f"expected controls for {profile} must be an object")
        target = expected.setdefault(profile, {})
        for raw_cost, spec in by_cost.items():
            cost = str(int(raw_cost)) if str(raw_cost).isdigit() else str(raw_cost)
            if cost not in {"25", "50"}:
                raise ValueError(f"unsupported expected cost profile: {cost}")
            if not isinstance(spec, Mapping):
                raise ValueError(f"expected spec for {profile}@{cost} invalid")
            merged = dict(target.get(cost, {}))
            for key, value in spec.items():
                if key not in {
                    "nav_sha256",
                    "fills_sha256",
                    "decisions_sha256",
                    "nav_sha256_prefix",
                    "fills_sha256_prefix",
                    "decisions_sha256_prefix",
                }:
                    raise ValueError(f"unsupported expected hash field: {key}")
                if not isinstance(value, str) or not value:
                    raise ValueError(f"invalid expected hash value for {key}")
                merged[key] = value
            target[cost] = merged
    return expected


def _expected_field_verdict(
    actual: str, expected: Mapping[str, Any], field: str
) -> bool | None:
    exact_key = field
    prefix_key = f"{field}_prefix"
    if exact_key in expected:
        return actual == expected[exact_key]
    if prefix_key in expected:
        return actual.startswith(str(expected[prefix_key]))
    return None


def decision_digest(review_targets: Sequence[Mapping[str, Any]]) -> str:
    """Canonical digest of ordered review decisions (book, inputs and targets)."""
    rows = [
        {
            "day": _json_safe(row.get("day")),
            "book": _json_safe(row.get("book")),
            "input_weights": _json_safe(row.get("input_weights")),
            "target_weights": _json_safe(row.get("target_weights")),
            "target_exposure": _json_safe(row.get("target_exposure")),
        }
        for row in review_targets
    ]
    return _canonical_digest(rows)


def summarize_replay(
    context: Any,
    replay: Any,
    *,
    profile: str,
    cost_bps: int,
    expected: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Compute deterministic NAV/fill/decision hashes and compare expectations."""
    import portfolio_research as research  # noqa: PLC0415 - research engine helper

    nav_sha = research.paper_digest(list(replay.curve))
    fills_sha = research.paper_digest([[str(day), *row] for day, *row in replay.fills])
    decisions_sha = decision_digest(getattr(replay, "review_targets", ()))
    hashes = {
        "nav_sha256": nav_sha,
        "fills_sha256": fills_sha,
        "decisions_sha256": decisions_sha,
    }
    checks: dict[str, bool | None] = {}
    for field, actual in hashes.items():
        checks[field] = (
            None
            if expected is None
            else _expected_field_verdict(actual, expected, field)
        )
    unchecked = sorted(field for field, verdict in checks.items() if verdict is None)
    mismatches = sorted(field for field, verdict in checks.items() if verdict is False)
    if mismatches:
        parity_status = "PARITY_MISMATCH"
    elif unchecked:
        parity_status = "HASHES_RECORDED"
    else:
        parity_status = "PARITY_VERIFIED"
    return {
        "profile": profile,
        "cost_bps": cost_bps,
        "window": {
            "start": str(replay.days[0]) if replay.days else None,
            "end": str(replay.days[-1]) if replay.days else None,
            "sessions": len(replay.days),
        },
        "capital_inr": CAPITAL_INR,
        "ending_equity_inr": float(replay.curve[-1]) if replay.curve else None,
        "fill_count": len(replay.fills),
        "decision_count": len(getattr(replay, "review_targets", ())),
        "hashes": hashes,
        "expected_checks": checks,
        "unchecked_fields": unchecked,
        "mismatched_fields": mismatches,
        "parity_status": parity_status,
        "context_sha256": getattr(context, "context_sha256", None),
        "context_data_sha256": getattr(context, "data_sha256", None),
    }


def _mid_percentiles(values: Mapping[str, float]) -> dict[str, float]:
    items = sorted(values.items(), key=lambda kv: kv[1])
    n = len(items)
    if n == 0:
        return {}
    if n == 1:
        return {items[0][0]: 0.5}
    out: dict[str, float] = {}
    i = 0
    while i < n:
        j = i
        while j + 1 < n and items[j + 1][1] == items[i][1]:
            j += 1
        pct = ((i + j) / 2.0) / (n - 1)
        for k in range(i, j + 1):
            out[items[k][0]] = pct
        i = j + 1
    return out


def _bar_ohlcv(bar: Any) -> tuple[float, float, float, float, float] | None:
    try:
        o, h, lo, c, v = (
            float(bar.open),
            float(bar.high),
            float(bar.low),
            float(bar.close),
            float(bar.volume),
        )
    except (AttributeError, TypeError, ValueError):
        return None
    if not all(math.isfinite(x) for x in (o, h, lo, c, v)):
        return None
    if c <= 0 or h < lo or v < 0:
        return None
    return o, h, lo, c, v


def _novol25_uncertain(context: Any) -> Mapping[Any, Any]:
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


def _novol25_compute_features(  # noqa: C901 - frozen feature contract
    series_map: Mapping[str, Any],
    days: list[dt.date],
    idx: int,
    symbol: str,
    uncertain: Mapping[dt.date, Any],
) -> dict[str, float] | None:
    if idx < 100:
        return None
    series = series_map.get(symbol)
    if series is None:
        return None
    day = days[idx]
    end_pos = series.date_to_idx.get(day)
    if end_pos is None or end_pos < 100:
        return None
    recent_span = days[idx - 39 : idx + 1]
    if any(symbol in (uncertain.get(d) or ()) for d in recent_span):
        return None
    bars = series.bars[end_pos - 99 : end_pos + 1]
    if len(bars) != 100:
        return None
    if bars[-1].session != day or bars[-40].session != days[idx - 39]:
        return None
    parsed: list[tuple[float, float, float, float, float]] = []
    for bar in bars:
        row = _bar_ohlcv(bar)
        if row is None:
            return None
        parsed.append(row)
    closes = [r[3] for r in parsed]
    highs = [r[1] for r in parsed]
    lows = [r[2] for r in parsed]
    last_close = closes[-1]
    sma100 = sum(closes) / 100.0
    ret20 = last_close / closes[-21] - 1.0
    weekly = (
        1.0
        if (last_close > sma100 and ret20 > 0)
        else (0.5 if last_close > sma100 else 0.0)
    )
    clvs = [(c - lo) / (h - lo) for _o, h, lo, c, _v in parsed[-5:] if h > lo]
    if not clvs:
        return None
    candle = sum(clvs) / len(clvs)
    ranges20 = [highs[k] - lows[k] for k in range(-21, -1)]
    med_range20 = statistics.median(ranges20)
    if med_range20 <= 0:
        return None
    prior_high20 = max(highs[-21:-1])
    ext_range = (last_close - prior_high20) / med_range20
    extension = max(0.0, min(1.0, 1.0 - max(0.0, ext_range) / 2.0))
    risk_neg_vol = -((sum(ranges20) / 20.0) / last_close)
    return {
        "weekly": weekly,
        "candle": candle,
        "extension": extension,
        "risk_neg_vol": risk_neg_vol,
    }


def _novol25_rankings(context: Any) -> dict[int, list[str]]:  # noqa: C901 - frozen ranking contract
    """Reproduce the frozen NOVOL25_RETAIN ranking math exactly."""
    days = list(context.days)
    series_map = context.features[0]
    uncertain = _novol25_uncertain(context)
    cache: dict[
        int, tuple[list[str], dict[str, dict[str, float]], dict[str, float]]
    ] = {}
    for idx in range(len(days)):
        base_list = list(context.rankings.get(idx, []) or [])
        if not base_list:
            cache[idx] = ([], {}, {})
            continue
        feats: dict[str, dict[str, float]] = {}
        for sym in base_list:
            feature = _novol25_compute_features(series_map, days, idx, sym, uncertain)
            if feature is not None:
                feats[sym] = feature
        risk_pct = _mid_percentiles({sym: feats[sym]["risk_neg_vol"] for sym in feats})
        cache[idx] = (base_list, feats, risk_pct)
    rankings: dict[int, list[str]] = {}
    gate_weight = 0.25
    for idx, (base_list, feats, risk_pct) in cache.items():
        if not base_list:
            rankings[idx] = []
            continue
        top20 = base_list[:20]
        rest = base_list[20:]
        m = len(top20)
        q_raw = {
            sym: (
                feats[sym]["weekly"]
                + feats[sym]["candle"]
                + feats[sym]["extension"]
                + risk_pct[sym]
            )
            / 4.0
            for sym in top20
            if sym in feats
        }
        q_pct = _mid_percentiles(q_raw)
        top20_idx = {sym: pos for pos, sym in enumerate(top20)}
        if m == 1:
            rankings[idx] = list(top20) + rest
            continue
        scores = {
            sym: (1.0 - gate_weight) * (1.0 - pos / (m - 1))
            + gate_weight * q_pct.get(sym, 1.0 - pos / (m - 1))
            for pos, sym in enumerate(top20)
        }
        rankings[idx] = (
            sorted(top20, key=lambda sym: (-scores[sym], top20_idx[sym])) + rest
        )
    return rankings


def _run_novol25_replay(  # noqa: C901 - mirrors frozen Rotation-4 review loop
    context: Any,
    rankings: Mapping[int, list[str]],
    *,
    flags: Mapping[dt.date, bool],
    cost_bps: int,
) -> Any:
    """Run the frozen Rotation-4 account with NOVOL25 reranking + retention."""
    import delivery_costs  # noqa: PLC0415 - research engine helpers loaded on demand
    import phase3_exit_retention as exit_retention  # noqa: PLC0415 - frozen retention transform
    import portfolio_research as research  # noqa: PLC0415 - research engine
    import rotation_allocations as allocation  # noqa: PLC0415 - research engine
    import selective_pooled as pooled  # noqa: PLC0415 - frozen review contract

    days = list(context.days)
    extra = allocation.EXTRA_BY_COST[cost_bps]
    spec = allocation.variant_spec(4)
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
    idx_map = exit_retention.day_index(context)
    fills: list[tuple[Any, ...]] = []
    terminal: dict[str, Any] = {}
    events: list[dict[str, Any]] = []
    review_log: list[dict[str, Any]] = []

    class _RankView:
        def __getattr__(self, name: str) -> Any:
            return getattr(context, name)

        @property
        def rankings(self) -> Mapping[int, list[str]]:
            return rankings

    with allocation.phase_context(spec.phases) as phases:
        schedule = research.daily_rank_first_schedule(days)
        base_review = pooled.make_selective_review(
            context.regimes,
            rankings,
            context.indices,
            context.sectors,
            flags,
            announced=context.announced if context.panel_kind == "corrected" else None,
        )
        retain_fn = exit_retention.build_review_transform(
            base_review,
            _RankView(),
            idx_map,
            "RETAIN_TOP20_REPLACEMENT",
        )

        def review(
            day: dt.date, book: dict[str, int], weights: dict[str, float]
        ) -> Any:
            result = dict(retain_fn(day, book, weights) or {})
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

        review.counts = getattr(base_review, "counts", None)  # type: ignore[attr-defined]
        review.record = getattr(base_review, "record", None)  # type: ignore[attr-defined]
        execution: Any = delivery_costs.DeliveryExecution(
            fills, context.security_ids, extra_bps=extra
        )
        capacity: Any = allocation.corrected.capacity
        budget = capacity.AuditedBudget(context.prior_reference)
        guard = capacity.VerifiedMarks(context.marks or {}, context.verified or {})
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
            announced_exits=announced,
            liquidity=budget,
            reserve_by_rank=True,
            whole_shares=True,
            terminal_state=terminal,
            position_transfers=transfers,
            bonus_trade_restrictions=bonus,
            selection_events=events,
            review_schedule=schedule,
            rebalance_weights=review,
            delivery_execution=execution,
            gap_marks=guard,
            delivery_capacity_v2=True,
        )
    return allocation.ReplayResult(
        allocations=4,
        variant="Rotation-4",
        cost_bps=cost_bps,
        extra_round_trip_bps=extra,
        gross=False,
        year=None,
        days=days,
        curve=list(curve),
        fills=list(fills),
        review=base_review,
        selection_events=events,
        terminal=terminal,
        budget=budget,
        elapsed_s=0.0,
        phases=phases,
        review_record=dict(getattr(base_review, "record", {})),
        review_counts=dict(getattr(base_review, "counts", {})),
        guard=guard,
        execution=execution,
        review_targets=review_log,
    )


def _run_reference_controls(
    data_root: Path,
    profiles: Sequence[str],
    costs: Sequence[int],
    expected: Mapping[str, Mapping[str, Mapping[str, Any]]],
) -> dict[str, Any]:
    import rotation_allocations as allocation  # noqa: PLC0415 - research engine

    context = allocation.corrected_context(data_root)
    first_day = context.days[0] if context.days else None
    last_day = context.days[-1] if context.days else None
    if (
        first_day != WINDOW_START
        or last_day != WINDOW_END
        or len(context.days) != EXPECTED_SESSIONS
    ):
        return {
            "schema": SCHEMA,
            "status": "WINDOW_MISMATCH",
            "expected_window": {
                "start": WINDOW_START.isoformat(),
                "end": WINDOW_END.isoformat(),
                "sessions": EXPECTED_SESSIONS,
            },
            "actual_window": {
                "start": None if first_day is None else first_day.isoformat(),
                "end": None if last_day is None else last_day.isoformat(),
                "sessions": len(context.days),
            },
            "parity": {},
        }
    for cost_bps in costs:
        metrics, flags, diagnostics, ref_curve = allocation.compute_daily_reference(
            context, cost_bps
        )
        context.daily_reference_metrics[cost_bps] = metrics
        context.trigger_flags[cost_bps] = flags
        context.trigger_diagnostics[cost_bps] = diagnostics
        context.daily_reference_curves[cost_bps] = ref_curve

    novol_rankings = _novol25_rankings(context) if PROFILE_NOVOL in profiles else None
    parity: dict[str, dict[str, Any]] = {}
    for profile in profiles:
        profile_expected = expected.get(profile, {})
        parity[profile] = {}
        for cost_bps in costs:
            flags = context.trigger_flags[cost_bps]
            if profile == PROFILE_BASELINE:
                replay = allocation.run_variant(
                    context, 4, cost_bps=cost_bps, flags=flags
                )
            else:
                if novol_rankings is None:
                    raise ValueError("NOVOL rankings missing")
                replay = _run_novol25_replay(
                    context,
                    novol_rankings,
                    flags=flags,
                    cost_bps=cost_bps,
                )
            parity[profile][str(cost_bps)] = summarize_replay(
                context,
                replay,
                profile=profile,
                cost_bps=cost_bps,
                expected=profile_expected.get(str(cost_bps)),
            )
    statuses = {
        row["parity_status"] for by_cost in parity.values() for row in by_cost.values()
    }
    if "PARITY_MISMATCH" in statuses:
        status = "PARITY_MISMATCH"
    elif statuses == {"PARITY_VERIFIED"}:
        status = "PARITY_VERIFIED"
    else:
        status = "HASHES_RECORDED"
    return {
        "schema": SCHEMA,
        "status": status,
        "kernel_contract": KERNEL_CONTRACT,
        "window": {
            "start": WINDOW_START.isoformat(),
            "end": WINDOW_END.isoformat(),
            "sessions": EXPECTED_SESSIONS,
        },
        "context_sha256": context.context_sha256,
        "context_data_sha256": context.data_sha256,
        "parity": parity,
    }


def _sanitize_error(exc: Exception, data_root: Path | None) -> str:
    message = f"{type(exc).__name__}: {exc}"
    if data_root is not None:
        message = message.replace(str(data_root), "<data-root>")
        message = message.replace(str(Path(data_root).resolve()), "<data-root>")
    return message[:500]


def run_reference_parity(
    data_root: Path | None,
    *,
    profiles: Sequence[str] = SUPPORTED_PROFILES,
    costs: Sequence[int] = (25, 50),
    expected_controls_path: Path | None = None,
) -> dict[str, Any]:
    """Run portable parity checks and return a deterministic JSON-safe summary."""
    normalized_profiles = tuple(
        dict.fromkeys(normalize_profile(name) for name in profiles)
    )
    if not normalized_profiles:
        raise ValueError("at least one profile is required")
    normalized_costs = normalize_costs(costs)
    expected = load_expected_controls(expected_controls_path)
    environment = inspect_environment(data_root)
    blocking = [
        component
        for component in environment["missing_components"]
        if component.startswith("PRIVATE_")
    ]
    if blocking or data_root is None:
        return {
            "schema": SCHEMA,
            "status": "INPUT_UNAVAILABLE",
            "kernel_contract": KERNEL_CONTRACT,
            "environment": environment,
            "reasons": blocking or ["PRIVATE_DATA_ROOT_NOT_PROVIDED"],
            "parity": {},
        }
    try:
        result = _run_reference_controls(
            Path(data_root),
            normalized_profiles,
            normalized_costs,
            expected,
        )
    except Exception as exc:  # noqa: BLE001 - report unavailable private inputs honestly
        status = (
            "INPUT_UNAVAILABLE"
            if isinstance(exc, (FileNotFoundError, KeyError, OSError, ValueError))
            else "RUNNER_ERROR"
        )
        return {
            "schema": SCHEMA,
            "status": status,
            "kernel_contract": KERNEL_CONTRACT,
            "environment": environment,
            "reasons": [_sanitize_error(exc, data_root)],
            "parity": {},
        }
    result["environment"] = environment
    result["polars_parity"] = (
        "AVAILABLE_NOT_USED_BY_PYTHON_REFERENCE_RUNNER"
        if environment["polars_available"]
        else "SKIPPED_OPTIONAL_POLARS_UNAVAILABLE"
    )
    return result


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, default=None)
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument(
        "--profiles",
        nargs="+",
        default=list(SUPPORTED_PROFILES),
        choices=tuple(PROFILE_ALIASES),
    )
    parser.add_argument(
        "--cost-bps",
        nargs="+",
        type=int,
        default=[25, 50],
        choices=(25, 50),
    )
    parser.add_argument("--expected-controls", type=Path, default=None)
    args = parser.parse_args(argv)
    payload = run_reference_parity(
        args.data_root,
        profiles=args.profiles,
        costs=args.cost_bps,
        expected_controls_path=args.expected_controls,
    )
    encoded = json.dumps(payload, sort_keys=True, allow_nan=False, indent=2) + "\n"
    if args.output is not None:
        output = Path(args.output)
        if args.data_root is not None:
            try:
                output_resolved = output.resolve()
                if output_resolved.is_relative_to(Path(args.data_root).resolve()):
                    raise ValueError("output must not be written into the data root")
            except OSError:
                pass
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(encoded, encoding="utf-8")
    print(encoded, end="")
    if payload["status"] in {"INPUT_UNAVAILABLE", "OPTIONAL_POLARS_UNAVAILABLE"}:
        return 2
    if payload["status"] in {"PARITY_MISMATCH", "WINDOW_MISMATCH", "RUNNER_ERROR"}:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
