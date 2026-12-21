"""Run the configurable rotating-allocation Selective Sizing experiment.

Corrected Nifty 500 must run with the frozen delivery-capacity checkout first
on PYTHONPATH (same as corrected evidence reproduction).  Symmetric Nifty 500 /
Nifty 200 run with this worktree's research directory first.  Render merges the
two partial JSON outputs into the tracked evidence, report, CSVs and HTML.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path
from typing import Any

import rotation_allocations as exp
import rotation_allocations_report as report
import study

HERE = Path(__file__).resolve().parent


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def source_fingerprints() -> dict[str, str]:
    files = (
        "rotation_allocations.py",
        "rotation_allocations_report.py",
        "run_rotation_allocation_experiment.py",
        "portfolio_research.py",
        "precommitted.py",
        "delivery_costs.py",
        "delivery_reference_capacity.py",
        "delivery_bear_hold_capacity.py",
        "delivery_sideways_exposure.py",
        "delivery_full_target.py",
        "selective_pooled.py",
        "selective_universe_comparison.py",
        "selective_corrected_comparison.py",
        "rotation.py",
        "round_trips.py",
        "portfolio_utilization.py",
        "study.py",
    )
    return {
        name: sha256_file(study.HERE / name)
        for name in files
        if (study.HERE / name).is_file()
    }


def _write_partial(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, allow_nan=False) + "\n")


def run_corrected(args: argparse.Namespace) -> int:
    started = time.perf_counter()
    print("preparing corrected Nifty 500 panel", file=sys.stderr, flush=True)
    context = exp.corrected_context(args.data_root)
    print(
        f"corrected panel ready in {time.perf_counter() - started:.1f}s; running variants",
        file=sys.stderr,
        flush=True,
    )
    panel = exp.run_context_experiment(
        context,
        panel_id="corrected_nifty500",
        include_sensitivity=not args.skip_sensitivity,
    )
    payload = {
        "schema": "rotation-allocations-partial@v1",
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
                "baseline_parity": {
                    cost: check["passed"]
                    for cost, check in panel["baseline_parity"].items()
                },
            }
        ),
        flush=True,
    )
    return 0


def run_symmetric(args: argparse.Namespace) -> int:
    started = time.perf_counter()
    print(
        "preparing symmetric Nifty 500 / Nifty 200 panels", file=sys.stderr, flush=True
    )
    contexts = exp.symmetric_contexts(args.data_root)
    print(
        f"symmetric panels ready in {time.perf_counter() - started:.1f}s; running variants",
        file=sys.stderr,
        flush=True,
    )
    panels: dict[str, Any] = {}
    for universe, panel_id in (
        ("NIFTY_500", "symmetric_nifty500"),
        ("NIFTY_200", "symmetric_nifty200"),
    ):
        print(f"running {panel_id}", file=sys.stderr, flush=True)
        panels[panel_id] = exp.run_context_experiment(
            contexts[universe],
            panel_id=panel_id,
            include_sensitivity=not args.skip_sensitivity,
        )
    payload = {
        "schema": "rotation-allocations-partial@v1",
        "panels": panels,
        "source_fingerprints": source_fingerprints(),
    }
    _write_partial(args.output, payload)
    print(
        json.dumps(
            {
                "panels": {
                    key: {
                        "sessions": value["sessions"],
                        "baseline_parity": {
                            cost: check["passed"]
                            for cost, check in value["baseline_parity"].items()
                        },
                    }
                    for key, value in panels.items()
                },
                "elapsed_s": time.perf_counter() - started,
            }
        ),
        flush=True,
    )
    return 0


def _existing_controls() -> dict[str, Any]:
    controls: dict[str, Any] = {}
    corrected_path = study.HERE / "selective_sizing_corrected_comparison_v1.json"
    if corrected_path.is_file():
        raw = json.loads(corrected_path.read_text())
        accounts = raw.get("results", {}).get("NIFTY_500", {})
        controls["corrected_nifty500"] = {
            "source": corrected_path.name,
            "source_sha256": sha256_file(corrected_path),
            "accounts": {
                key: {
                    field: accounts[key].get(field)
                    for field in (
                        "profile",
                        "universe",
                        "extra_round_trip_bps",
                        "ending_equity_inr",
                        "net_cagr_pct",
                        "win_rate_pct",
                        "max_drawdown_pct",
                        "mean_exposure_pct",
                        "fees_inr",
                        "turnover_inr",
                        "nav_sha256",
                        "fills_sha256",
                    )
                }
                for key in accounts
                if key.startswith(
                    (
                        "rank-first-daily@",
                        "selective-sizing-pooled@",
                        "selective-sizing-rotating@",
                    )
                )
            },
        }
    symmetric_path = study.HERE / "selective_sizing_pooled_comparison_v1.json"
    if symmetric_path.is_file():
        raw = json.loads(symmetric_path.read_text())
        for universe, panel_id in (
            ("NIFTY_500", "symmetric_nifty500"),
            ("NIFTY_200", "symmetric_nifty200"),
        ):
            accounts = raw.get("results", {}).get(universe, {})
            controls[panel_id] = {
                "source": symmetric_path.name,
                "source_sha256": sha256_file(symmetric_path),
                "accounts": {
                    key: {
                        field: accounts[key].get(field)
                        for field in (
                            "profile",
                            "universe",
                            "extra_round_trip_bps",
                            "ending_equity_inr",
                            "net_cagr_pct",
                            "win_rate_pct",
                            "max_drawdown_pct",
                            "mean_exposure_pct",
                            "fees_inr",
                            "turnover_inr",
                            "nav_sha256",
                            "fills_sha256",
                        )
                    }
                    for key in accounts
                    if key.startswith(("rank-first-daily@", "selective-sizing-pooled@"))
                },
            }
    return controls


def render(args: argparse.Namespace) -> int:
    corrected_partial = json.loads(args.corrected.read_text())
    symmetric_partial = json.loads(args.symmetric.read_text())
    if corrected_partial.get("schema") != "rotation-allocations-partial@v1":
        raise ValueError("invalid corrected partial schema")
    corrected_panel = corrected_partial.get("panel")
    if (
        not isinstance(corrected_panel, dict)
        or corrected_panel.get("panel_id") != "corrected_nifty500"
        or corrected_panel.get("panel_kind") != "corrected"
        or corrected_panel.get("universe") != "NIFTY_500"
    ):
        raise ValueError("invalid corrected partial panel")
    symmetric_panels = symmetric_partial.get("panels")
    if (
        symmetric_partial.get("schema") != "rotation-allocations-partial@v1"
        or not isinstance(symmetric_panels, dict)
        or set(symmetric_panels) != {"symmetric_nifty500", "symmetric_nifty200"}
    ):
        raise ValueError("invalid symmetric partial panels")
    expected_symmetric = {
        "symmetric_nifty500": "NIFTY_500",
        "symmetric_nifty200": "NIFTY_200",
    }
    for panel_id, universe in expected_symmetric.items():
        panel = symmetric_panels[panel_id]
        if (
            not isinstance(panel, dict)
            or panel.get("panel_id") != panel_id
            or panel.get("panel_kind") != "symmetric"
            or panel.get("universe") != universe
        ):
            raise ValueError(f"invalid symmetric partial panel: {panel_id}")
    panels = {
        "corrected_nifty500": corrected_panel,
        **symmetric_panels,
    }
    controls = _existing_controls()
    evidence = {
        "schema": "selective-rotation-allocations@v1",
        "status": "EXPLORATORY_RECONSTRUCTED_HISTORY",
        "window": ["2015-01-01", "2026-12-14"],
        "sessions": 2961,
        "capital_inr": 1_000_000.0,
        "cost_levels_bps": [25, 50],
        "variants": [spec.as_dict() for spec in exp.variants()],
        "variants_by_label": {spec.label: spec.as_dict() for spec in exp.variants()},
        "panels": panels,
        "controls": controls,
        "definitions": {
            "rotation_schedule": "allocation N has N books funded equally from exact 1/N fractions; one scheduled book reviews per exchange session in cyclic order",
            "per_stock_target": "10% of the reviewed allocation's marked equity at full exposure, i.e. 1/(10N) of total account equity per stock across N allocations",
            "rotation_4": "uses the frozen original (0,5,10,15) phase labels; exact retained baseline",
            "cagr": "(ending/starting)^(365.25/inclusive days)-1",
            "net_cagr": "after modeled Angel One NSE delivery tariff and requested stress",
            "gross_cagr": "zero-fee execution with same whole-share/liquidity/limit mechanics",
            "drawdown": "maximum close-to-close peak decline including starting cash",
            "sharpe_sortino": "annualized sqrt(252) with risk-free rate 0",
            "annual_resets": "fresh 1,000,000 account and zero holdings each January, not sliced continuous curve",
            "membership": "corrected Nifty 500 uses retained recovered-quote/split/custody/calendar/3-notice panel; symmetric uses matched exploratory reconstructed membership",
        },
        "metadata": {
            "source_fingerprints": source_fingerprints(),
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
                "corrected": dict(corrected_partial.get("source_fingerprints", {})),
                "symmetric": dict(symmetric_partial.get("source_fingerprints", {})),
            },
            "existing_controls": controls,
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
        subp.add_argument("--skip-sensitivity", action="store_true")
        subp.set_defaults(func=handler)
    render_p = sub.add_parser("render")
    render_p.add_argument("--corrected", type=Path, required=True)
    render_p.add_argument("--symmetric", type=Path, required=True)
    render_p.add_argument(
        "--output",
        type=Path,
        default=HERE / "selective_rotation_allocations_v1.json",
    )
    render_p.set_defaults(func=render)
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
