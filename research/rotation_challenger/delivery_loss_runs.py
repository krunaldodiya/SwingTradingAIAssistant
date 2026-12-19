"""Complete loss runs and observable precursors for 4 matched delivery accounts."""

import json
from collections import Counter, defaultdict
from itertools import groupby
from math import fsum, isfinite, prod
from pathlib import Path
from statistics import fmean

import delivery_streak_replay as source
from delivery_reference_diagnostic import checksum
from portfolio_research import paper_digest

OUTPUT = Path(__file__).with_name("delivery_loss_runs_v1.json")


def runs(rows, *, compound):
    if (
        not rows
        or any(not isfinite(x) for _, x in rows)
        or any(a[0] > b[0] for a, b in zip(rows, rows[1:], strict=False))
    ):
        raise ValueError("invalid chronology")
    records = []
    cursor = 0
    for negative, items in groupby(rows, key=lambda r: r[1] < 0):
        block = list(items)
        cursor += len(block)
        if negative:
            loss = (
                100 * (prod(1 + r for _, r in block) - 1)
                if compound
                else fsum(r for _, r in block)
            )
            records.append(
                {
                    "start": block[0][0],
                    "end": block[-1][0],
                    "n": len(block),
                    "loss": loss,
                    "through_cutoff": cursor == len(rows),
                }
            )
    return {
        "observations": len(rows),
        "losses": sum(x < 0 for _, x in rows),
        "runs": records,
    }


def summary(rows):
    return {
        "n": len(rows),
        "mean_bps": fmean(rows) * 10000 if rows else None,
        "negative": sum(v < 0 for v in rows),
    }


def precursors(daily, start):
    depth = 0
    prev = start
    buckets = defaultdict(list)
    for i, (date, nav, _, _, _) in enumerate(daily):
        change = nav / prev - 1
        if i:
            lag = daily[i - 1]
            state = "3+" if depth >= 3 else str(depth)
            for era in ("all", period(date)):
                for tag in ("all", lag[-1]):
                    buckets[era, tag, state].append(change)
                    buckets[era, tag, "any"].append(change)
        depth = depth + 1 if change < 0 else 0
        prev = nav
    return {"|".join(k): summary(v) for k, v in sorted(buckets.items())}


def period(date):
    year = int(date[:4])
    if year in (2015, 2026):
        return str(year)
    return "2016-20" if year < 2021 else "2021-25"


def delayed(daily, start):
    """At the third loss only, skip the next session before measuring 5 more."""
    depth = 0
    prev = start
    values = defaultdict(list)
    last = -1
    for i, (d, nav, _, _, regime) in enumerate(daily):
        depth = depth + 1 if nav < prev else 0
        prev = nav
        if depth != 3 or i <= last or i + 6 >= len(daily):
            continue
        end = daily[i + 6]
        if period(d) != period(end[0]):
            continue
        last = i + 6
        change = end[1] / daily[i + 1][1] - 1
        for segment in ("all", period(d)):
            for tag in ("any", regime):
                values[segment, tag].append(change)
    return {"|".join(k): summary(v) for k, v in sorted(values.items())}


def analyze(account):
    start = account["capital"]
    prev = start
    daily = account["daily"]
    if len({d[0] for d in daily}) != len(daily):
        raise ValueError("duplicate trading date")
    returns = []
    closes = {}
    for d, nav, cash, _, _ in daily:
        if not nav > 0 or not -0.01 <= cash <= nav + 0.01:
            raise ValueError("invalid equity")
        returns.append((d, nav / prev - 1))
        closes[d[:7]] = nav
        prev = nav
    monthly = []
    prev = start
    for m, nav in closes.items():
        monthly.append((m, nav / prev - 1))
        prev = nav
    if monthly[-1][0] != "2026-12" or len(monthly) != 144:
        raise ValueError("unmatched month grid")
    trips = account["trips"]
    grouped = defaultdict(list)
    for t in trips:
        grouped[t["exit"]].append(t["net_pnl"])
    batches = [(d, fsum(values)) for d, values in grouped.items()]
    trades = [(r["exit"], r["net_pnl"]) for r in trips]
    return {
        "daily": runs(returns, compound=True),
        "monthly": runs(monthly[:-1], compound=True),
        "december_partial_pct": 100 * monthly[-1][1],
        "trade": runs(trades, compound=False),
        "exit_dates": runs(batches, compound=False),
        "open_excluded": account["open_count"],
        "after_losses": precursors(daily, start),
        "delayed_5": delayed(daily, start),
    }


def decline(a, b):
    # Decompose cumulative returns relative to each account's value on the shared peak.
    rows = Counter()
    for x, y in zip(a["daily"], b["daily"], strict=True):
        if x[0] != y[0]:
            raise ValueError("different sessions")
        if x[0] == "2018-09-07":
            peaks = x[1], y[1]
            prev = x, y
        if not "2018-09-07" < x[0] <= "2020-03-23":
            continue
        gains = []
        for i, (old, new) in enumerate(zip(prev, (x, y), strict=True)):
            weight = (old[1] - old[2]) / peaks[i]
            if weight <= 0:
                raise ValueError("zero starting exposure")
            gross = (new[1] - old[1] + new[3]) / peaks[i]
            gains.append((weight, gross / weight, new[3] / peaks[i]))
        (u, p, c), (v, q, d) = gains
        rows["exposure_pp"] += 100 * (v - u) * (p + q) / 2
        rows["payoff_pp"] += 100 * (q - p) * (v + u) / 2
        rows["fees_pp"] += 100 * (c - d)
        rows["sessions"] += 1
        prev = x, y
    gap = 100 * (prev[1][1] / peaks[1] - prev[0][1] / peaks[0])
    if abs(gap - sum(rows[k] for k in ("exposure_pp", "payoff_pp", "fees_pp"))) > 1e-7:
        raise ValueError("unbalanced attribution")
    return {**rows, "gap_pp": gap}


def main():
    path = source.PRIVATE / "accounts.json"
    doc = json.loads(path.read_bytes())
    if doc["source"] != source.SOURCE or doc["runner"] != checksum(
        Path(source.__file__)
    ):
        raise ValueError("source mismatch")
    base = json.loads(source.full.study.OUTPUT.read_bytes())
    higher = json.loads(source.full.OUTPUT.read_bytes())
    accounts = {(r["label"], r["extra"]): r for r in doc["records"]}
    results = []
    for arm in higher["results"]:
        extra = arm["extra"]
        (normal,) = [
            r
            for r in base["results"]
            if r["cohort"] == "bear_hold"
            and r["cap_fraction"]
            and r["extra_round_trip_bps"] == extra
        ]
        for label, reference in (("daily", normal), ("full", arm["trial"])):
            account = accounts[label, extra]
            if any(account[k] != reference[k] for k in ("nav_sha256", "fills_sha256")):
                raise ValueError("reference mismatch")
            curve = [account["capital"], *(x[1] for x in account["daily"])]
            if paper_digest(curve) != reference["nav_sha256"]:
                raise ValueError("altered daily equity")
            results.append({"arm": label, "extra": extra, **analyze(account)})
    out = {
        "private_sha256": checksum(path),
        "runner": checksum(Path(__file__)),
        "results": results,
        "declines": [
            decline(accounts["daily", k], accounts["full", k]) for k in (0, 25)
        ],
    }
    with OUTPUT.open("x") as fp:
        json.dump(out, fp, allow_nan=False, indent=2)
        fp.write("\n")


if __name__ == "__main__":
    main()
