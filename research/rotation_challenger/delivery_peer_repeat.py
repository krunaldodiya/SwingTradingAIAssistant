"""Paired peer outcomes with chronological repeat tags and annual signal decisions."""

import json
from collections import Counter, defaultdict
from pathlib import Path
from statistics import fmean

import delivery_peer_outcomes as prior
from delivery_reference_diagnostic import checksum

OUTPUT = Path(__file__).with_name("delivery_peer_repeat_v1.json")
SOURCE = "875d0cd5ac12d223343076b116530275cc5eb6c2bf9a17107f7fce48ac884260"


def swaps(row):
    return [(a, b) for a, b in zip(row["native"], row["trial"], strict=True) if a != b]


def tag(rows):
    last = {}
    result = []
    for i, row in enumerate(rows):
        keys = [tuple(sorted(pair)) for pair in swaps(row)]
        if len(keys) != len(set(keys)):
            raise ValueError("duplicate comparison")
        result.append(
            ["repeat" if i - last.get(k, -21) <= 20 else "fresh" for k in keys]
            if i >= 20
            else []
        )
        last.update(dict.fromkeys(keys, i))
    return result


def rule(history, cutoff, group):
    observed = [v for d, k, v in history if d < cutoff and k == group]
    if len({d for d, k, _ in history if d < cutoff and k == group}) != len(observed):
        raise ValueError("duplicate training date")
    return len(observed) >= 100 and fmean(observed) >= 1


def measured(row, tags, cost, end):
    result = []
    for (a, b), kind in zip(swaps(row), tags, strict=True):
        values = prior.pairs({**row, "native": [a], "trial": [b]}, cost, end)
        if values:
            result.append((kind, *values[0]))
    return result


def score(events):
    groups = defaultdict(list)
    history = []
    for keys, end, observations, complete in events:
        subsets = defaultdict(list)
        for k, a, b in observations:
            subsets[k].append((a, b))
            subsets["pooled"].append((a, b))
        for k, values in subsets.items():
            history.append((end, k, fmean(b - a for a, b in values)))
            for key in keys:
                groups["available_" + key + "_" + k].append(values)
                if complete:
                    groups[key + "_" + k].append(values)
                    if len(subsets) == 3:
                        groups["common_" + key + "_" + k].append(values)
    return history, {
        k: prior.stats(rows)
        for k, rows in groups.items()
        if k == "decade_pooled"
        or (
            not k.endswith("_pooled")
            and (
                not k.startswith(("common_", "available_"))
                or k.startswith(("common_decade_", "available_decade_"))
            )
        )
    }


def annual(events, history):
    policy = {}
    scored = defaultdict(list)
    for year in range(2016, 2026):
        cutoff = f"{year}-01-01"
        policy[year] = {}
        for group in ("fresh", "repeat", "pooled"):
            train = [v for d, k, v in history if d < cutoff and k == group]
            policy[year][group] = {
                "dates": len(train),
                "gap_pp": fmean(train) if train else None,
                "use_replacement": rule(history, cutoff, group),
            }
    for keys, _, obs, complete in events:
        if not complete or "decade" not in keys:
            continue
        choices = policy[int(keys[-1])]
        for mode in ("grouped", "pooled"):
            pairs = [
                (
                    a,
                    b
                    if choices[k if mode == "grouped" else "pooled"]["use_replacement"]
                    else a,
                )
                for k, a, b in obs
            ]
            scored[mode].append(pairs)
            scored[f"{mode}_{keys[-1]}"].append(pairs)
    return policy, {k: prior.stats(v) for k, v in scored.items()}


def analyze(rows, cost):
    tags = tag(rows)
    counts = Counter()
    events = []
    for i, labels in enumerate(tags):
        if not labels:
            continue
        counts.update(labels)
        if i + 21 >= len(rows):
            counts["terminal"] += len(labels)
            continue
        r = rows[i]
        end = rows[i + 21]["day"]
        obs = measured(r, labels, cost, end)
        counts["missing"] += len(labels) - len(obs)
        if obs:
            keys = prior.periods(r["day"], end, i) + [r["day"][:4]]
            events.append((keys, end, obs, len(obs) == len(labels)))
    history, results = score(events)
    policy, checks = annual(events, history)
    return {
        "extra": cost,
        "counts": dict(counts),
        "groups": results,
        "choices": policy,
        "diagnostic": checks,
    }


def main():
    path, rows = prior.load()
    ref = json.loads(prior.OUTPUT.read_bytes())
    if (
        checksum(prior.OUTPUT) != SOURCE
        or checksum(path) != ref["private"]
        or checksum(Path(prior.__file__)) != ref["runner"]
    ):
        raise ValueError("changed evidence")
    results = []
    for control in ref["results"]:
        cost = control["extra"]
        if prior.analyze(rows, cost) != control:
            raise ValueError("unmatched reference")
        result = analyze(rows, cost)
        if result["groups"]["decade_pooled"] != control["groups"]["decade"]:
            raise ValueError("unmatched decade")
        results.append(result)
    with OUTPUT.open("x") as fp:
        json.dump(
            {
                "runner": checksum(Path(__file__)),
                "reference": SOURCE,
                "results": results,
            },
            fp,
            allow_nan=False,
            indent=2,
        )
        fp.write("\n")


if __name__ == "__main__":
    main()
