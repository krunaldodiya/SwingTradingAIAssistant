"""Same-industry paired outcomes and observed shortlist turnover."""

import json
from collections import Counter, defaultdict
from itertools import pairwise
from math import isfinite
from pathlib import Path
from statistics import fmean, median

import delivery_peer_panel as panel
from delivery_reference_diagnostic import checksum

OUTPUT = Path(__file__).with_name("delivery_peer_outcomes_v1.json")


def stats(rows):
    def mean(fn):
        return fmean(fmean(fn(a, b) for a, b in row) for row in rows)

    return {
        "dates": len(rows),
        "pairs": sum(map(len, rows)),
        "original_pct": mean(lambda a, b: a),
        "trial_pct": mean(lambda a, b: b),
        "original_positive_pct": mean(lambda a, b: max(0, a)),
        "original_negative_pct": mean(lambda a, b: min(0, a)),
        "trial_positive_pct": mean(lambda a, b: max(0, b)),
        "trial_negative_pct": mean(lambda a, b: min(0, b)),
        "gap_pp": mean(lambda a, b: b - a),
        "median_date_gap_pp": median(fmean(b - a for a, b in row) for row in rows),
        "original_win_pct": 100 * mean(lambda a, b: a > 0),
        "trial_win_pct": 100 * mean(lambda a, b: b > 0),
        "original_ahead_pct": 100 * mean(lambda a, b: a > b),
        "trial_ahead_pct": 100 * mean(lambda a, b: b > a),
        "tie_pct": 100 * mean(lambda a, b: a == b),
    }


def pairs(row, cost, exit_date):
    result = []
    for a, b in zip(row["native"], row["trial"], strict=True):
        if a == b:
            continue
        if row["labels"][a] != row["labels"][b]:
            raise ValueError("industry mismatch")
        values = []
        for s in (a, b):
            record = row["future"][s]
            if record["exit"] != exit_date:
                raise ValueError("outcome horizon mismatch")
            reason, value = record["outcomes"][str(cost)]
            if (reason == "measured") != (value is not None) or (
                value is not None and not isfinite(value)
            ):
                raise ValueError("invalid outcome")
            if value is not None:
                values.append(value)
        if len(values) == 2:
            result.append(tuple(values))
    return result


def periods(day, exit_date, i):
    groups = ["all"]
    start, end = int(day[:4]), int(exit_date[:4])
    if 2016 <= start <= end <= 2025:
        groups.extend(["decade", f"offset_{i % 21}"])
        if not start <= 2021 <= end:
            groups.append("without_2021")
    for lo, hi in (
        (2015, 2015),
        (2016, 2020),
        (2021, 2025),
        (2023, 2025),
        (2026, 2026),
    ):
        if lo <= start <= end <= hi:
            groups.append(f"{lo}-{hi}")
    return groups


def analyze(rows, cost):
    groups = defaultdict(list)
    counts = Counter()
    for i, r in enumerate(rows):
        n = len(set(r["native"]) - set(r["trial"]))
        if not n:
            continue
        counts.update(changed=1, swaps=n)
        if i + 21 >= len(rows):
            counts.update(terminal_dates=1, terminal_pairs=n)
            continue
        end = rows[i + 21]["day"]
        matched = pairs(r, cost, end)
        if len(matched) != n:
            counts.update(incomplete_dates=1, missing_pairs=n - len(matched))
        if not matched:
            continue
        for key in periods(r["day"], end, i):
            groups["available_" + key].append(matched)
            if len(matched) == n:
                groups[key].append(matched)
    return {
        "extra": cost,
        "counts": dict(counts),
        "groups": {k: stats(v) for k, v in groups.items()},
    }


def load():
    path = panel.PRIVATE / "accounts.json"
    doc = json.loads(path.read_bytes())
    saved = doc["records"]
    if (
        doc["source"] != panel.SOURCE
        or checksum(panel.trial.OUTPUT) != panel.SOURCE
        or doc["runner"] != checksum(Path(panel.__file__))
        or saved["label"] != checksum(Path(panel.daytime.__file__))
        or saved["outcome"] != checksum(Path(panel.forward_model.__file__))
    ):
        raise ValueError("source mismatch")
    rows = saved["sessions"]
    if any(a["day"] >= b["day"] for a, b in pairwise(rows)):
        raise ValueError("invalid calendar")
    return path, rows


def main():
    path, rows = load()
    ref = json.loads(panel.trial.OUTPUT.read_bytes())
    results = []
    for trial in ref["results"]:
        result = analyze(rows, trial["account"]["extra_round_trip_bps"])
        expected = trial["counts"]
        if (len(rows), result["counts"]["changed"], result["counts"]["swaps"]) != (
            expected["reviews"],
            expected["changed"],
            expected["promoted"],
        ):
            raise ValueError("mismatched shortlist")
        results.append(result)
    churn = {
        key: sum(len(set(b[key]) - set(a[key])) for a, b in pairwise(rows))
        for key in ("native", "trial")
    }
    with OUTPUT.open("x") as fp:
        json.dump(
            {
                "runner": checksum(Path(__file__)),
                "private": checksum(path),
                "transitions": len(rows) - 1,
                "churn": churn,
                "results": results,
            },
            fp,
            allow_nan=False,
            indent=2,
        )
        fp.write("\n")


if __name__ == "__main__":
    main()
