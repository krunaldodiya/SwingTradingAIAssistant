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

# Full retained corrected-panel baseline hashes (25/50 bps) and the documented
# retained NOVOL25_RETAIN prefixes from the 29 Dec 2026 roadmap evidence.
DEFAULT_EXPECTED_CONTROLS: Final[dict[str, dict[str, dict[str, str]]]] = {
    PROFILE_BASELINE: {
        "25": {
            "nav_sha256": (
                "cc12a6a1ad9b2e6e667c784cba4ee3ba922c29435b281da23b5de4d0c070f494"
            ),
            "fills_sha256": (
                "95ca2c9262e65ec379fc71cec0fb4a7dd7e83003d471a7b78d078e05c30a59de"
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
            "nav_sha256_prefix": "1f23f685",
            "fills_sha256_prefix": "9e63e2e7",
        },
        "50": {
            "nav_sha256_prefix": "843d8751",
            "fills_sha256_prefix": "1475a5a7",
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
        parquet_count = sum(
            1 for _ in (root / "adjusted_daily").glob("provider=*/req=*/data.parquet")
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


def _novol25_rankings(context: Any) -> dict[int, list[str]]:  # noqa: C901 - causal feature window
    """Reproduce the frozen NOVOL25_RETAIN top-20 reranking causally."""
    import forward_paper_shadow as shadow  # noqa: PLC0415 - shared shadow ranking contract

    days = list(context.days)
    series_map = context.features[0]
    uncertain: Mapping[Any, Any] = {}
    if getattr(context, "corrected_ctx", None):
        inputs = context.corrected_ctx.get("inputs")
        if isinstance(inputs, tuple) and len(inputs) >= 9:
            uncertain = inputs[8] or {}
    rankings_out: dict[int, list[str]] = {}
    for index, day in enumerate(days):
        original = list(context.rankings.get(index, []) or [])
        top20 = original[:20]
        if not top20:
            rankings_out[index] = original
            continue
        uncertain_names: set[str] = set()
        for window_day in days[max(0, index - 39) : index + 1]:
            values = uncertain.get(window_day) or ()
            uncertain_names.update(str(name) for name in values)
        expected_days = days[index - 99 : index + 1] if index >= 99 else []
        feats: dict[str, dict[str, float]] = {}
        for symbol in top20:
            if symbol in uncertain_names:
                continue
            series = series_map.get(symbol)
            if series is None:
                continue
            position = series.date_to_idx.get(day)
            if position is None or position < 99:
                continue
            bars = series.bars[position - 99 : position + 1]
            if len(bars) != 100 or len(expected_days) != 100:
                continue
            if any(
                bar.session != expected
                for bar, expected in zip(bars, expected_days, strict=True)
            ):
                continue
            tuples = [
                (
                    bar.session,
                    float(bar.high),
                    float(bar.low),
                    float(bar.close),
                )
                for bar in bars
            ]
            feature = shadow.compute_symbol_features(tuples, day)
            if feature is not None:
                feats[symbol] = feature
        reranked, _, _ = shadow.rerank_top20(
            original,
            feats,
            w_novol=0.25,
            w_clenow=0.0,
        )
        rankings_out[index] = reranked
    return rankings_out


def _run_novol25_replay(  # noqa: C901 - mirrors frozen Rotation-4 review loop
    context: Any,
    rankings: Mapping[int, list[str]],
    *,
    flags: Mapping[dt.date, bool],
    cost_bps: int,
) -> Any:
    """Run the frozen Rotation-4 account with NOVOL25 reranking + retention."""
    import delivery_costs  # noqa: PLC0415 - research engine helpers loaded on demand
    import portfolio_research as research  # noqa: PLC0415 - research engine
    import rotation_allocations as allocation  # noqa: PLC0415 - research engine
    import selective_pooled as pooled  # noqa: PLC0415 - frozen review contract

    days = list(context.days)
    extra = allocation.EXTRA_BY_COST[cost_bps]
    spec = allocation.variant_spec(4)
    (
        panel_run,
        features,
        orders,
        actions,
        locks,
        blocked,
        announced,
        transfers,
        bonus,
        _,
    ) = allocation._selected_context_data(context, days)
    fills: list[tuple[Any, ...]] = []
    terminal: dict[str, Any] = {}
    events: list[dict[str, Any]] = []
    review_log: list[dict[str, Any]] = []
    index_by_day = {day: index for index, day in enumerate(days)}

    def _apply_retention(
        result: dict[str, float],
        book: Mapping[str, int],
        day: dt.date,
    ) -> None:
        ranking = rankings.get(index_by_day[day], [])
        rank_position = {str(symbol): pos + 1 for pos, symbol in enumerate(ranking)}
        candidates = [
            symbol
            for pos, symbol in enumerate(ranking, start=1)
            if 11 <= pos <= 20 and book.get(symbol, 0) > 0 and symbol not in result
        ]
        if not candidates:
            return
        candidate = candidates[0]
        new_targets = [symbol for symbol in result if book.get(symbol, 0) <= 0]
        if not new_targets or any(s not in rank_position for s in new_targets):
            return
        target = max(new_targets, key=lambda symbol: rank_position[symbol])
        weight = result.pop(target)
        result[candidate] = weight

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

        def review(
            day: dt.date, book: dict[str, int], weights: dict[str, float]
        ) -> Any:
            result = dict(base_review(day, book, weights) or {})
            _apply_retention(result, book, day)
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
        guard: Any = None
        if context.panel_kind == "corrected":
            capacity: Any = allocation.corrected.capacity
            budget = capacity.AuditedBudget(context.prior_reference)
            guard = capacity.VerifiedMarks(context.marks or {}, context.verified or {})
            extra_kwargs: dict[str, Any] = {
                "gap_marks": guard,
                "delivery_capacity_v2": True,
            }
        else:
            budget = allocation.precommitted.LiquidityBudget(
                context.prior_reference, 0.005
            )
            extra_kwargs = {"delivery_capacity_v2": False}
        curve, fills = research.matrix_account(
            panel_run,
            features,
            {},
            orders,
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
    return allocation.ReplayResult(
        allocations=4,
        variant="NOVOL25_RETAIN",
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
