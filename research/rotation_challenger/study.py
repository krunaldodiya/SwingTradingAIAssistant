"""Reproduce the continuous reference books and quantify daily P&L."""

import csv
import hashlib
import json
import sys
from datetime import date
from pathlib import Path
from unittest.mock import patch

import baseline

from scripts import replay_shared as original
from swing_trading_ai_assistant.historical_evaluation import shared_strategy as s
from swing_trading_ai_assistant.historical_evaluation import walkforward_eval as w

START = date(2015, 1, 1)
END = date(2026, 12, 14)
HERE = Path(__file__).resolve().parent
META = json.loads((HERE.parent / "comparisons.jsonl").read_text().splitlines()[0])


def load(root):
    symbols, _ = w.resolve_evaluation_symbols(root, None, universe="NIFTY_200")
    bars = w.load_provider_daily_bars(root, symbols, provider="nse-bhavcopy")
    bars = {x: [bar for bar in rows if bar.session <= END] for x, rows in bars.items()}
    sectors = w.load_sector_map(root, universe="NIFTY_200")
    digest = hashlib.sha256()
    for x, rows in sorted(bars.items()):
        s.validate(rows)
        digest.update(repr((x, sectors[x], rows)).encode())
    if digest.hexdigest() != META["sha256"] or len(symbols) != 200:
        raise ValueError("input revision changed")
    data = {x: w.prepare_symbol_series(rows) for x, rows in bars.items()}
    cross = w.compute_daily_cross_section(data)
    days = cross[0]
    membership = w.load_membership_evidence(root, start=START, end=END)
    if [m.identity_sha256 for m in membership.snapshots] != [
        row[3] for row in META["snapshots"]
    ]:
        raise ValueError("membership changed")
    return data, cross, sectors, membership, [d for d in days if START <= d <= END]


def cohort(data, membership, d):
    snap = membership.snapshot_for(d)
    return data.keys() if snap is None else data.keys() & snap.members


def regime(cross, d):
    return ("positive" if cross[1][d] > 0 else "nonpositive") + (
        "_broad" if cross[4][d] >= 50 else "_narrow"
    )


def write_csv(path, rows):
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def diagnose(cross, curve, history, ledger):
    groups = {}
    for day, reason, entry, age, net, gross in ledger:
        if day.year > 2020:
            continue
        for label in (
            "all",
            "exit_" + reason,
            "entry_" + entry,
            "days_1_5" if age <= 5 else "days_6_plus",
        ):
            g = groups.setdefault(label, {"trades": 0, "net": 0, "gross": 0, "wins": 0})
            g["trades"] += 1
            g["wins"] += int(net > 0)
            g["net"] += net
            g["gross"] += gross
    previous = dict(zip(cross[0][1:], cross[0][:-1], strict=True))
    totals = {}
    for n, (day, equity, turn, fee, reserve, basis, market) in enumerate(history):
        for label in (
            str(day.year),
            "early" if day.year < 2021 else "late",
            ("early_" if day.year < 2021 else "late_") + regime(cross, previous[day]),
        ):
            g = totals.setdefault(
                label,
                {
                    "days": 0,
                    "net": 0.0,
                    "turnover": 0.0,
                    "fees": 0.0,
                    "exposure": 0.0,
                    "open_gross": 0.0,
                    "reserve": 0.0,
                },
            )
            g["days"] += 1
            g["net"] += equity - curve[n]
            g["fees"] += fee
            g["turnover"] += turn
            g["exposure"] += market / (equity + reserve)
            g["open_gross"] = market - basis
            g["reserve"] = reserve
    for g in totals.values():
        g["exposure"] /= g["days"]
    early = totals["early"]
    check = (
        groups["all"]["gross"] + early["open_gross"] - early["fees"] - early["reserve"]
    )
    if abs(check - early["net"]) > 0.01:
        raise ValueError("ledger mismatch")
    return {"closed_through_2020": groups, "daily": totals}


def references(panel):
    data, cross, sectors, membership, days = panel
    ranks = {}
    for i, d in enumerate(cross[0]):
        if START <= d <= END:
            ranks[d] = s.rankings(data, cross, i, cohort(data, membership, d))
            ranks[d]["regime"] = regime(cross, d)
    reports = {}
    saved = s.metrics

    def trace(values, n):
        captured[:] = values
        return saved(values, n)

    for p in ("swing-growth-v3", "swing-growth-v4"):
        for cost in (25, 50, 100):
            args = (data, cross[0], ranks, sectors, p, START, END, cost)
            curve, history, ledger, metrics = baseline.replay(*args)
            captured = []
            with patch.object(s, "metrics", trace):
                expected = original.replay(*args)
            if curve != captured or metrics != expected:
                raise ValueError("reference diverged")
            reports[p, cost] = (
                curve,
                [r[2] for r in history],
                metrics["exposure"],
                metrics["large_moves"],
            )
            if cost == 25:
                out = diagnose(cross, curve, history, ledger)
                out["full"] = metrics
                print(p, metrics, out["daily"]["early"], flush=True)
                (HERE / f"{p}.json").write_text(json.dumps(out, indent=2))
    return reports


if __name__ == "__main__":
    references(load(Path(sys.argv[1])))
