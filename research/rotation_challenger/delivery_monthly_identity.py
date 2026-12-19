"""Retrospective roster cross-checks only. No observations enter selection."""

import json
from collections import Counter
from math import fsum, isfinite
from pathlib import Path
from statistics import fmean

import delivery_carried_quotes as history
import delivery_daily_membership as audit
import industry_month_end as archive
from delivery_reference_diagnostic import checksum

HERE = Path(__file__).parent
OUTPUT = HERE / "delivery_monthly_identity_v1.json"
REPORT = HERE / "industry_month_end_v1.json"
PIN = "66c6c81e13460ca3c5e63be9aa45368e2db41ab386ea5c038bc14fb5df410b60"


def review(row, anchor, roster, picks):
    held = Counter()
    for _, symbol, _, qty, price in row["book"]:
        if not all(isfinite(x) and x > 0 for x in (qty, price)):
            raise ValueError("invalid holding")
        held[symbol] += qty * price
    ids = audit.bind(held, anchor)
    nav = row["nav"]
    if not isfinite(nav) or nav <= 0 or fsum(held.values()) > nav + 0.01:
        raise ValueError("invalid value")
    missing = [v for s, v in held.items() if not audit.bind([s], anchor) <= roster]
    return {
        "held": len(held),
        "unmatched": len(missing),
        "unmatched_in_picks": len((ids - roster) & picks),
        "unmatched_nav_pct": 100 * fsum(missing) / nav,
    }


def inspect(signal, accounts, anchor, roster):
    pool = audit.bind(signal["pool"], anchor)
    picks = audit.bind(signal["native"], anchor)
    if not picks <= pool or any(r["date"] != signal["day"] for r in accounts.values()):
        raise ValueError("misaligned review")
    return {
        "pool": len(pool),
        "pool_missing": len(pool - roster),
        "picks": len(picks),
        "picks_missing": len(picks - roster),
        "accounts": {k: review(r, anchor, roster, picks) for k, r in accounts.items()},
    }


def calculate():
    panel = audit.panel
    path, rows = panel.load()
    if (
        checksum(REPORT) != PIN
        or checksum(panel.OUTPUT) != audit.SOURCE
        or checksum(path) != json.loads(panel.OUTPUT.read_bytes())["private"]
    ):
        raise ValueError("changed inputs")
    monthly = archive.monthly()
    if {str(day): v[0] for day, v in monthly.items()} != json.loads(
        REPORT.read_bytes()
    )["months"]:
        raise ValueError("different monthly bindings")
    anchor, meta = audit.engine.snapshot(
        archive.archive.ROOT.parents[1], "nifty500", "nifty100-nifty500.json", 501
    )
    if (
        meta
        != json.loads((HERE / "universe_sources.json").read_bytes())["snapshots"][
            "nifty500"
        ]
    ):
        raise ValueError("different snapshot")
    histories = history.accounts()
    if set(histories) != {"daily_0", "daily_25", "selective_0", "selective_25"}:
        raise ValueError("missing account")
    if any(
        [r["date"] for r in h] != [r["day"] for r in rows] for h in histories.values()
    ):
        raise ValueError("calendar drift")
    lookup = {r["day"]: i for i, r in enumerate(rows)}
    checks = {}
    for day, (record, roster, _) in sorted(monthly.items()):
        i = lookup[str(day)]
        checks[str(day)] = dict(
            unresolved_roster=record["total"] - record["matched"],
            **inspect(
                rows[i], {k: h[i] for k, h in histories.items()}, anchor, roster.keys()
            ),
        )
    totals = {
        k: sum(r[k] for r in checks.values())
        for k in ("pool", "pool_missing", "picks", "picks_missing")
    }
    for name in histories:
        data = [r["accounts"][name] for r in checks.values()]
        totals[name] = {
            "held": sum(r["held"] for r in data),
            "unmatched": sum(r["unmatched"] for r in data),
            "affected": sum(bool(r["unmatched"]) for r in data),
            "mean_pct": fmean(r["unmatched_nav_pct"] for r in data),
            "peak_pct": max(r["unmatched_nav_pct"] for r in data),
        }
    return {
        "months": checks,
        "total": totals,
        "runner": checksum(Path(__file__)),
        "panel": audit.SOURCE,
        "report": PIN,
        "anchor": meta["sha256"],
    }


if __name__ == "__main__":
    result = calculate()
    print(result["total"])
    with OUTPUT.open("x") as stream:
        json.dump(result, stream, allow_nan=False, indent=2)
        stream.write("\n")
