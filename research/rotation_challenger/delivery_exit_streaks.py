"""Match 3rd losing exit dates to earlier losing exit dates in the same regime."""

import json
from collections import defaultdict
from math import fsum, isfinite
from pathlib import Path
from statistics import fmean, median

import delivery_loss_runs as runs

OUTPUT = Path(__file__).with_name("delivery_exit_streaks_v1.json")
PERIODS = ((2015, 2015), (2016, 2020), (2021, 2025), (2026, 2026))


def signals(account):
    closed = defaultdict(list)
    for trade in account["trips"]:
        if not isfinite(trade["net_pnl"]):
            raise ValueError("invalid profit")
        closed[trade["exit"]].append(trade["net_pnl"])
    events = []
    streak = 0
    previous = ""
    for i, (date, nav, _, _, regime) in enumerate(account["daily"]):
        if date <= previous or not isfinite(nav) or nav <= 0:
            raise ValueError("invalid close")
        previous = date
        if date in closed:
            streak = streak + 1 if fsum(closed.pop(date)) < 0 else 0
            events.append((i, regime, streak))
    if closed:
        raise ValueError("missing exit date")
    return events


def pair(events, disjoint=False):
    available = defaultdict(list)
    matches = []
    last = -7
    for i, regime, n in events:
        if n in (1, 2):
            available[regime].append(i)
        if n != 3 or (disjoint and i - last <= 6):
            continue
        pool = available[regime]
        j = next(
            (
                x
                for x in reversed(pool)
                if 6 < i - x <= 252 and (not disjoint or x - last > 6)
            ),
            None,
        )
        if j is not None:
            matches.append((i, j))
            pool.remove(j)
            last = i
    return matches


def metrics(rows, pairs):
    if not pairs:
        return {"pairs": 0}

    def change(i):
        return 100 * (rows[i + 6][1] / rows[i + 1][1] - 1)

    a, b = ([change(p[k]) for p in pairs] for k in (0, 1))
    diffs = [x - y for x, y in zip(a, b, strict=True)]
    return {
        "pairs": len(a),
        "third_pct": fmean(a),
        "control_pct": fmean(b),
        "gap_pp": fmean(diffs),
        "median_gap_pp": median(diffs),
        "third_negative_pct": 100 * fmean(x < 0 for x in a),
        "control_negative_pct": 100 * fmean(x < 0 for x in b),
        "third_worst_pct": min(a),
        "control_worst_pct": min(b),
    }


def analyze(account, start, end):
    rows = account["daily"]
    events = [e for e in signals(account) if start <= int(rows[e[0]][0][:4]) <= end]
    eligible = [
        e for e in events if e[0] + 6 < len(rows) and int(rows[e[0] + 6][0][:4]) <= end
    ]
    return {
        "period": [start, end],
        "all_exit_dates": len(events),
        "third": sum(e[2] == 3 for e in events),
        "eligible_third": sum(e[2] == 3 for e in eligible),
        "matched": metrics(rows, pair(eligible)),
        "disjoint": metrics(rows, pair(eligible, True)),
    }


def main():
    path = runs.source.PRIVATE / "accounts.json"
    master = json.loads(runs.OUTPUT.read_bytes())
    if runs.checksum(path) != master["private_sha256"]:
        raise ValueError("changed replay")
    results = []
    for account in json.loads(path.read_bytes())["records"]:
        (ref,) = [
            r
            for r in master["results"]
            if r["arm"] == account["label"] and r["extra"] == account["extra"]
        ]
        if len(signals(account)) != ref["exit_dates"]["observations"]:
            raise ValueError("exit count mismatch")
        results.append(
            {
                "arm": account["label"],
                "extra": account["extra"],
                "windows": [analyze(account, *p) for p in PERIODS],
            }
        )
    with OUTPUT.open("x") as f:
        json.dump(
            {
                "source": runs.checksum(runs.OUTPUT),
                "runner": runs.checksum(Path(__file__)),
                "results": results,
            },
            f,
            indent=2,
            allow_nan=False,
        )
        f.write("\n")


if __name__ == "__main__":
    main()
