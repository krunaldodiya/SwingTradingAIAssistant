"""Run/render separate diagnostics for the rotating allocation experiment.

Corrected and symmetric panels are prepared separately from this worktree with
`research/rotation_challenger:src:.` on PYTHONPATH, matching the main
experiment's recorded module resolution.  These diagnostics never change
strategy behavior.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path
from typing import Any

import rotation_allocations as allocation
import rotation_allocations_diagnostics as diagnostics
import rotation_allocations_diagnostics_report as report
import run_rotation_allocation_experiment as main_experiment
import study

HERE = Path(__file__).resolve().parent


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


EXPECTED_DIAGNOSTIC_SOURCE_FILES = main_experiment.EXPECTED_SOURCE_FILES + (
    "rotation_allocations_diagnostics.py",
    "rotation_allocations_diagnostics_report.py",
    "run_rotation_allocation_diagnostics.py",
)


def source_fingerprints() -> dict[str, str]:
    missing = [
        name
        for name in EXPECTED_DIAGNOSTIC_SOURCE_FILES
        if not (study.HERE / name).is_file()
    ]
    if missing:
        raise FileNotFoundError(
            "missing required source fingerprint file(s): " + ", ".join(missing)
        )
    return {
        name: sha256_file(study.HERE / name)
        for name in EXPECTED_DIAGNOSTIC_SOURCE_FILES
    }


def _write_partial(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, allow_nan=False) + "\n")


def run_corrected(args: argparse.Namespace) -> int:
    started = time.perf_counter()
    print("preparing corrected panel for diagnostics", file=sys.stderr, flush=True)
    context = allocation.corrected_context(args.data_root)
    print(
        f"corrected panel ready in {time.perf_counter() - started:.1f}s; running diagnostics",
        file=sys.stderr,
        flush=True,
    )
    panel = diagnostics.analyze_panel(
        context, panel_id="corrected_nifty500", cost_levels=allocation.COST_LEVELS
    )
    payload = {
        "schema": "rotation-allocations-diagnostics-partial@v1",
        "panel_id": "corrected_nifty500",
        "panel": panel,
        "source_fingerprints": source_fingerprints(),
    }
    _write_partial(args.output, payload)
    print(
        json.dumps(
            {
                "panel": "corrected_nifty500",
                "sessions": panel["sessions"],
                "elapsed_s": time.perf_counter() - started,
            }
        ),
        flush=True,
    )
    return 0


def run_symmetric(args: argparse.Namespace) -> int:
    started = time.perf_counter()
    print("preparing symmetric panels for diagnostics", file=sys.stderr, flush=True)
    contexts = allocation.symmetric_contexts(args.data_root)
    print(
        f"symmetric panels ready in {time.perf_counter() - started:.1f}s; running diagnostics",
        file=sys.stderr,
        flush=True,
    )
    panels: dict[str, Any] = {}
    for universe, panel_id in (
        ("NIFTY_500", "symmetric_nifty500"),
        ("NIFTY_200", "symmetric_nifty200"),
    ):
        print(f"diagnostics {panel_id}", file=sys.stderr, flush=True)
        panels[panel_id] = diagnostics.analyze_panel(
            contexts[universe],
            panel_id=panel_id,
            cost_levels=allocation.COST_LEVELS,
        )
    payload = {
        "schema": "rotation-allocations-diagnostics-partial@v1",
        "panels": panels,
        "source_fingerprints": source_fingerprints(),
    }
    _write_partial(args.output, payload)
    print(
        json.dumps(
            {
                "panels": {key: value["sessions"] for key, value in panels.items()},
                "elapsed_s": time.perf_counter() - started,
            }
        ),
        flush=True,
    )
    return 0


def render(args: argparse.Namespace) -> int:
    corrected_partial = json.loads(args.corrected.read_text())
    symmetric_partial = json.loads(args.symmetric.read_text())
    if corrected_partial.get("schema") != "rotation-allocations-diagnostics-partial@v1":
        raise ValueError("invalid corrected diagnostics partial schema")
    corrected_panel = corrected_partial.get("panel")
    if (
        not isinstance(corrected_panel, dict)
        or corrected_panel.get("panel_id") != "corrected_nifty500"
        or corrected_panel.get("panel_kind") != "corrected"
        or not main_experiment.is_sha256(corrected_panel.get("data_content_sha256"))
    ):
        raise ValueError("invalid corrected diagnostics panel")
    symmetric_panels = symmetric_partial.get("panels")
    if (
        symmetric_partial.get("schema") != "rotation-allocations-diagnostics-partial@v1"
        or not isinstance(symmetric_panels, dict)
        or set(symmetric_panels) != {"symmetric_nifty500", "symmetric_nifty200"}
    ):
        raise ValueError("invalid symmetric diagnostics panels")
    for panel_id, universe in (
        ("symmetric_nifty500", "NIFTY_500"),
        ("symmetric_nifty200", "NIFTY_200"),
    ):
        panel = symmetric_panels[panel_id]
        if (
            not isinstance(panel, dict)
            or panel.get("panel_id") != panel_id
            or panel.get("panel_kind") != "symmetric"
            or panel.get("universe") != universe
            or not main_experiment.is_sha256(panel.get("data_content_sha256"))
        ):
            raise ValueError(f"invalid symmetric diagnostics panel: {panel_id}")
    final_fingerprints = source_fingerprints()
    corrected_recorded = main_experiment.validate_recorded_source_fingerprints(
        corrected_partial.get("source_fingerprints"),
        final_fingerprints,
        label="corrected diagnostics partial",
        required=EXPECTED_DIAGNOSTIC_SOURCE_FILES,
    )
    symmetric_recorded = main_experiment.validate_recorded_source_fingerprints(
        symmetric_partial.get("source_fingerprints"),
        final_fingerprints,
        label="symmetric diagnostics partial",
        required=EXPECTED_DIAGNOSTIC_SOURCE_FILES,
    )
    panels = {"corrected_nifty500": corrected_panel, **symmetric_panels}
    evidence = {
        "schema": "selective-rotation-allocations-diagnostics@v1",
        "status": "EXPLORATORY_RECONSTRUCTED_HISTORY",
        "window": ["2015-01-01", "2026-12-14"],
        "sessions": 2961,
        "capital_inr": 1_000_000.0,
        "cost_levels_bps": [25, 50],
        "variants": [spec.label for spec in allocation.variants()],
        "panels": panels,
        "definitions": {
            "issuer_identity": diagnostics.ISSUER_CODE_DEFINITION,
            "rotation_baseline": "Rotation-4 unchanged frozen strategy; diagnostics inspect replays only",
            "repeated_qualification": "symbol appears in unchanged scanner shortlist on >=2 decision closes while held including entry decision",
            "accumulated": "same sleeve/symbol trip has >=2 BUY fills before flat exit",
            "open_position": "sleeve/symbol position open at 2026-12-14 cutoff; net P&L includes partial realized + unrealized",
            "trip_unit": "sleeve-level flat-to-flat episode",
            "diagnostic_isolation": "separate from original strategy logic; never feeds selection or sizing",
            "symbols_sharing_issuer_field": "number of validated issuer codes mapped to more than one admitted symbol (issuers_with_multiple_symbols alias in CSV)",
            "stale_reason_rule": "each stale position on the maximum day is assigned exactly one reason; counts sum to stale positions",
            "classification_proxy": "static October 2026 Industry snapshot used for the two-per-industry-per-sleeve label and sector-proxy concentration diagnostics for all history; no portfolio-wide 25% sector cap is applied in this rotating experiment",
            "partial_2026": "December 2026 through 14 December is partial and isolated",
            "corporate_actions": "partial retained corporate-action/identity evidence",
            "handbook_unavailable": "global software-engineering handbook index absent; repository canonical adapter applied",
            "research_only": "diagnostics inspect replays only; no promotion or behavior change",
        },
        "metadata": {
            "source_fingerprints": final_fingerprints,
            "input_partials": {
                "corrected": {
                    "file": args.corrected.name,
                    "sha256": sha256_file(args.corrected),
                },
                "symmetric": {
                    "file": args.symmetric.name,
                    "sha256": sha256_file(args.symmetric),
                },
            },
            "recorded_partial_source_fingerprints": {
                "corrected": corrected_recorded,
                "symmetric": symmetric_recorded,
            },
            "handbook_disclosure": "global software-engineering handbook index absent in environment; repository canonical adapter applied",
        },
    }
    paths = report.write_artifacts(evidence, args.output)
    print(json.dumps({k: str(v) for k, v in paths.items()}, indent=2), flush=True)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for name, handler in (("corrected", run_corrected), ("symmetric", run_symmetric)):
        subp = sub.add_parser(name)
        subp.add_argument(
            "--data-root",
            type=Path,
            default=Path.home() / "SwingTradingAIAssistantData",
        )
        subp.add_argument("--output", type=Path, required=True)
        subp.set_defaults(func=handler)
    render_p = sub.add_parser("render")
    render_p.add_argument("--corrected", type=Path, required=True)
    render_p.add_argument("--symmetric", type=Path, required=True)
    render_p.add_argument(
        "--output",
        type=Path,
        default=HERE / "rotation_allocations_diagnostics_v1.json",
    )
    render_p.set_defaults(func=render)
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
