"""Run the configurable rotating-allocation Selective Sizing experiment.

Corrected Nifty 500 and symmetric Nifty 500 / Nifty 200 run from this worktree
with `research/rotation_challenger:src:.` on PYTHONPATH; the script directory
is first on Python's import path, so all result-affecting modules load from
this recorded worktree.  Render merges the two partial JSON outputs into the
tracked evidence, report, CSVs and HTML.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import rotation_allocations as exp
import rotation_allocations_report as report
import study

HERE = Path(__file__).resolve().parent


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


EXPECTED_SOURCE_FILES = (
    "baseline.py",
    "breadth_buffer_study.py",
    "daily_company_outcomes.py",
    "daily_delivery_fee_evidence.py",
    "delivery_accounting.py",
    "delivery_april_notice.py",
    "delivery_bear_hold.py",
    "delivery_bear_hold_capacity.py",
    "delivery_capacity_drawdowns.py",
    "delivery_carried_quotes.py",
    "delivery_cash_sources.py",
    "delivery_costs.py",
    "delivery_daily_membership.py",
    "delivery_daytime.py",
    "delivery_deployment.py",
    "delivery_exit_streaks.py",
    "delivery_exposure_volatility.py",
    "delivery_exposure_windows.py",
    "delivery_full_target.py",
    "delivery_funding.py",
    "delivery_funding_outcomes.py",
    "delivery_loss_patterns.py",
    "delivery_loss_runs.py",
    "delivery_membership_exceptions.py",
    "delivery_monthly_identity.py",
    "delivery_notice_supplement.py",
    "delivery_notice_trial.py",
    "delivery_peer_drawdown.py",
    "delivery_peer_outcomes.py",
    "delivery_peer_panel.py",
    "delivery_peer_repeat.py",
    "delivery_peer_switch.py",
    "delivery_rebound.py",
    "delivery_reference_capacity.py",
    "delivery_reference_diagnostic.py",
    "delivery_restart_gap.py",
    "delivery_sale_outcomes.py",
    "delivery_sale_paths.py",
    "delivery_sector_hold.py",
    "delivery_selective_history.py",
    "delivery_selective_recovery.py",
    "delivery_sideways_books.py",
    "delivery_sideways_exposure.py",
    "delivery_sideways_gap.py",
    "delivery_sideways_only.py",
    "delivery_small_add_study.py",
    "delivery_split_controls.py",
    "delivery_steady.py",
    "delivery_streak_replay.py",
    "delivery_winner_audit.py",
    "delivery_winner_delay.py",
    "delivery_year_reports.py",
    "historical_action_diagnosis.py",
    "industry_archive_audit.py",
    "industry_month_end.py",
    "legacy_asof_provider.py",
    "portfolio_research.py",
    "portfolio_utilization.py",
    "practical_gates.py",
    "precommitted.py",
    "precommitted_controls.py",
    "regime_metrics.py",
    "return_quality.py",
    "rotation.py",
    "rotation_allocations.py",
    "rotation_allocations_report.py",
    "round_trips.py",
    "run_rotation_allocation_experiment.py",
    "selective_corrected_comparison.py",
    "selective_pooled.py",
    "selective_study.py",
    "selective_universe_comparison.py",
    "signal_exit_study.py",
    "signal_funnel.py",
    "study.py",
)


def is_sha256(value: Any) -> bool:
    return (
        isinstance(value, str)
        and len(value) == 64
        and all(ch in "0123456789abcdef" for ch in value)
    )


def validate_source_fingerprints(
    mapping: Any, *, label: str, required: tuple[str, ...] = EXPECTED_SOURCE_FILES
) -> dict[str, str]:
    if not isinstance(mapping, dict) or not mapping:
        raise ValueError(f"missing {label} source fingerprints")
    missing = sorted(set(required) - set(mapping))
    if missing:
        raise ValueError(
            f"incomplete {label} source fingerprints; missing: " + ", ".join(missing)
        )
    validated: dict[str, str] = {}
    for name, digest in mapping.items():
        if not isinstance(name, str) or not name or not is_sha256(digest):
            raise ValueError(f"invalid {label} source fingerprint for {name!r}")
        validated[name] = digest
    return validated


def validate_recorded_source_fingerprints(
    mapping: Any,
    final: Mapping[str, str],
    *,
    label: str,
    required: tuple[str, ...] = EXPECTED_SOURCE_FILES,
) -> dict[str, str]:
    validated = validate_source_fingerprints(mapping, label=label, required=required)
    mismatched = sorted(
        name for name, digest in validated.items() if final.get(name) != digest
    )
    if mismatched:
        raise ValueError(
            f"{label} source fingerprints differ from current files: "
            + ", ".join(mismatched)
        )
    return validated


def source_fingerprints() -> dict[str, str]:
    missing = [
        name for name in EXPECTED_SOURCE_FILES if not (study.HERE / name).is_file()
    ]
    if missing:
        raise FileNotFoundError(
            "missing required source fingerprint file(s): " + ", ".join(missing)
        )
    return {name: sha256_file(study.HERE / name) for name in EXPECTED_SOURCE_FILES}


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
    symmetric_path = study.HERE / "selective_sizing_pooled_comparison_v1.json"
    for path in (corrected_path, symmetric_path):
        if not path.is_file():
            raise FileNotFoundError(f"missing retained control evidence: {path.name}")
    if True:
        raw = json.loads(corrected_path.read_text())
        accounts = raw.get("results", {}).get("NIFTY_500", {})
        required_corrected = {
            "rank-first-daily@0",
            "rank-first-daily@25",
            "selective-sizing-pooled@0",
            "selective-sizing-pooled@25",
            "selective-sizing-rotating@0",
            "selective-sizing-rotating@25",
        }
        if not required_corrected.issubset(accounts):
            raise ValueError("missing required corrected control accounts")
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
    if True:
        raw = json.loads(symmetric_path.read_text())
        for universe, panel_id in (
            ("NIFTY_500", "symmetric_nifty500"),
            ("NIFTY_200", "symmetric_nifty200"),
        ):
            accounts = raw.get("results", {}).get(universe, {})
            required_symmetric = {
                "rank-first-daily@0",
                "rank-first-daily@25",
                "selective-sizing-pooled@0",
                "selective-sizing-pooled@25",
                "selective-sizing-rotating@0",
                "selective-sizing-rotating@25",
            }
            if not required_symmetric.issubset(accounts):
                raise ValueError(
                    f"missing required symmetric control accounts: {universe}"
                )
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
                    if key.startswith(
                        (
                            "rank-first-daily@",
                            "selective-sizing-pooled@",
                            "selective-sizing-rotating@",
                        )
                    )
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
        or not is_sha256(corrected_panel.get("data_content_sha256"))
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
            or not is_sha256(panel.get("data_content_sha256"))
        ):
            raise ValueError(f"invalid symmetric partial panel: {panel_id}")
    final_fingerprints = source_fingerprints()
    corrected_recorded = validate_recorded_source_fingerprints(
        corrected_partial.get("source_fingerprints"),
        final_fingerprints,
        label="corrected partial",
        required=EXPECTED_SOURCE_FILES,
    )
    symmetric_recorded = validate_recorded_source_fingerprints(
        symmetric_partial.get("source_fingerprints"),
        final_fingerprints,
        label="symmetric partial",
        required=EXPECTED_SOURCE_FILES,
    )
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
            "classification_proxy": "only retained static October 2026 Industry snapshot is available and is used for the two-per-industry-per-sleeve label and sector-proxy concentration diagnostics for all history; the rotating experiment does not apply the pooled planner's 25% portfolio sector cap and has no independent dated sector map",
            "partial_2026": "window ends 14 December 2026; December 2026 is partial and reported separately/excluded from complete-year counts",
            "corporate_actions": "partial retained corporate-action and identity evidence; unresolved gaps remain an exploratory limitation",
            "handbook_unavailable": "global software-engineering handbook index was not present in this environment; repository canonical adapter and local policies were applied",
            "research_only": "no promotion, default-profile, scheduled-paper, broker or live behavior change",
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
