"""Run/render the stock-selection Phase 0/Phase 1 research milestone."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path
from typing import Any

import rotation_allocations as allocation
import run_rotation_allocation_experiment as rotation_cli
import stock_selection_report as report
import stock_selection_research as research
import study

HERE = Path(__file__).resolve().parent


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def expected_source_files() -> tuple[str, ...]:
    base = tuple(rotation_cli.source_fingerprints().keys())
    extras = (
        "stock_selection_research.py",
        "stock_selection_report.py",
        "run_stock_selection_research.py",
    )
    return base + extras


def is_sha256(value: object) -> bool:
    return (
        isinstance(value, str)
        and len(value) == 64
        and all(ch in "0123456789abcdef" for ch in value)
    )


def validate_recorded_fingerprints(
    recorded: Any, current: dict[str, str], *, label: str = "partial"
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


def validate_retained_evidence_links(result: dict[str, Any]) -> None:  # noqa: C901
    controls = result.get("reference_controls")
    expected_controls = research._load_corrected_reference_controls()
    if not isinstance(controls, dict):
        raise ValueError("missing retained reference controls in partial result")
    for field in ("source", "source_sha256", "v3_v4_source_sha256"):
        if controls.get(field) != expected_controls.get(field):
            raise ValueError(f"retained reference controls differ on {field}")
    if set(controls.get("accounts", {})) != set(expected_controls["accounts"]):
        raise ValueError("retained reference control accounts differ")
    streak = result.get("rotation_qualification_streak_reference")
    expected_streak = research._load_rotation_streak_reference()
    if not isinstance(streak, dict):
        raise ValueError("missing rotation qualification-streak reference")
    for field in (
        "source",
        "source_sha256",
        "streak_buckets_sha256",
        "panels",
    ):
        if streak.get(field) != expected_streak.get(field):
            raise ValueError(
                f"rotation qualification-streak reference differs on {field}"
            )
    rotation_path = study.HERE / "selective_rotation_allocations_v1.json"
    if not rotation_path.is_file():
        raise FileNotFoundError("missing retained rotation evidence JSON")
    rotation = json.loads(rotation_path.read_text())
    rotation_panel = rotation.get("panels", {}).get("corrected_nifty500", {})
    for field in ("context_sha256", "data_content_sha256"):
        if result.get(field) != rotation_panel.get(field):
            raise ValueError(
                f"selection panel {field} does not match retained rotation evidence"
            )


def source_fingerprints() -> dict[str, str]:
    expected = expected_source_files()
    missing = [name for name in expected if not (study.HERE / name).is_file()]
    if missing:
        raise FileNotFoundError(
            "missing required source fingerprint file(s): " + ", ".join(missing)
        )
    return {name: sha256_file(study.HERE / name) for name in expected}


def run(args: argparse.Namespace) -> int:
    started = time.perf_counter()
    print("preparing corrected Nifty 500 panel", file=sys.stderr, flush=True)
    context = allocation.corrected_context(args.data_root)
    print(
        f"panel ready in {time.perf_counter() - started:.1f}s; running Phase 0/1 and experiments",
        file=sys.stderr,
        flush=True,
    )
    result = research.run_selection_research(context)
    payload = {
        "schema": "stock-selection-research-partial@v1",
        "panel_id": "corrected_nifty500",
        "result": result,
        "source_fingerprints": source_fingerprints(),
        "elapsed_s": time.perf_counter() - started,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, allow_nan=False) + "\n")
    print(
        json.dumps(
            {
                "panel": "corrected_nifty500",
                "sessions": result["sessions"],
                "elapsed_s": time.perf_counter() - started,
            }
        ),
        flush=True,
    )
    return 0


def render(args: argparse.Namespace) -> int:
    partial = json.loads(args.input.read_text())
    if partial.get("schema") != "stock-selection-research-partial@v1":
        raise ValueError("invalid stock selection partial schema")
    result = partial.get("result")
    if (
        not isinstance(result, dict)
        or result.get("panel_kind") != "corrected"
        or result.get("universe") != "NIFTY_500"
        or result.get("sessions") != 2961
        or not is_sha256(result.get("context_sha256"))
        or not is_sha256(result.get("data_content_sha256"))
    ):
        raise ValueError("invalid stock selection partial panel")
    recorded = partial.get("source_fingerprints")
    current = source_fingerprints()
    validate_recorded_fingerprints(recorded, current, label="partial")
    validate_retained_evidence_links(result)
    evidence = {
        "schema": "selective-stock-selection-research@v1",
        "status": "EXPLORATORY_RECONSTRUCTED_HISTORY",
        "window": ["2015-01-01", "2026-12-14"],
        "capital_inr": 1_000_000.0,
        "cost_levels_bps": [25, 50],
        "panel": "corrected_nifty500",
        "result": result,
        "definitions": {
            "issuer_membership": "corrected Nifty 500 retained repaired panel; static October 2026 Industry proxy; incomplete reconstructed membership",
            "phase0_unknown_rule": "missing/stale/failed/incomplete scans and end-of-sample windows are unknown/censored and never counted as zero",
            "phase1_entry_exit": "next executable open i+1 to open i+1+H for H=5,10,20; modeled 25/50 bps delivery costs",
            "experimental_arms": "E1 trend gate removed; E2 absolute rank only; E3 median block strength rank; E4 volume confirmation gate; E5 target scale 0.90; all frozen in PRD before replay",
            "provenance": "source_fingerprints hash the recorded 78-module runtime closure; per-panel context metadata and full data-content hashes cover raw/adjusted bars, dated orders/rankings and action/lock/transfer records and match the retained rotation corrected evidence; retained controls and qualification-streak/ V3-V4 references are SHA-256 pinned",
            "evening_records": "executed_fills are fills at the decision session's open from the prior review; next_open_fills are next-session fills for that decision evening's orders; missed_entries align next_open_fills with those orders; end-of-sample orders are separate censored_entries and monthly_censored_orders",
            "partial_fills": "partial fill means actual filled quantity was below reserved order quantity (for example liquidity participation clipping); reservation below the naive close-price target from fee/limit buffers is not labeled a partial fill",
            "isolation": "diagnostics/experiments only; no production strategy, scheduled paper, broker or live behavior change",
        },
        "disclosures": {
            "research_only": True,
            "partial_2026": "December 2026 through 14 December is partial and isolated",
            "membership": "reconstructed, incomplete dated membership; not point-in-time validated or walk-forward",
            "classification": "static October 2026 Industry snapshot used for the two-per-industry-per-sleeve rule and reported sector-proxy concentration diagnostics; the rotating experiment does not apply the pooled planner's portfolio-wide 25% sector cap",
            "corporate_actions": "partial retained action/identity evidence; event/lock windows censored in hypothetical outcomes",
            "fundamentals_gap": "retained coverage evidence: initial 948 legacy annual sets across 561 tickers; consistency quarantine reduced admitted structured sample to 827; PDF bridge added 20 fact sets (847 across 490 tickers) and recovered 302 of 123,930 three-year observations (0.24%) while all 1,184 nonempty ranks failed the 80%/10-name gate; later recovery study added 88 reviewed PDF fact sets from 32 issuers and 1,037 verified three-year observations but still fails the per-rank gate everywhere; no fundamentals backtest claimed",
            "handbook": "global software-engineering handbook index absent in environment; repository canonical adapter applied",
            "promotion": "no promotion, default change, scheduled paper, broker or live change",
        },
        "metadata": {
            "source_fingerprints": source_fingerprints(),
            "input_partials": {
                "corrected": {
                    "file": args.input.name,
                    "sha256": sha256_file(args.input),
                }
            },
            "recorded_partial_source_fingerprints": {"corrected": dict(recorded)},
        },
    }
    paths = report.write_artifacts(evidence, args.output)
    print(json.dumps({k: str(v) for k, v in paths.items()}, indent=2), flush=True)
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
    run_p.add_argument("--output", type=Path, required=True)
    run_p.set_defaults(func=run)
    render_p = sub.add_parser("render")
    render_p.add_argument("--input", type=Path, required=True)
    render_p.add_argument(
        "--output",
        type=Path,
        default=HERE / "stock_selection_research_v1.json",
    )
    render_p.set_defaults(func=render)
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
