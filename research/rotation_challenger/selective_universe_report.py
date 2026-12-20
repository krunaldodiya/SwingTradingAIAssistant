"""Render the fresh Nifty 200 / Nifty 500 comparison as a tracked report."""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent


def render(payload: dict) -> tuple[str, list[dict[str, object]]]:
    rows: list[dict[str, object]] = []
    for universe, accounts in sorted(payload["results"].items()):
        for key, metrics in sorted(accounts.items()):
            profile, extra = key.rsplit("@", 1)
            rows.append(
                {
                    "universe": universe,
                    "profile": profile,
                    "extra_round_trip_bps": int(extra),
                    "start": metrics["start"],
                    "end": metrics["end"],
                    "cagr_pct": metrics["net_cagr_pct"],
                    "win_rate_pct": metrics["win_rate_pct"],
                    "max_drawdown_magnitude_pct": metrics["max_drawdown_pct"],
                    "mean_exposure_pct": metrics["mean_exposure_pct"],
                    "closed_round_trips": metrics["closed_round_trips"],
                    "starting_equity_inr": metrics["starting_equity_inr"],
                    "ending_equity_inr": metrics["ending_equity_inr"],
                    "fees_inr": metrics["fees_inr"],
                    "turnover_inr": metrics["turnover_inr"],
                    "nav_sha256": metrics["nav_sha256"],
                    "fills_sha256": metrics["fills_sha256"],
                }
            )
    lines = [
        "# Selective Sizing across Nifty 200 and Nifty 500 · 20 December 2026 IST",
        "",
        "Exploratory reconstructed history · 2015-01-01 through 2026-12-14 · "
        "₹10,00,000 initial cash · no holdings · continuous accounting · "
        "standard modeled Angel One delivery tariff and +25 bps round-trip stress.",
        "",
        "| Universe | Profile | Extra bps | Net CAGR | Win rate | Max DD | Mean invested | Ending equity ₹ |",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for row in rows:
        win = "n/a" if row["win_rate_pct"] is None else f"{row['win_rate_pct']:.2f}%"
        lines.append(
            f"| {row['universe']} | {row['profile']} | {row['extra_round_trip_bps']} | "
            f"{row['cagr_pct']:.2f}% | {win} | "
            f"{row['max_drawdown_magnitude_pct']:.2f}% | "
            f"{row['mean_exposure_pct']:.2f}% | "
            f"{row['ending_equity_inr']:,.2f} |"
        )
    lines += [
        "",
        "The corrected 3-notice Nifty 500 parity replay is recorded separately in "
        "[selective_universe_parity_v1.json](selective_universe_parity_v1.json) and "
        "matched retained evidence full-precision. This symmetric comparison uses "
        "the shared membership evidence path; it omits Nifty 500-only notice "
        "supplements/recovered-quote additions to keep the universe the only change.",
        "",
        "All results are research only. Nifty 200 dated membership coverage is "
        "incomplete (1,546 of 2,961 sessions lack a dated list); no promotion, "
        "scheduled paper or order change follows.",
        "",
    ]
    return "\n".join(lines), rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument(
        "--output", type=Path, default=HERE / "selective_universe_comparison_v1.json"
    )
    args = parser.parse_args(argv)
    payload = json.loads(args.input.read_text())
    markdown, rows = render(payload)
    args.output.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")
    args.output.with_suffix(".md").write_text(markdown)
    with args.output.with_suffix(".csv").open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
