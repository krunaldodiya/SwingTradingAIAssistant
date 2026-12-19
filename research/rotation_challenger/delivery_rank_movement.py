"""Offline matched forward outcomes conditional on close-only rank movement."""

import json
from collections import Counter, defaultdict
from datetime import date
from math import isfinite
from pathlib import Path
from re import fullmatch
from statistics import fmean

import delivery_amended_audit as amended
import delivery_setup_comparison as study
import delivery_setup_results as panel
from delivery_reference_diagnostic import checksum

OUTPUT = Path(__file__).with_name("delivery_rank_movement_v1.json")


def snapshot(case):
    names = case["ranking"]
    if len(set(names)) != len(names) or not set(case["shortlist"]) <= set(names):
        raise ValueError("invalid ranking")
    ids = {s: case["symbols"][s][0] for s in names}
    freq = Counter(ids.values())
    return {
        s: (i, key)
        for i, (s, key) in enumerate(ids.items(), 1)
        if key and fullmatch("IN[A-Z0-9]{10}", key) and freq[key] == 1
    }


def direction(old, current):
    common = {s for s in old.keys() & current.keys() if old[s][1] == current[s][1]}

    def positions(table):
        return {
            s: i for i, s in enumerate(sorted(common, key=lambda name: table[name][0]))
        }

    before, after = positions(old), positions(current)
    return {s: before[s] - after[s] for s in common}


def signals(cases, daily):
    year = anchor = last = None
    history = []
    for i, row in enumerate(cases):
        case = row["case"]
        day, nav = daily[i][:2]
        if (
            day != case["session"]
            or not isfinite(nav)
            or nav <= 0
            or (i and day <= daily[i - 1][0])
        ):
            raise ValueError("invalid Daily history")
        if year != day[:4]:
            year, anchor = day[:4], last
        last = nav
        current = snapshot(case)
        history.append(current)
        movement = direction(history[i - 20], current) if i >= 20 else {}
        below = nav < anchor if anchor is not None else None
        yield (
            below,
            {
                s: (movement.get(s), current[s][0] if s in current else None)
                for s in case["shortlist"]
            },
        )


def matched(row, positions, cost, held, counts):
    buckets = [[], []]
    bands = defaultdict(lambda: [[], []])
    incomplete = False
    for s, obs in row.items():
        owned, reason, value, adverse = obs[str(cost)]
        if owned is not held:
            continue
        change, rank = positions[s]
        if change is None or not obs["issuer"]:
            counts["unknown"] += 1
            continue
        if not change:
            counts["unchanged"] += 1
            continue
        side = int(change > 0)
        counts[("slipping_" if not side else "improving_") + reason] += 1
        if (reason == "measured") != (value is not None):
            raise ValueError("outcome mismatch")
        if value is None:
            incomplete = True
            continue
        if not isfinite(value) or (adverse is not None and not -100 <= adverse <= 0):
            raise ValueError("invalid outcome")
        buckets[side].append((value, adverse))
        bands[min(2, (rank - 1) // 5)][side].append(value)
    if incomplete:
        counts["excluded_evenings"] += 1
        return None
    if not all(buckets):
        return None
    gaps = [fmean(b) - fmean(a) for a, b in bands.values() if a and b]
    return buckets, fmean(gaps) if gaps else None


def report(data, flags, cost, held):
    groups = defaultdict(list)
    bands = defaultdict(list)
    counts = Counter()
    partial = Counter()
    days = [date.fromisoformat(d) for d, _ in data]
    if len(flags) != len(data) - 1 or days != sorted(set(days)):
        raise ValueError("calendar mismatch")
    for i, (below, positions) in enumerate(flags):
        if i + 21 >= len(data):
            break
        start, end = days[i].year, days[i + 21].year
        tail = start == end == 2026
        if not tail and (start < 2016 or end > 2025):
            continue
        if type(below) is not bool:
            raise ValueError("missing year anchor")
        result = matched(data[i][1], positions, cost, held, partial if tail else counts)
        if result is None:
            continue
        pair, gap = result
        if tail:
            groups["partial_2026"].append((i, pair))
            continue
        study.add_periods(groups, (i, pair), start, end)
        regime = "below" if below else "other"
        groups[str(start)].append((i, pair))
        groups[regime].append((i, pair))
        if gap is not None:
            study.add_periods(bands, gap, start, end)
            bands[regime].append(gap)
    keys = ["decade", "early", "late", "excluding_2021", "below", "other"]
    return {
        "extra": cost,
        "held": held,
        "counts": dict(counts),
        "periods": {
            k: study.summary(groups[k])
            for k in keys + [str(i) for i in range(2016, 2026)]
        },
        "bands": {
            k: [len(bands[k]), fmean(bands[k]) if bands[k] else None] for k in keys
        },
        "offsets": [
            [len(g), study.summary(g).get("gap_pp")]
            for g in (
                [(i, b) for i, b in groups["decade"] if i % 21 == j] for j in range(21)
            )
        ],
        "partial_2026": {
            "counts": dict(partial),
            "summary": study.summary(groups["partial_2026"]),
        },
    }


def calculate():
    data = panel.load()
    rows = []
    original = None
    for records, info, ref in amended.load():
        daily = records["daily"]
        cost = info["extra"]
        if (
            amended.audit.nav_digest(records["capital"], daily)
            != ref["daily"]["nav_sha256"]
        ):
            raise ValueError("Daily balance drift")
        panel.verify_shortlists(data, records)
        flags = list(signals(records["cases"], daily))
        movement = [m for _, m in flags]
        if original is not None and movement != original:
            raise ValueError("cost changed rank signals")
        original = movement
        rows.extend(report(data, flags, cost, h) for h in (True, False))
    return {
        "runner": checksum(Path(__file__)),
        "panel": panel.PIN,
        "cases": amended.PIN,
        "loader": checksum(Path(panel.__file__)),
        "comparison": checksum(Path(study.__file__)),
        "results": rows,
    }


if __name__ == "__main__":
    doc = calculate()
    with OUTPUT.open("x") as fp:
        json.dump(doc, fp, indent=2, allow_nan=False)
        fp.write("\n")
