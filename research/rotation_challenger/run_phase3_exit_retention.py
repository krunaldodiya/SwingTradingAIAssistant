"""Run the Phase 3.3–3.5 exit, trim, retention and losing-month milestone."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
import time
from pathlib import Path
from typing import Any

import delivery_reference_capacity
import phase3_backtest as backtest
import phase3_exit_retention as exit_retention
import phase3_exit_retention_report as report
import phase3_selection_timing as selection_timing
import portfolio_research as portfolio
import rotation_allocations as allocation
import run_stock_selection_research as selection_cli
import stock_selection_research as selection_research

HERE = Path(__file__).resolve().parent
INTERNAL_SCHEMA = report.INTERNAL_SCHEMA


def _reject_constant(token: str) -> None:
    raise ValueError(f"non-finite JSON constant rejected: {token}")


def _finite_float(token: str) -> float:
    value = float(token)
    if not math.isfinite(value):
        raise ValueError(f"non-finite JSON number rejected: {token}")
    return value


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key rejected: {key}")
        result[key] = value
    return result


def load_json_strict(path: Path) -> Any:
    return json.loads(
        path.read_text(),
        parse_constant=_reject_constant,
        parse_float=_finite_float,
        object_pairs_hook=_reject_duplicate_keys,
    )


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def expected_source_files() -> tuple[str, ...]:
    return tuple(selection_cli.expected_source_files()) + (
        "phase3_selection_timing.py",
        "phase3_backtest.py",
        "phase3_exit_retention.py",
        "phase3_exit_retention_report.py",
        "run_phase3_exit_retention.py",
    )


def source_fingerprints() -> dict[str, str]:
    expected = expected_source_files()
    missing = [name for name in expected if not (HERE / name).is_file()]
    if missing:
        raise FileNotFoundError(
            "missing required source fingerprint file(s): " + ", ".join(missing)
        )
    return {name: sha256_file(HERE / name) for name in expected}


def validate_retained_source_subset(recorded: Any, current: dict[str, str]) -> None:
    expected = set(selection_cli.expected_source_files())
    if not isinstance(recorded, dict) or not recorded:
        raise ValueError("missing retained stock selection source fingerprints")
    if set(recorded) != expected:
        missing = sorted(expected - set(recorded))
        extra = sorted(set(recorded) - expected)
        raise ValueError(
            "retained stock selection source fingerprint set differs; "
            f"missing={missing[:5]} extra={extra[:5]}"
        )
    for name in sorted(expected):
        digest = recorded[name]
        if not (
            isinstance(digest, str)
            and len(digest) == 64
            and all(ch in "0123456789abcdef" for ch in digest)
        ):
            raise ValueError(f"invalid retained source fingerprint for {name}")
        if name not in current:
            raise ValueError(
                f"retained source fingerprint absent from current set: {name}"
            )
        if digest != current[name]:
            raise ValueError(
                f"retained source fingerprint differs from current file: {name}"
            )


def _is_sha256(value: Any) -> bool:
    return (
        isinstance(value, str)
        and len(value) == 64
        and all(ch in "0123456789abcdef" for ch in value)
    )


def validate_context_hashes(
    context: Any,
    retained_result: dict[str, Any],
    rotation_panel: dict[str, Any],
) -> None:
    expected_context = retained_result.get("context_sha256")
    expected_data = retained_result.get("data_content_sha256")
    if not _is_sha256(expected_context) or not _is_sha256(expected_data):
        raise ValueError("retained evidence hashes malformed")
    actual_context = getattr(context, "context_sha256", None)
    actual_data = getattr(context, "data_sha256", None)
    if (
        actual_context != expected_context
        or rotation_panel.get("context_sha256") != expected_context
    ):
        raise ValueError("context_sha256 differs from retained stock/rotation evidence")
    if (
        actual_data != expected_data
        or rotation_panel.get("data_content_sha256") != expected_data
    ):
        raise ValueError(
            "data_content_sha256 differs from retained stock/rotation evidence"
        )


def _ensure_daily_reference(context: Any) -> None:
    for cost in allocation.COST_LEVELS:
        if cost not in context.trigger_flags:
            metrics, flags, diagnostics, curve = allocation.compute_daily_reference(
                context, cost
            )
            context.daily_reference_curves[cost] = curve
            context.trigger_flags[cost] = flags
            context.trigger_diagnostics[cost] = diagnostics
            context.daily_reference_metrics[cost] = metrics


def _replay_digests(replay: Any) -> dict[str, str]:
    return {
        "nav_sha256": portfolio.paper_digest(replay.curve),
        "fills_sha256": portfolio.paper_digest(
            [[str(day), *row] for day, *row in replay.fills]
        ),
    }


def _validate_baseline(
    cost: int,
    replay: Any,
    retained: dict[str, Any],
    recomputed: dict[str, Any],
) -> dict[str, Any]:
    digests = _replay_digests(replay)
    expected_nav = retained.get("nav_sha256")
    expected_fills = retained.get("fills_sha256")
    if digests["nav_sha256"] != expected_nav:
        raise ValueError(f"baseline nav digest mismatch at cost {cost}")
    if digests["fills_sha256"] != expected_fills:
        raise ValueError(f"baseline fills digest mismatch at cost {cost}")
    ending_equity = float(replay.curve[-1])
    if abs(ending_equity - float(retained["ending_equity_inr"])) > 0.01:
        raise ValueError(f"baseline ending equity mismatch at cost {cost}")
    if recomputed.get("nav_sha256") != expected_nav:
        raise ValueError(f"recomputed baseline nav digest mismatch at cost {cost}")
    if recomputed.get("fills_sha256") != expected_fills:
        raise ValueError(f"recomputed baseline fills digest mismatch at cost {cost}")
    if backtest.compact_account_metrics(recomputed) != backtest.compact_account_metrics(
        retained
    ):
        raise ValueError(f"recomputed baseline metrics differ at cost {cost}")
    return {
        "cost_bps": cost,
        "nav_sha256": digests["nav_sha256"],
        "fills_sha256": digests["fills_sha256"],
        "nav_sha256_matches_retained": True,
        "fills_sha256_matches_retained": True,
        "ending_equity_inr": ending_equity,
        "ending_equity_matches_retained": True,
        "fill_count": len(replay.fills),
        "review_event_count": len(replay.selection_events),
    }


def run(args: argparse.Namespace) -> int:
    started = time.perf_counter()
    evidence_path = args.stock_selection_evidence
    rotation_path = args.rotation_evidence
    artifact = load_json_strict(evidence_path)
    rotation_evidence = load_json_strict(rotation_path)
    evidence_sha = sha256_file(evidence_path)
    selection = selection_timing.selection_evidence(artifact)
    current_fingerprints = source_fingerprints()
    validate_retained_source_subset(
        artifact.get("metadata", {}).get("source_fingerprints"),
        current_fingerprints,
    )
    retained_result = artifact["result"]
    retained_baseline = retained_result["baseline_replay_metrics"]
    rotation_panel = rotation_evidence.get("panels", {}).get("corrected_nifty500", {})
    print("loading corrected Nifty 500 context", file=sys.stderr, flush=True)
    context = allocation.corrected_context(args.data_root)
    print(
        f"context ready in {time.perf_counter() - started:.1f}s; computing daily reference",
        file=sys.stderr,
        flush=True,
    )
    validate_context_hashes(context, retained_result, rotation_panel)
    _ensure_daily_reference(context)
    exit_retention.day_index(context)
    result: dict[str, Any] = {
        "panel_kind": "corrected",
        "universe": "NIFTY_500",
        "sessions": len(context.days),
        "context_sha256": context.context_sha256,
        "data_content_sha256": context.data_sha256,
        "selection_evidence": selection,
        "baseline_checks": {},
        "backtest_arms": {"baseline": {}, "arms": {}},
        "monthly_attribution": {
            "BASELINE_R4": {},
            **{arm: {} for arm in exit_retention.ARM_NAMES},
        },
    }
    arm_metrics: dict[str, dict[str, dict[str, Any]]] = {
        arm: {} for arm in exit_retention.ARM_NAMES
    }
    arm_blocked: dict[str, dict[str, str]] = {
        arm: {} for arm in exit_retention.ARM_NAMES
    }
    recomputed_baseline_by_cost: dict[str, dict[str, Any]] = {}
    for cost in allocation.COST_LEVELS:
        cost_key = str(cost)
        print(f"baseline replay cost {cost} bps", file=sys.stderr, flush=True)
        baseline_state = selection_research.baseline_state(context, cost)
        baseline_replay = baseline_state["replay"]
        recomputed_baseline = selection_research.portfolio_metrics(
            context, baseline_replay, cost
        )
        result["baseline_checks"][cost_key] = _validate_baseline(
            cost,
            baseline_replay,
            retained_baseline[cost_key],
            recomputed_baseline,
        )
        recomputed_baseline_by_cost[cost_key] = recomputed_baseline
        result["backtest_arms"]["baseline"][cost_key] = {
            "metrics": backtest.compact_account_metrics(recomputed_baseline),
            "annual_thresholds": backtest.annual_thresholds(
                recomputed_baseline["annual_return_pct"]
            ),
            "bootstrap": backtest.bootstrap_curve_metrics(
                baseline_replay.curve, baseline_replay.days
            ),
        }
        print(
            f"monthly attribution baseline cost {cost} bps",
            file=sys.stderr,
            flush=True,
        )
        result["monthly_attribution"]["BASELINE_R4"][cost_key] = (
            exit_retention.monthly_loss_attribution(context, baseline_replay, cost)
        )
        for arm in exit_retention.ARM_NAMES:
            print(
                f"arm {arm} cost {cost} bps",
                file=sys.stderr,
                flush=True,
            )
            arm_block = result["backtest_arms"]["arms"].setdefault(arm, {"costs": {}})
            try:
                replay, stats = exit_retention.run_review_transform_portfolio(
                    context, cost_bps=cost, arm=arm
                )
            except delivery_reference_capacity.UnverifiedMark as exc:
                reason = f"{type(exc).__name__}: {exc}"
                arm_blocked[arm][cost_key] = reason
                arm_block["costs"][cost_key] = {
                    "status": "BLOCKED",
                    "reason": reason,
                }
                result["monthly_attribution"][arm][cost_key] = {
                    "status": "BLOCKED",
                    "reason": reason,
                    "cost_bps": cost,
                }
                continue
            metrics = selection_research.portfolio_metrics(context, replay, cost)
            compact = backtest.compact_account_metrics(metrics)
            arm_metrics[arm][cost_key] = compact
            arm_block["costs"][cost_key] = {
                "status": "COMPLETE",
                "cost_bps": cost,
                "metrics": compact,
                "annual_thresholds": backtest.annual_thresholds(
                    metrics["annual_return_pct"]
                ),
                "bootstrap": backtest.bootstrap_curve_metrics(
                    replay.curve, replay.days
                ),
                "transform_stats": stats,
            }
            result["monthly_attribution"][arm][cost_key] = (
                exit_retention.monthly_loss_attribution(context, replay, cost)
            )
    baseline_for_gates = {
        cost: recomputed_baseline_by_cost[cost] for cost in ("25", "50")
    }
    for arm in exit_retention.ARM_NAMES:
        result["backtest_arms"]["arms"][arm]["summary"] = backtest.gate_summary(
            baseline_for_gates,
            arm_metrics[arm],
            blocked_reasons=arm_blocked[arm],
        )
    internal = {
        "schema": INTERNAL_SCHEMA,
        "stock_selection_evidence": {
            "file": evidence_path.name,
            "sha256": evidence_sha,
            "schema": artifact["schema"],
        },
        "source_fingerprints": current_fingerprints,
        "result": result,
    }
    paths = report.publish_artifacts(
        internal,
        args.output,
        stock_selection_artifact=artifact,
        rotation_evidence=rotation_evidence,
        expected_source_fingerprints=current_fingerprints,
        stock_selection_evidence_file=evidence_path.name,
        stock_selection_evidence_sha256=evidence_sha,
    )
    summary = {
        "panel": "corrected_nifty500",
        "sessions": len(context.days),
        "elapsed_s": round(time.perf_counter() - started, 1),
        "arms": {
            arm: result["backtest_arms"]["arms"][arm]["summary"]["disposition"]
            for arm in exit_retention.ARM_NAMES
        },
        "outputs": {key: str(value) for key, value in paths.items()},
    }
    print(json.dumps(summary), flush=True)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    run_p = sub.add_parser("run")
    run_p.add_argument(
        "--data-root",
        type=Path,
        default=Path.home() / "SwingTradingAIAssistantData",
    )
    run_p.add_argument(
        "--stock-selection-evidence",
        type=Path,
        default=HERE / "stock_selection_research_v1.json",
    )
    run_p.add_argument(
        "--rotation-evidence",
        type=Path,
        default=HERE / "selective_rotation_allocations_v1.json",
    )
    run_p.add_argument(
        "--output",
        type=Path,
        default=HERE / "phase3_exit_retention_v1.json",
    )
    run_p.set_defaults(func=run)
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
