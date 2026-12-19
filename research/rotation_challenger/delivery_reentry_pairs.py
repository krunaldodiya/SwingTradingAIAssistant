"""Equal evenings and holding horizons for flat, previously observed issuers."""

import json
from collections import Counter
from math import isfinite
from pathlib import Path
from statistics import fmean, median

import delivery_peer_outcomes as panel
import delivery_reentry_losses as base
from delivery_reference_diagnostic import checksum

SOURCE = "be11f832ad3066a08eed169a8e263b006fd0c56e6cac61149a7ff2c6d4af0830"
PEER = "875d0cd5ac12d223343076b116530275cc5eb6c2bf9a17107f7fce48ac884260"
OUTPUT = Path(__file__).with_name("delivery_reentry_pairs_v1.json")


def candidates(names, known, closed, active, opening):
    count = Counter(known.get(s) for s in names)
    return {
        s: base.group(closed[k], opening)
        for s in names
        if (k := known.get(s)) in closed and k not in active and count[k] == 1
    }


def classify(rows, sessions):
    active = Counter()
    known, closed = {}, {}
    result = []
    for i, (row, session) in enumerate(zip(rows, sessions, strict=True)):
        if row["date"] != session["day"]:
            raise ValueError("different decision evening")
        for _, s, issuer, *_ in row["orders"] + row["book"]:
            if not issuer or known.setdefault(s, issuer) != issuer:
                raise ValueError("ambiguous identity")
        marks, flow = base.marks(row)
        active.update(flow)
        for issuer in active.keys() - marks.keys():
            if flow[issuer] == 0:
                raise ValueError("unverified closing fill")
            closed[issuer] = (i, active.pop(issuer))
        if marks.keys() != active.keys():
            raise ValueError("missing purchase")
        result.append(candidates(session["native"], known, closed, active, i + 1))
    return result


def score(groups, row, end, extra):
    samples = ([], [])
    missing = False
    for s, label in groups.items():
        record = row["future"][s]
        reason, value = record["outcomes"][str(extra)]
        if (
            record["exit"] != end
            or (reason == "measured") != (value is not None)
            or (value is not None and not isfinite(value))
        ):
            raise ValueError("invalid future observation")
        if value is None:
            missing = True
        else:
            samples[int(label != "recent_loss")].append(value)
    return None if missing or not all(samples) else samples


def summary(samples):
    if not samples:
        return {"dates": 0}
    gaps = [fmean(x) - fmean(y) for _, x, y in samples]
    result = {
        "dates": len(samples),
        "gap_pp": fmean(gaps),
        "median_gap_pp": median(gaps),
        "ahead": sum(d > 0 for d in gaps),
    }
    for i, key in ((1, "recent_loss"), (2, "other")):
        result[key] = {
            "n": sum(len(r[i]) for r in samples),
            "return_pct": fmean(fmean(r[i]) for r in samples),
            "win_pct": 100 * fmean(fmean(v > 0 for v in r[i]) for r in samples),
            "downside_pp": fmean(fmean(min(0, v) for v in r[i]) for r in samples),
        }
    result["win_gap_pp"] = result["recent_loss"]["win_pct"] - result["other"]["win_pct"]
    return result


def report(samples):
    separate = []
    for r in samples:
        if not separate or r[0] > separate[-1][0] + 21:
            separate.append(r)
    return {"all": summary(samples), "separate": summary(separate)}


def analyze(rows, sessions, extra):
    groups = classify(rows, sessions)
    counts = Counter()
    samples = {"all_other": [], "same_recency": []}
    for i, g in enumerate(groups):
        counts.update(g.values())
        counts["total"] += len(sessions[i]["native"])
        if "recent_loss" not in g.values() or len(set(g.values())) < 2:
            continue
        counts["paired"] += 1
        if i + 21 >= len(rows):
            counts["unfinished"] += 1
            continue
        for key, bucket in samples.items():
            selected = (
                g
                if key == "all_other"
                else {s: v for s, v in g.items() if v.startswith("recent_")}
            )
            pair = score(selected, sessions[i], sessions[i + 21]["day"], extra)
            if pair:
                bucket.append((i, *pair))
    periods = {}
    for lo, hi in (
        (2015, 2026),
        (2016, 2020),
        (2021, 2025),
        (2016, 2025),
        (2022, 2025),
    ):
        periods[f"{lo}-{hi}"] = {
            key: report(
                [
                    r
                    for r in values
                    if str(lo) <= rows[r[0]]["date"][:4]
                    and rows[r[0] + 21]["date"][:4] <= str(hi)
                ]
            )
            for key, values in samples.items()
        }
    return {"counts": dict(counts), "periods": periods}


def calculate():
    path, sessions = panel.load()
    if (
        checksum(panel.OUTPUT) != PEER
        or checksum(path) != json.loads(panel.OUTPUT.read_bytes())["private"]
        or checksum(base.OUTPUT) != SOURCE
        or base.calculate() != json.loads(base.OUTPUT.read_bytes())
    ):
        raise ValueError("changed reentry or forward histories")
    return {
        "runner": checksum(Path(__file__)),
        "source": SOURCE,
        "panel": PEER,
        "accounts": {
            k: analyze(rows, sessions, int(k.split("_")[-1]))
            for k, rows in base.source.accounts().items()
        },
    }


if __name__ == "__main__":
    results = calculate()
    with OUTPUT.open("x") as file:
        json.dump(results, file, allow_nan=False, indent=2)
        file.write("\n")
