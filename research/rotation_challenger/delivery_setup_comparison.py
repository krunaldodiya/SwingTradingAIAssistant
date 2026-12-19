"""Equal-evening descriptive comparisons for the corrected shortlist."""

from collections import Counter, defaultdict
from datetime import date
from math import isfinite
from statistics import fmean, median


def group(record, kind):
    if kind == "proxy":
        return record["retrospective_industry_proxy"]
    if kind not in {"compression", "turnover"}:
        raise ValueError("unknown comparison")
    setup = record["break"]
    if setup is None or setup[0] == "ordinary_day":
        return None
    if setup[0] not in {"compressed", "other_break"}:
        raise ValueError("unexpected signal")
    if kind == "turnover":
        return setup[1] if setup[0] == "compressed" else None
    return setup[0] == "compressed"


def matched(row, kind, cost, held, counts):
    buckets = [[], []]
    incomplete = False
    for rec in row.values():
        flag = group(rec, kind)
        if flag is None:
            counts["out_of_scope"] += 1
            continue
        active, reason, ret, adverse = rec[str(cost)]
        if held is not None and active is not held:
            continue
        if type(flag) is not bool or (reason == "measured") != (ret is not None):
            raise ValueError("inconsistent observation")
        label = "preferred_" if flag else "comparison_"
        counts[label + reason] += 1
        if ret is None:
            incomplete = True
        elif not isfinite(ret) or (adverse is not None and not -100 <= adverse <= 0):
            raise ValueError("invalid measured outcome")
        else:
            buckets[int(flag)].append((ret, adverse))
    if incomplete:
        counts["excluded_incomplete_evenings"] += 1
        return None
    return buckets if all(buckets) else None


def conditional_mean(samples, positive):
    # Equal weight per evening before conditioning on the outcome sign.
    mass = total = 0.0
    for sample in samples:
        values = [r for r, _ in sample if (r > 0 if positive else r < 0)]
        mass += len(values) / len(sample)
        total += sum(values) / len(sample)
    return total / mass if mass else None


def summary(rows):
    if not rows:
        return {"evenings": 0}
    result = {"evenings": len(rows)}
    for side, label in enumerate(("comparison", "preferred")):
        samples = [b[side] for _, b in rows]
        valid = [
            b[side]
            for _, b in rows
            if all(v is not None for group in b for _, v in group)
        ]
        result[label] = {
            "names": sum(map(len, samples)),
            "net_pct": fmean(fmean(r for r, _ in s) for s in samples),
            "win_pct": 100 * fmean(fmean(r > 0 for r, _ in s) for s in samples),
            "mean_win_pct": conditional_mean(samples, True),
            "mean_loss_pct": conditional_mean(samples, False),
            "winners": sum(r > 0 for s in samples for r, _ in s),
            "adverse_known_evenings": len(valid),
            "mean_adverse_pct": fmean(fmean(v for _, v in s) for s in valid)
            if valid
            else None,
        }
    gaps = [fmean(r for r, _ in b[1]) - fmean(r for r, _ in b[0]) for _, b in rows]
    result["gap_pp"] = fmean(gaps)
    result["median_gap_pp"] = median(gaps)
    return result


def add_periods(groups, sample, start, end):
    groups["decade"].append(sample)
    if end <= 2020:
        groups["early"].append(sample)
    if start >= 2021:
        groups["late"].append(sample)
    if not start <= 2021 <= end:
        groups["excluding_2021"].append(sample)


def compare(data, kind, cost, held=None):
    days = [date.fromisoformat(d) for d, _ in data]
    if days != sorted(set(days)):
        raise ValueError("invalid session sequence")
    counts = Counter()
    groups = defaultdict(list)
    partial = Counter()
    for i, (_, row) in enumerate(data):
        if i + 21 >= len(data):
            counts["terminal_shortlist_appearances"] += len(row)
            continue
        start, end = days[i].year, days[i + 21].year
        if start == end == 2026:
            partial["candidate_evenings"] += 1
            pair = matched(row, kind, cost, held, partial)
            if pair:
                groups["partial_2026"].append((i, pair))
            continue
        if start < 2016 or end > 2025:
            continue
        counts["candidate_evenings"] += 1
        buckets = matched(row, kind, cost, held, counts)
        if not buckets:
            continue
        sample = (i, buckets)
        add_periods(groups, sample, start, end)
    metrics = {
        k: summary(groups[k]) for k in ("decade", "early", "late", "excluding_2021")
    }
    offsets = [
        summary([(i, b) for i, b in groups["decade"] if i % 21 == j]) for j in range(21)
    ]
    metrics["offsets"] = [[v["evenings"], v.get("gap_pp")] for v in offsets]
    return {
        "counts": dict(counts),
        "metrics": metrics,
        "partial_2026": {
            "counts": dict(partial),
            "summary": summary(groups["partial_2026"]),
        },
    }
