"""Matched 5-session rank changes with frozen 20-session outcomes."""

import json
from collections import Counter, defaultdict
from math import isfinite
from pathlib import Path
from statistics import fmean

import delivery_peer_outcomes as prior
import delivery_peer_repeat as repeats
import rotation
from delivery_peer_repeat import SOURCE
from delivery_reference_diagnostic import checksum

OUTPUT = Path(__file__).with_name("delivery_rank_direction_v1.json")


def directions(old, now, selected):
    for names in (old, now, selected):
        if len(names) != len(set(names)):
            raise ValueError("duplicate rank")
    positions = {s: i for i, s in enumerate(old)}
    return [
        (i, s, int(positions[s] > i))
        for i, s in enumerate(now)
        if s in selected and s in positions and positions[s] != i
    ]


def bands(old, now, selected):
    by_band = defaultdict(lambda: ([], []))
    for rank, name, side in directions(old, now, selected):
        by_band[rank // 5][side].append(name)
    return [pair for pair in by_band.values() if all(pair)]


def select(rows, i, key):
    if i < 5:
        return []
    return bands(rows[i - 5]["pool"], rows[i]["pool"], rows[i][key])


def value(record, end):
    if record["exit"] != end:
        raise ValueError("wrong exit date")
    result = []
    for cost in ("0", "25"):
        reason, v = record["outcomes"][cost]
        if (reason == "measured") != (v is not None) or (
            v is not None and not isfinite(v)
        ):
            raise ValueError("invalid outcome")
        result.append(v)
    return tuple(result)


def score(groups, values):
    if any(values[s] is None for pair in groups for side in pair for s in side):
        return None
    return tuple(
        fmean(fmean(fn(values[s]) for s in pair[side]) for pair in groups)
        for fn in (float, lambda x: 100 * (x > 0))
        for side in (0, 1)
    )


def stats(records):
    a, b, c, d = map(fmean, zip(*records, strict=True))
    return {
        "n": len(records),
        "falling_pct": a,
        "rising_pct": b,
        "return_gap_pp": b - a,
        "falling_win_pct": c,
        "rising_win_pct": d,
        "win_gap_pp": d - c,
    }


def exact(cells):
    years = defaultdict(list)
    for (year, _), sides in cells.items():
        if all(sides):
            years[year].append(
                tuple(
                    fmean(map(fn, side))
                    for fn in (float, lambda x: 100 * (x > 0))
                    for side in sides
                )
            )
    annual = {year: stats(c) for year, c in years.items()}
    return {
        "years": annual,
        "equal_years": stats(
            [tuple(map(fmean, zip(*c, strict=True))) for c in years.values()]
        ),
    }


def collect(cells, year, moves, data):
    for rank, s, side in moves:
        if None not in data[s]:
            for j, v in enumerate(data[s]):
                cells[j][year, rank][side].append(v)


def advance(results, sign):
    return [r["bps"] for r in results] == [0, 25] and all(
        sign * r["windows"]["decade"][metric] >= 1
        and all(
            sign * r["windows"][half][metric] > 0 for half in ("2016-2020", "2021-2025")
        )
        for r in results
        for metric in ("return_gap_pp", "win_gap_pp")
    )


def analyze(rows, key):
    groups = [select(rows, i, key) for i in range(len(rows))]
    counts = Counter(warmup=5, unmatured=21)
    samples = [defaultdict(list) for _ in range(2)]
    cells = [defaultdict(lambda: ([], [])) for _ in range(2)]
    for i in range(5, len(rows) - 21):
        row = rows[i]
        end = rows[i + 21]["day"]
        tags = prior.periods(row["day"], end, i)
        moves = directions(rows[i - 5]["pool"], row["pool"], row[key])
        data = {s: value(row["future"][s], end) for _, s, _ in moves}
        year = row["day"][:4]
        if "decade" in tags and year == end[:4]:
            collect(cells, year, moves, data)
        if not groups[i]:
            counts["no_match"] += 1
            continue
        scores = [
            score(groups[i], {s: v[j] for s, v in data.items()}) for j in range(2)
        ]
        if None in scores:
            counts["incomplete"] += 1
            continue
        counts["matched"] += 1
        for j, record in enumerate(scores):
            for tag in tags:
                samples[j][tag].append(record)
    if sum(counts.values()) != len(rows):
        raise ValueError("unbalanced dates")
    return {
        "counts": dict(counts),
        "results": [
            {
                "bps": 25 * j,
                "windows": {k: stats(v) for k, v in sample.items()},
                "exact": exact(cells[j]),
            }
            for j, sample in enumerate(samples)
        ],
    }


def substitute(old, row):
    chosen = row["native"]
    moves = directions(old, row["pool"], row["pool"])
    available = defaultdict(list)
    for _, s, up in moves:
        label = row["labels"][s]
        if not up and s not in chosen and rotation.has_industry_label(label):
            available[label].append(s)
    replacements = {}
    for _, s, up in reversed(moves):
        options = available[row["labels"][s]]
        if up and s in chosen and options:
            replacements[s] = options.pop(0)
    return [replacements.get(s, s) for s in chosen]


def peers(rows):
    selected = [
        dict(
            row, trial=substitute(rows[i - 5]["pool"], row) if i >= 5 else row["native"]
        )
        for i, row in enumerate(rows)
    ]
    results = []
    for cost in (0, 25):
        control = prior.analyze(selected, cost)
        sensitivity = repeats.analyze(selected, cost)
        if control["groups"]["decade"] != sensitivity["groups"]["decade_pooled"]:
            raise ValueError("different matched dates")
        results.append(
            {
                "bps": cost,
                "counts": control["counts"],
                "windows": {
                    k: v
                    for k, v in control["groups"].items()
                    if not k.startswith(("available_", "offset_"))
                },
                "pairs": {
                    k: v
                    for k, v in sensitivity["groups"].items()
                    if k in ("decade_fresh", "decade_repeat")
                },
            }
        )
    return results


def main():
    path, rows = prior.load()
    ref = json.loads(prior.OUTPUT.read_bytes())
    if (
        checksum(prior.OUTPUT) != SOURCE
        or checksum(path) != ref["private"]
        or checksum(Path(prior.__file__)) != ref["runner"]
    ):
        raise ValueError("changed panel")
    if [prior.analyze(rows, k) for k in (0, 25)] != ref["results"]:
        raise ValueError("reference drift")
    result = {key: analyze(rows, key) for key in ("native", "pool")}
    result["advance"] = {
        key: advance(result["native"]["results"], sign)
        for key, sign in (("rising", 1), ("falling", -1))
    }
    result["peers"] = peers(rows)
    result.update(runner=checksum(Path(__file__)), reference=SOURCE)
    with OUTPUT.open("x") as fp:
        json.dump(result, fp, indent=2, allow_nan=False)
        fp.write("\n")


if __name__ == "__main__":
    main()
