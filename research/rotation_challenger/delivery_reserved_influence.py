"""Exploratory concentration checks on already matched same-allocation dates."""

import json
from collections import Counter, defaultdict
from itertools import product
from pathlib import Path
from statistics import fmean, median

import delivery_reserved_rank as funded
from delivery_reference_diagnostic import checksum

rank = funded.rank
PIN = "aaca32b68418f09523c6b8311e5b317e59eb55939cfafc0f25bcbe14174919bf"
OUTPUT = Path(__file__).with_name("delivery_reserved_influence_v1.json")


def pairs(obs, positions, cost):
    bands = defaultdict(lambda: [[], []])
    for s, rec in obs.items():
        delta, place = positions[s]
        if not delta or not rec["issuer"]:
            continue
        bands[min(2, (place - 1) // 5)][int(delta > 0)].append(s)
    result = {}
    for band, (low, high) in bands.items():
        for a, b in product(low, high):
            x, y = obs[a][str(cost)][2], obs[b][str(cost)][2]
            result[band, a, b] = None if x is None or y is None else y - x
    return result


def gap(values):
    bands = defaultdict(list)
    for (band, _, _), v in values.items():
        bands[band].append(v)
    return fmean(fmean(group) for group in bands.values())


def fresh_pairs(candidates, symbols, seen, i):
    new = {}
    for key, value in candidates.items():
        _, a, b = key
        ids = tuple(sorted(symbols[s][0] for s in (a, b)))
        if i - seen.get(ids, -21) > 20:
            new[key] = value
        seen[ids] = i
    return new


def extract(data, records, cost):
    flags = rank.signals(records["cases"], records["daily"])
    seen = {}
    result = {}
    fresh = {}
    for i, (row, (_, positions)) in enumerate(
        zip(records["cases"], flags, strict=True)
    ):
        day, obs = data[i]
        amounts = funded.classify(row, obs, cost)
        selected = {s: obs[s] for s, (label, _) in amounts.items() if label == "same"}
        candidates = pairs(selected, positions, cost)
        new = fresh_pairs(candidates, row["case"]["symbols"], seen, i)
        if (
            day < "2016"
            or i + 21 >= len(data)
            or data[i + 21][0] >= "2026"
            or not candidates
            or rank.matched(selected, positions, cost, True, Counter()) is None
        ):
            continue
        result[i] = candidates
        if new:
            fresh[i] = new
    return result, fresh


def describe(samples, days):
    if not samples:
        return {"evenings": 0}
    values = {i: gap(v) for i, v in samples.items()}
    ordered = sorted(values.values())
    annual = {}
    for year in range(2016, 2026):
        x = [v for i, v in values.items() if int(days[i][:4]) == year]
        if x:
            annual[str(year)] = [len(x), fmean(x)]
    offsets = []
    for j in range(21):
        x = [v for i, v in values.items() if i % 21 == j]
        offsets.append([len(x), fmean(x) if x else None])
    drop_year = [
        fmean(x)
        for year in annual
        if (x := [v for i, v in values.items() if days[i][:4] != year])
    ]
    return {
        "evenings": len(values),
        "pair_appearances": sum(map(len, samples.values())),
        "gap_pp": fmean(ordered),
        "median_pp": median(ordered),
        "positive": sum(v > 0 for v in ordered),
        "without_best_5_pp": fmean(ordered[:-5]) if len(ordered) > 5 else None,
        "lowest_leave_year_out_pp": min(drop_year, default=None),
        "years": annual,
        "offsets": offsets,
    }


def shared(left, right):
    return {
        i: {k: left[i][k] for k in keys}
        for i in sorted(left.keys() & right.keys())
        if (keys := sorted(left[i].keys() & right[i].keys()))
    }


def calculate():
    original = rank.amended.audit.verified_json(funded.OUTPUT, PIN)
    if funded.calculate() != original:
        raise ValueError("funding reproduction failed")
    data = rank.panel.load()
    days = [d for d, _ in data]
    rows = []
    groups = []
    for (records, info, _), base in zip(
        rank.amended.load(), original["results"], strict=True
    ):
        rank.panel.verify_shortlists(data, records)
        cost = info["extra"]
        cases, fresh = extract(data, records, cost)
        full = describe(cases, days)
        n, v = base["groups"]["same"]["equal"]["bands"]["decade"]
        if (
            cost != base["extra"]
            or n != full["evenings"]
            or abs(v - full["gap_pp"]) > 1e-10
        ):
            raise ValueError("same-allocation sample drift")
        rows.append({"extra": cost, "full": full, "fresh": describe(fresh, days)})
        groups.append((cases, fresh))
    for i, row in enumerate(rows):
        for j, label in enumerate(("common", "common_fresh")):
            row[label] = describe(shared(groups[i][j], groups[1 - i][j]), days)
    return {"runner": checksum(Path(__file__)), "funding": PIN, "results": rows}


if __name__ == "__main__":
    doc = calculate()
    with OUTPUT.open("x") as fp:
        json.dump(doc, fp, indent=2, allow_nan=False)
        fp.write("\n")
