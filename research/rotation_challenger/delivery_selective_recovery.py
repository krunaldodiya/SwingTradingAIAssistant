"""Compare high-water episodes and identical calendar windows after sizing."""

import json
from math import isclose, isfinite, sqrt
from pathlib import Path
from statistics import fmean

import delivery_selective_history as history
import delivery_winner_audit as audit
from delivery_reference_diagnostic import checksum

OUTPUT = Path(__file__).with_name("delivery_selective_recovery_v1.json")


def drawdowns(path):
    if not path or any(not isfinite(v) or v <= 0 for v in path):
        raise ValueError("invalid balances")
    depths = []
    episodes = []
    peak = trough = 0
    for i, value in enumerate(path):
        if value >= path[peak]:
            if trough != peak:
                episodes.append((peak, trough, i))
            peak = trough = i
        elif value < path[trough]:
            trough = i
        depths.append(100 * (path[peak] - value) / path[peak])
    if peak != trough:
        episodes.append((peak, trough, None))
    return depths, episodes


def burden(depths):
    return {
        "sessions": len(depths),
        "below_peak": sum(v > 0 for v in depths),
        "mean_pct": fmean(depths),
        "rms_pct": sqrt(fmean(v * v for v in depths)),
        **{f"at_least_{t}": sum(v >= t for v in depths) for t in (10, 20, 25)},
    }


def interval(path, i, j):
    if not 0 <= i < j < len(path):
        raise ValueError("invalid interval")
    return (100 * (path[j] - path[i]) / path[i], max(drawdowns(path[i : j + 1])[0]))


def compare_windows(days, base, new, length=252):
    if (
        not (len(days) == len(base) == len(new))
        or sorted(set(days)) != days
        or length < 1
    ):
        raise ValueError("different calendars")

    def delta(i, j):
        a, b = interval(base, i, j)
        c, d = interval(new, i, j)
        return {"delta_return_pp": c - a, "dd_reduction_pp": b - d}

    ends = {d[:4]: i for i, d in enumerate(days) if "2016" <= d[:4] <= "2025"}
    start = next(i for i, d in enumerate(days) if d[:4] == "2016") - 1
    end = max(ends.values())
    if start < 0 or end - start < length:
        raise ValueError("missing window")
    annual = {}
    prev = start
    for y, j in ends.items():
        annual[y] = delta(prev, j)
        prev = j
    windows = [delta(j - length, j) for j in range(start + length, end + 1)]
    return {
        "annual": annual,
        "rolling": {
            "windows": len(windows),
            "better_return": sum(w["delta_return_pp"] > 0 for w in windows),
            "smaller_loss": sum(w["dd_reduction_pp"] > 0 for w in windows),
            "both_material": sum(min(w.values()) >= 1 for w in windows),
            "both_worse_material": sum(max(w.values()) <= -1 for w in windows),
            "mean": {k: fmean(w[k] for w in windows) for k in windows[0]},
        },
    }


def review(days, path, expected, left, right):
    depths, episodes = drawdowns(path)
    peak, trough, end = max(episodes, key=lambda e: depths[e[1]])
    if [days[peak], days[trough], days[end] if end is not None else None] != [
        expected[k] for k in ("peak", "trough", "recovery")
    ] or not isclose(depths[trough], expected["max_drawdown_pct"], abs_tol=1e-8):
        raise ValueError("peak history mismatch")
    groups = {"all": depths, "outside": depths[:left] + depths[right + 1 :]}
    for lo, hi in (("2016", "2020"), ("2021", "2025")):
        groups[lo + "-" + hi] = [
            x for d, x in zip(days, depths, strict=True) if lo <= d[:4] <= hi
        ]
    return {
        "depth": {name: burden(g) for name, g in groups.items()},
        "episodes": [
            {
                "peak": days[i],
                "low": days[j],
                "recovered": days[k] if k is not None else None,
                "depth_pct": depths[j],
                "observed_sessions": (k if k is not None else len(days) - 1) - i,
            }
            for i, j, k in episodes
            if depths[j] >= 10 or k is None
        ],
    }


def compare(control, trial, base, new):
    days = [r["date"] for r in base]
    if days != [r["date"] for r in new] or len(days) != 2961:
        raise ValueError("missing sessions")
    paths = {}
    recoveries = {}
    for name, account, rows in (("daily", control, base), ("selective", trial, new)):
        audit.verify_control(account, rows)
        audit.sales.verify_nav(rows)
        paths[name] = [r["nav"] for r in rows]
        if paths[name][0] != 1000000:
            raise ValueError("opening cash")
        recoveries[name] = account["recovery"]
    peaks = sorted({days.index(r["peak"]) for r in recoveries.values()})
    troughs = {days.index(r["trough"]) for r in recoveries.values()}
    if len(troughs) != 1:
        raise ValueError("no shared trough")
    trough = troughs.pop()
    ends = sorted({days.index(r["recovery"]) for r in recoveries.values()})
    return {
        "extra": trial["extra_round_trip_bps"],
        "account": {
            k: review(days, v, recoveries[k], peaks[0], ends[-1])
            for k, v in paths.items()
        },
        "common_periods": {
            days[i] + " to " + days[j]: {
                k: interval(v, i, j)[0] for k, v in paths.items()
            }
            for i in peaks
            for j in [trough, *ends]
        },
        "windows": compare_windows(days, paths["daily"], paths["selective"]),
    }


def main():
    path = history.PRIVATE / "accounts.json"
    saved = json.loads(path.read_bytes())
    if (
        saved["source"] != history.SOURCE
        or checksum(history.trial.OUTPUT) != history.SOURCE
        or saved["runner"] != checksum(Path(history.__file__))
        or [r["extra"] for r in saved["records"]] != [0, 25]
    ):
        raise ValueError("changed private input")
    base = {r["extra"]: r["rows"] for r in audit.sales.paths.books()}
    controls = {
        r["extra_round_trip_bps"]: r
        for r in json.loads(history.trial.windows.CONTROL.read_bytes())["results"]
        if r["cohort"] == "bear_hold" and r["cap_fraction"]
    }
    trials = json.loads(history.trial.OUTPUT.read_bytes())["results"]
    results = []
    for row, ref in zip(saved["records"], trials, strict=True):
        k = row["extra"]
        if k != ref["extra"] or k != ref["trial"]["extra_round_trip_bps"]:
            raise ValueError("different costs")
        results.append(compare(controls[k], ref["trial"], base[k], row["rows"]))
    with OUTPUT.open("x") as f:
        json.dump(
            {
                "private": checksum(path),
                "source": history.SOURCE,
                "runner": checksum(Path(__file__)),
                "results": results,
            },
            f,
            indent=2,
            allow_nan=False,
        )
        f.write("\n")


if __name__ == "__main__":
    main()
