"""Run the Phase 3.6-3.8 risk-aware sizing, pooled comparison and financial boundary milestone."""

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
import phase3_risk_pooled as risk_pooled
import phase3_risk_pooled_report as report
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
        "phase3_risk_pooled.py",
        "phase3_risk_pooled_report.py",
        "run_phase3_risk_pooled.py",
    )


def source_fingerprints() -> dict[str, str]:
    expected = expected_source_files()
    missing = [name for name in expected if not (HERE / name).is_file()]
    if missing:
        raise FileNotFoundError(
            "missing required source file(s): " + ", ".join(missing)
        )
    return {name: sha256_file(HERE / name) for name in expected}


def _is_sha256(value: Any) -> bool:
    return (
        isinstance(value, str)
        and len(value) == 64
        and all(ch in "0123456789abcdef" for ch in value)
    )


def validate_retained_source_subset(recorded: Any, current: dict[str, str]) -> None:
    expected = set(selection_cli.expected_source_files())
    if not isinstance(recorded, dict) or not recorded:
        raise ValueError("missing retained stock selection source fingerprints")
    if set(recorded) != expected:
        missing = sorted(expected - set(recorded))
        extra = sorted(set(recorded) - expected)
        raise ValueError(
            f"retained stock selection source fingerprint set differs; missing={missing[:5]} extra={extra[:5]}"
        )
    for name in sorted(expected):
        digest = recorded[name]
        if not _is_sha256(digest):
            raise ValueError(f"invalid retained source fingerprint for {name}")
        if name not in current:
            raise ValueError(
                f"retained source fingerprint absent from current set: {name}"
            )
        if digest != current[name]:
            raise ValueError(
                f"retained source fingerprint differs from current file: {name}"
            )


def validate_context_hashes(
    context: Any, retained_result: dict[str, Any], rotation_panel: dict[str, Any]
) -> None:
    expected_context = retained_result.get("context_sha256")
    expected_data = retained_result.get("data_content_sha256")
    if not _is_sha256(expected_context) or not _is_sha256(expected_data):
        raise ValueError("retained evidence hashes malformed")
    if (
        getattr(context, "context_sha256", None) != expected_context
        or rotation_panel.get("context_sha256") != expected_context
    ):
        raise ValueError("context_sha256 differs from retained stock/rotation evidence")
    if (
        getattr(context, "data_sha256", None) != expected_data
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
    cost: int, replay: Any, retained: dict[str, Any], recomputed: dict[str, Any]
) -> dict[str, Any]:
    digests = _replay_digests(replay)
    expected_nav = retained.get("nav_sha256")
    expected_fills = retained.get("fills_sha256")
    if digests["nav_sha256"] != expected_nav:
        raise ValueError(f"baseline nav digest mismatch at cost {cost}")
    if digests["fills_sha256"] != expected_fills:
        raise ValueError(f"baseline fills digest mismatch at cost {cost}")
    ending = float(replay.curve[-1])
    if abs(ending - float(retained["ending_equity_inr"])) > 0.01:
        raise ValueError(f"baseline ending equity mismatch at cost {cost}")
    if (
        recomputed.get("nav_sha256") != expected_nav
        or recomputed.get("fills_sha256") != expected_fills
    ):
        raise ValueError(f"recomputed baseline digest mismatch at cost {cost}")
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
        "ending_equity_inr": ending,
        "ending_equity_matches_retained": True,
        "fill_count": len(replay.fills),
        "review_event_count": len(replay.selection_events),
    }


def _block(cost: int, metrics: dict[str, Any], replay: Any) -> dict[str, Any]:
    return {
        "cost_bps": cost,
        "metrics": backtest.compact_account_metrics(metrics),
        "annual_thresholds": backtest.annual_thresholds(metrics["annual_return_pct"]),
        "bootstrap": backtest.bootstrap_curve_metrics(replay.curve, replay.days),
    }


def run(args: argparse.Namespace) -> int:
    started = time.perf_counter()
    evidence_path = args.stock_selection_evidence
    rotation_path = args.rotation_evidence
    pooled_path = args.pooled_evidence
    artifact = load_json_strict(evidence_path)
    rotation_evidence = load_json_strict(rotation_path)
    pooled_artifact = load_json_strict(pooled_path)
    quality_paths = {name: HERE / name for name in risk_pooled.QUALITY_ARTIFACT_FILES}
    quality_artifacts = {
        name: load_json_strict(path) for name, path in quality_paths.items()
    }
    evidence_sha = sha256_file(evidence_path)
    selection = selection_timing.selection_evidence(artifact)
    current_fingerprints = source_fingerprints()
    validate_retained_source_subset(
        artifact.get("metadata", {}).get("source_fingerprints"), current_fingerprints
    )
    retained_result = artifact["result"]
    retained_baseline = retained_result["baseline_replay_metrics"]
    rotation_panel = rotation_evidence.get("panels", {}).get("corrected_nifty500", {})

    pooled = risk_pooled.validate_pooled_evidence(pooled_artifact, retained_baseline)
    pooled["source_file_sha256"] = sha256_file(pooled_path)
    pooled["source_file_size"] = pooled_path.stat().st_size
    pooled["summary"] = backtest.gate_summary(
        {
            cost: {
                key: pooled["pairs"][cost]["rotating"][key]
                for key in ("net_cagr_pct", "win_rate_pct", "max_drawdown_pct")
            }
            for cost in ("25", "50")
        },
        {
            cost: {
                key: pooled["pairs"][cost]["pooled"][key]
                for key in ("net_cagr_pct", "win_rate_pct", "max_drawdown_pct")
            }
            for cost in ("25", "50")
        },
    )
    boundary = risk_pooled.validate_quality_evidence(quality_artifacts)
    for row in boundary["artifacts"]:
        row["sha256"] = sha256_file(quality_paths[row["file"]])

    print("loading corrected Nifty 500 context", file=sys.stderr, flush=True)
    context = allocation.corrected_context(args.data_root)
    print(
        f"context ready in {time.perf_counter() - started:.1f}s; computing daily reference",
        file=sys.stderr,
        flush=True,
    )
    validate_context_hashes(context, retained_result, rotation_panel)
    _ensure_daily_reference(context)
    risk_pooled.day_index(context)
    result: dict[str, Any] = {
        "panel_kind": "corrected",
        "universe": "NIFTY_500",
        "sessions": len(context.days),
        "context_sha256": context.context_sha256,
        "data_content_sha256": context.data_sha256,
        "selection_evidence": selection,
        "baseline_checks": {},
        "baseline": {},
        "risk_arm": {"arm": risk_pooled.ARM_NAME, "costs": {}},
        "pooled_comparison": pooled,
        "financial_boundary": boundary,
    }
    risk_metrics: dict[str, dict[str, Any]] = {}
    risk_blocked: dict[str, str] = {}
    for cost in allocation.COST_LEVELS:
        cost_key = str(cost)
        print(f"baseline replay cost {cost} bps", file=sys.stderr, flush=True)
        baseline_state = selection_research.baseline_state(context, cost)
        baseline_replay = baseline_state["replay"]
        recomputed_baseline = selection_research.portfolio_metrics(
            context, baseline_replay, cost
        )
        result["baseline_checks"][cost_key] = _validate_baseline(
            cost, baseline_replay, retained_baseline[cost_key], recomputed_baseline
        )
        result["baseline"][cost_key] = _block(
            cost, recomputed_baseline, baseline_replay
        )
        print(f"risk arm cost {cost} bps", file=sys.stderr, flush=True)
        try:
            replay, stats = risk_pooled.run_risk_portfolio(context, cost_bps=cost)
        except delivery_reference_capacity.UnverifiedMark as exc:
            reason = f"{type(exc).__name__}: {exc}"
            risk_blocked[cost_key] = reason
            result["risk_arm"]["costs"][cost_key] = {
                "status": "BLOCKED",
                "reason": reason,
            }
            continue
        metrics = selection_research.portfolio_metrics(context, replay, cost)
        block = _block(cost, metrics, replay)
        risk_metrics[cost_key] = block["metrics"]
        result["risk_arm"]["costs"][cost_key] = {
            "status": "COMPLETE",
            **block,
            "transform_stats": stats,
        }
    baseline_for_gates = {
        cost: {
            key: result["baseline"][cost]["metrics"][key]
            for key in ("net_cagr_pct", "win_rate_pct", "max_drawdown_pct")
        }
        for cost in ("25", "50")
    }
    result["risk_arm"]["summary"] = backtest.gate_summary(
        baseline_for_gates, risk_metrics, blocked_reasons=risk_blocked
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
        "risk_arm": result["risk_arm"]["summary"]["disposition"],
        "pooled": result["pooled_comparison"]["summary"]["disposition"],
        "financial_boundary": result["financial_boundary"]["decision"],
        "v5_gate": result["financial_boundary"]["v5_gate"]["status"],
        "outputs": {key: str(value) for key, value in paths.items()},
    }
    print(json.dumps(summary), flush=True)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    run_p = sub.add_parser("run")
    run_p.add_argument(
        "--data-root", type=Path, default=Path.home() / "SwingTradingAIAssistantData"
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
        "--pooled-evidence",
        type=Path,
        default=HERE / "selective_sizing_corrected_comparison_v1.json",
    )
    run_p.add_argument(
        "--output", type=Path, default=HERE / "phase3_risk_pooled_financial_v1.json"
    )
    run_p.set_defaults(func=run)
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
