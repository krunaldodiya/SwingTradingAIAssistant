"""Run/render the Phase 3.1–3.2 selection, timing and full-account backtest milestone."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path
from typing import Any

import delivery_reference_capacity
import phase3_backtest as backtest
import phase3_selection_report as report
import phase3_selection_timing as phase3
import portfolio_research as portfolio
import rotation_allocations as allocation
import run_stock_selection_research as selection_cli
import stock_selection_research as selection_research

HERE = Path(__file__).resolve().parent
PARTIAL_SCHEMA = report.PARTIAL_SCHEMA


def _reject_constant(token: str) -> None:
    raise ValueError(f"non-finite JSON constant rejected: {token}")


def load_json_strict(path: Path) -> Any:
    return json.loads(path.read_text(), parse_constant=_reject_constant)


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def expected_source_files() -> tuple[str, ...]:
    return tuple(selection_cli.expected_source_files()) + (
        "phase3_selection_timing.py",
        "phase3_selection_report.py",
        "phase3_backtest.py",
        "run_phase3_selection_timing.py",
    )


def source_fingerprints() -> dict[str, str]:
    expected = expected_source_files()
    missing = [name for name in expected if not (HERE / name).is_file()]
    if missing:
        raise FileNotFoundError(
            "missing required source fingerprint file(s): " + ", ".join(missing)
        )
    return {name: sha256_file(HERE / name) for name in expected}


def is_sha256(value: Any) -> bool:
    return (
        isinstance(value, str)
        and len(value) == 64
        and all(ch in "0123456789abcdef" for ch in value)
    )


def validate_recorded_fingerprints(
    recorded: Any, current: dict[str, str], *, label: str
) -> None:
    if not isinstance(recorded, dict) or not recorded:
        raise ValueError(f"missing {label} source fingerprints")
    if set(recorded) != set(current):
        missing = sorted(set(current) - set(recorded))
        extra = sorted(set(recorded) - set(current))
        raise ValueError(
            f"{label} source fingerprint set differs; missing={missing[:5]} extra={extra[:5]}"
        )
    for name, digest in recorded.items():
        if not is_sha256(digest):
            raise ValueError(f"invalid {label} fingerprint for {name}")
        if digest != current[name]:
            raise ValueError(
                f"{label} source fingerprint differs from current file: {name}"
            )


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
        if not is_sha256(digest):
            raise ValueError(f"invalid retained source fingerprint for {name}")
        if name not in current:
            raise ValueError(
                f"retained source fingerprint absent from current set: {name}"
            )
        if digest != current[name]:
            raise ValueError(
                f"retained source fingerprint differs from current file: {name}"
            )


def replay_digests(replay: Any) -> dict[str, str]:
    return {
        "nav_sha256": portfolio.paper_digest(replay.curve),
        "fills_sha256": portfolio.paper_digest(
            [[str(day), *row] for day, *row in replay.fills]
        ),
    }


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


def _block_stats(blocks: dict[Any, frozenset[str]]) -> dict[str, int]:
    return {
        "blocked_dates": len(blocks),
        "blocked_symbol_days": sum(len(symbols) for symbols in blocks.values()),
    }


def _validate_baseline(
    cost: int,
    replay: Any,
    retained: dict[str, Any],
    recomputed: dict[str, Any],
) -> dict[str, Any]:
    digests = replay_digests(replay)
    expected_nav = retained.get("nav_sha256")
    expected_fills = retained.get("fills_sha256")
    if digests["nav_sha256"] != expected_nav:
        raise ValueError(f"baseline nav digest mismatch at cost {cost}")
    if digests["fills_sha256"] != expected_fills:
        raise ValueError(f"baseline fills digest mismatch at cost {cost}")
    ending_equity = float(replay.curve[-1])
    expected_equity = float(retained["ending_equity_inr"])
    if abs(ending_equity - expected_equity) > 0.01:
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


def _validate_monthly_reconciliation(
    cost_key: str, artifact: dict[str, Any], summary: dict[str, Any]
) -> dict[str, Any]:
    months = artifact["result"]["monthly_attribution"][cost_key]["months"]
    reconciliation = phase3.reconcile_monthly_counters(months, summary)
    if reconciliation["passed"] is not True:
        raise ValueError(
            f"monthly attribution reconciliation failed at cost {cost_key}: "
            f"{reconciliation['checks']}"
        )
    return reconciliation


def run(args: argparse.Namespace) -> int:
    started = time.perf_counter()
    evidence_path = args.stock_selection_evidence
    artifact = load_json_strict(evidence_path)
    evidence_sha = sha256_file(evidence_path)
    selection = phase3.selection_evidence(artifact)
    current_fingerprints = source_fingerprints()
    validate_retained_source_subset(
        artifact.get("metadata", {}).get("source_fingerprints"),
        current_fingerprints,
    )
    print("loading corrected Nifty 500 context", file=sys.stderr, flush=True)
    context = allocation.corrected_context(args.data_root)
    print(
        f"context ready in {time.perf_counter() - started:.1f}s; computing daily reference",
        file=sys.stderr,
        flush=True,
    )
    retained_result = artifact["result"]
    if context.context_sha256 != retained_result["context_sha256"]:
        raise ValueError("context hash differs from retained stock selection evidence")
    if context.data_sha256 != retained_result["data_content_sha256"]:
        raise ValueError(
            "data content hash differs from retained stock selection evidence"
        )
    _ensure_daily_reference(context)
    index = phase3.day_index(context)
    result: dict[str, Any] = {
        "panel_kind": "corrected",
        "universe": "NIFTY_500",
        "sessions": len(context.days),
        "context_sha256": context.context_sha256,
        "data_content_sha256": context.data_sha256,
        "selection_evidence": selection,
        "baseline_checks": {},
        "unfilled_orders": {},
        "unfilled_order_reconciliation": {},
        "missed_winners": {},
        "selection_missed_winners": {},
        "entry_timing": {},
        "timing_screen": {},
        "backtest_arms": {"baseline": {}, "arms": {}},
    }
    detail_rows: dict[str, list[dict[str, Any]]] = {"missed_winners": []}
    block_cache = {
        arm: backtest.purchase_pause_blocks(context, index, arm)
        for arm in backtest.ARM_NAMES
    }
    arm_replays: dict[str, dict[str, Any]] = {arm: {} for arm in backtest.ARM_NAMES}
    arm_metrics: dict[str, dict[str, dict[str, Any]]] = {
        arm: {} for arm in backtest.ARM_NAMES
    }
    arm_blocked: dict[str, dict[str, str]] = {arm: {} for arm in backtest.ARM_NAMES}
    baseline_retained_by_cost = retained_result["baseline_replay_metrics"]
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
            baseline_retained_by_cost[cost_key],
            recomputed_baseline,
        )
        retained_baseline = recomputed_baseline
        result["backtest_arms"]["baseline"][cost_key] = {
            "metrics": backtest.compact_account_metrics(recomputed_baseline),
            "annual_thresholds": backtest.annual_thresholds(
                recomputed_baseline.get("annual_return_pct", {})
            ),
            "bootstrap": backtest.bootstrap_curve_metrics(
                baseline_replay.curve, baseline_replay.days
            ),
        }
        print(f"diagnostics cost {cost} bps", file=sys.stderr, flush=True)
        census = phase3.order_census(context, baseline_replay, cost)
        result["unfilled_orders"][cost_key] = census["summary"]
        result["unfilled_order_reconciliation"][cost_key] = (
            _validate_monthly_reconciliation(cost_key, artifact, census["summary"])
        )
        missed = phase3.build_missed_winners(
            context,
            index,
            census,
            baseline_replay,
            cost,
            baseline_curve=baseline_replay.curve,
        )
        result["missed_winners"][cost_key] = {
            key: value for key, value in missed.items() if key != "rows"
        }
        detail_rows["missed_winners"].extend(
            {"cost_bps": cost, **row} for row in missed["rows"]
        )
        result["selection_missed_winners"][cost_key] = phase3.selection_missed_winners(
            context,
            index,
            retained_result.get("evening_records") or [],
            cost,
            baseline_curve=baseline_replay.curve,
        )
        result["entry_timing"][cost_key] = phase3.entry_timing(
            context, index, baseline_replay, cost
        )
        for arm in backtest.ARM_NAMES:
            print(
                f"full-account arm {arm} cost {cost} bps",
                file=sys.stderr,
                flush=True,
            )
            blocks = block_cache[arm]
            result["backtest_arms"]["arms"].setdefault(
                arm, {"block_stats": _block_stats(blocks), "costs": {}}
            )
            try:
                arm_replay = backtest.run_pause_portfolio(
                    context, cost_bps=cost, blocks=blocks
                )
            except delivery_reference_capacity.UnverifiedMark as exc:
                reason = f"{type(exc).__name__}: {exc}"
                arm_blocked[arm][cost_key] = reason
                result["backtest_arms"]["arms"][arm]["costs"][cost_key] = {
                    "status": "BLOCKED",
                    "reason": reason,
                }
                continue
            arm_replays[arm][cost_key] = arm_replay
            evaluated = backtest.evaluate_arm(
                context,
                cost_bps=cost,
                replay=arm_replay,
                baseline_metrics=retained_baseline,
            )
            arm_metrics[arm][cost_key] = evaluated["metrics"]
            result["backtest_arms"]["arms"][arm]["costs"][cost_key] = {
                "status": "COMPLETE",
                **evaluated,
            }
    result["timing_screen"] = phase3.timing_screen(result["entry_timing"])
    for arm in backtest.ARM_NAMES:
        result["backtest_arms"]["arms"][arm]["summary"] = backtest.gate_summary(
            {
                cost_key: baseline_retained_by_cost[cost_key]
                for cost_key in ("25", "50")
            },
            arm_metrics[arm],
            blocked_reasons=arm_blocked[arm],
        )
    partial = {
        "schema": PARTIAL_SCHEMA,
        "stock_selection_evidence": {
            "file": evidence_path.name,
            "sha256": evidence_sha,
            "schema": artifact["schema"],
        },
        "source_fingerprints": current_fingerprints,
        "result": result,
        "detail_rows": detail_rows,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(partial, sort_keys=True, allow_nan=False) + "\n")
    summary = {
        "panel": "corrected_nifty500",
        "sessions": len(context.days),
        "elapsed_s": round(time.perf_counter() - started, 1),
        "arms": {
            arm: result["backtest_arms"]["arms"][arm]["summary"]["disposition"]
            for arm in backtest.ARM_NAMES
        },
    }
    print(json.dumps(summary), flush=True)
    return 0


def render(args: argparse.Namespace) -> int:
    partial = load_json_strict(args.input)
    stock_selection_artifact = load_json_strict(args.stock_selection_evidence)
    stock_selection_sha256 = sha256_file(args.stock_selection_evidence)
    rotation_evidence = load_json_strict(args.rotation_evidence)
    current = source_fingerprints()
    paths = report.write_artifacts(
        partial,
        args.output,
        stock_selection_artifact=stock_selection_artifact,
        rotation_evidence=rotation_evidence,
        expected_source_fingerprints=current,
        stock_selection_evidence_file=args.stock_selection_evidence.name,
        stock_selection_evidence_sha256=stock_selection_sha256,
    )
    print(json.dumps({key: str(value) for key, value in paths.items()}, indent=2))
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
    run_p.add_argument("--output", type=Path, required=True)
    run_p.set_defaults(func=run)
    render_p = sub.add_parser("render")
    render_p.add_argument("--input", type=Path, required=True)
    render_p.add_argument(
        "--stock-selection-evidence",
        type=Path,
        default=HERE / "stock_selection_research_v1.json",
    )
    render_p.add_argument(
        "--rotation-evidence",
        type=Path,
        default=HERE / "selective_rotation_allocations_v1.json",
    )
    render_p.add_argument(
        "--output",
        type=Path,
        default=HERE / "phase3_selection_timing_v1.json",
    )
    render_p.set_defaults(func=render)
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
