"""Compare matched portfolios conditioned on observable trailing daily-control risk."""

import json
from collections import defaultdict
from math import ceil, isfinite
from pathlib import Path
from statistics import fmean, stdev

import delivery_loss_runs as runs
from delivery_exit_streaks import PERIODS

OUTPUT = Path(__file__).with_name("delivery_exposure_volatility_v1.json")


def classifications(daily, capital):
    prior = capital
    changes = []
    states = []
    last = ""
    for day, nav, cash, _, market in daily:
        if not (
            day > last
            and isfinite(nav)
            and nav > 0
            and -0.01 <= cash <= nav + 0.01
            and market in {"bear", "sideways", "rally"}
            and isfinite(prior)
            and prior > 0
        ):
            raise ValueError("invalid account history")
        changes.append(nav / prior - 1)
        states.append(
            None
            if len(changes) < 252
            else (
                "elevated" if stdev(changes[-20:]) > stdev(changes[-252:]) else "calm"
            )
        )
        prior = nav
        last = day
    return states


def observations(base, full):
    a, b = base["daily"], full["daily"]
    state = classifications(a, base["capital"])
    if (
        base["extra"] != full["extra"]
        or base["capital"] != full["capital"]
        or len(a) != len(b)
    ):
        raise ValueError("unmatched portfolios")
    for x, y in zip(a, b, strict=True):
        if (
            x[0] != y[0]
            or x[4] != y[4]
            or not (isfinite(y[1]) and y[1] > 0 and -0.01 <= y[2] <= y[1] + 0.01)
        ):
            raise ValueError("unaligned portfolios")
    for i in range(251, len(a) - 5):
        start = int(a[i][0][:4])
        end = int(a[i + 5][0][:4])
        for lo, hi in PERIODS:
            if lo <= start <= end <= hi:
                u, v = (100 * (r[i + 5][1] / r[i + 1][1] - 1) for r in (a, b))
                yield (
                    lo,
                    state[i],
                    a[i][4],
                    i % 4,
                    start,
                    end,
                    u,
                    v,
                    100 * (a[i][2] / a[i][1] - b[i][2] / b[i][1]),
                )


def stats(rows):
    if not rows:
        return {"n": 0}

    def summarize(x):
        return {
            "mean_pct": fmean(x),
            "negative_pct": 100 * fmean(r < 0 for r in x),
            "tail_mean_pct": fmean(sorted(x)[: ceil(len(x) / 20)]),
        }

    return {
        "n": len(rows),
        "daily": summarize([r[6] for r in rows]),
        "full": summarize([r[7] for r in rows]),
        "gap_pp": fmean(r[7] - r[6] for r in rows),
        "exposure_gap_pp": fmean(r[8] for r in rows),
    }


def compare(base, full):
    groups = defaultdict(list)
    for r in observations(base, full):
        groups[r[:2]].append(r)
    results = []
    for lo, hi in PERIODS:
        for state in ("calm", "elevated"):
            rows = groups[lo, state]
            results.append(
                {
                    "period": [lo, hi],
                    "state": state,
                    "all": stats(rows),
                    "without_2021": stats(
                        [r for r in rows if not r[4] <= 2021 <= r[5]]
                    ),
                    "offsets": [
                        stats([r for r in rows if r[3] == i]) for i in range(4)
                    ],
                    "market": {
                        m: stats([r for r in rows if r[2] == m])
                        for m in ("bear", "sideways", "rally")
                    },
                }
            )
    return results


def main():
    path = runs.source.PRIVATE / "accounts.json"
    if runs.checksum(path) != json.loads(runs.OUTPUT.read_bytes())["private_sha256"]:
        raise ValueError("changed replay")
    records = json.loads(path.read_bytes())["records"]
    accounts = {(r["label"], r["extra"]): r for r in records}
    if len(records) != 4 or len(accounts) != 4:
        raise ValueError("unexpected accounts")
    results = []
    for extra in (0, 25):
        rows = compare(accounts["daily", extra], accounts["full", extra])
        for i in (2, 4):
            calm, high = (r["all"]["gap_pp"] for r in rows[i : i + 2])
            rows[i]["screen_pass"] = calm > max(0, high)
        results.append({"extra": extra, "periods": rows})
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
