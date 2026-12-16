"""Monthly return comparison and price/fill sensitivity diagnostics."""

import csv
import json
import statistics
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path

import study


def main():  # noqa: C901 - per-account audit
    data, _, _, _, days = study.load(Path(sys.argv[1]))
    monthly = list(csv.DictReader((study.HERE / "selective_monthly.csv").open()))
    daily = defaultdict(list)
    with (study.HERE / "portfolio_utilization_daily.csv").open() as f:
        for r in csv.DictReader(f):
            daily[r["model"], r["bps"]].append(r)
    for (model, bps), rows in daily.items():
        groups = defaultdict(list)
        for row in rows:
            groups[row["day"][:7]].append(row)
        prior = 1_000_000.0
        for month, group in groups.items():
            nav = float(group[-1]["nav"])
            monthly.append(
                {
                    "model": model,
                    "bps": bps,
                    "month": month,
                    "partial": month == str(days[-1])[:7],
                    "net_return_pct": 100 * (nav / prior - 1),
                    "new_entries": sum(int(r["new_entries"]) for r in group),
                    "mean_holdings": statistics.mean(
                        float(r["holdings"]) for r in group
                    ),
                    "no_holding_sessions": sum(int(r["holdings"]) == 0 for r in group),
                    "mean_exposure_pct": statistics.mean(
                        float(r["exposure_pct"]) for r in group
                    ),
                }
            )
            prior = nav
    study.write_csv(study.HERE / "selective_monthly_all.csv", monthly)
    fills = defaultdict(list)
    for file in ("portfolio_fills.csv", "selective_fills.csv"):
        with (study.HERE / file).open() as f:
            for row in csv.DictReader(f):
                fills[row["model"], row["bps"]].append(row)
    audits = []
    for (model, bps), rows in sorted(fills.items()):
        byday = defaultdict(list)
        for row in rows:
            byday[date.fromisoformat(row["day"])].append(row)
        book = defaultdict(float)
        jumps = 0
        jump_abs = 0.0
        mismatches = 0
        absent = 0
        rawfills = 0
        for day in days:
            for symbol, qty in list(book.items()):
                if qty <= 0:
                    continue
                series = data[symbol]
                i = series.date_to_idx.get(day)
                if i is None:
                    absent += 1
                    continue
                if (
                    i
                    and abs(series.bars[i].close / series.bars[i - 1].close - 1) > 0.35
                ):
                    jumps += 1
                    jump_abs += abs(
                        qty * (series.bars[i].close - series.bars[i - 1].close)
                    )
            for row in byday[day]:
                symbol = row["symbol"]
                series = data[symbol]
                i = series.date_to_idx.get(day)
                rawfills += 1
                if i is None:
                    absent += 1
                elif (
                    row["phase"] == "OPEN"
                    and abs(float(row["price"]) - series.bars[i].open) > 1e-7
                ):
                    mismatches += 1
                book[symbol] += float(row["quantity"]) * (
                    1 if row["side"] == "BUY" else -1
                )
        audits.append(
            {
                "model": model,
                "bps": int(bps),
                "fill_events": rawfills,
                "missing_same_day_bars_or_held_marks": absent,
                "open_price_mismatches": mismatches,
                "held_instrument_sessions_abs_close_jump_over_35pct": jumps,
                "absolute_prior_quantity_times_close_change_inr": jump_abs,
            }
        )
    (study.HERE / "selective_price_audit.json").write_text(
        json.dumps(
            {
                "limitations": [
                    "Adjusted historical bars may embed later corporate-action information; this check cannot prove historical availability or entitlement completeness.",
                    "Absolute close-to-close jump proxy is not P&L sensitivity or a corrected replay; it can include ordinary price moves and overlap executions.",
                    "Intraday stop prices cannot be verified by comparison with daily opens.",
                    "Execution model skips absent opens and fails for absent held closing marks; available same-day bars do not establish real tradability.",
                ],
                "results": audits,
            },
            indent=2,
        )
        + "\n"
    )


if __name__ == "__main__":
    main()
