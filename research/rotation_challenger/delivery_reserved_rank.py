"""Matched outcomes of simulated reservations. No inference about subsequent fills."""

import json
from collections import Counter, defaultdict
from decimal import Decimal
from math import fsum, isfinite
from pathlib import Path
from statistics import fmean

import delivery_rank_movement as rank
from delivery_reference_diagnostic import checksum

OUTPUT = Path(__file__).with_name("delivery_reserved_rank_v1.json")
SOURCE = "cd46f223c00478987242031e2e6efce223add7e2cf2a9506734bdd4b5807cfd0"
AUDIT = "b110f92bc63c227d322e3fce85f5ff6f2c487be1d31d636c610bdf8f50adbb6e"
GROUPS = ("held", "same", "elsewhere")


def classify(row, obs, cost):
    case = row["case"]
    if set(case["shortlist"]) != set(obs) or case["extra_bps"] != cost:
        raise ValueError("different decision")
    if any(
        type(q) is not int or q <= 0 or not isfinite(limit) or limit <= 0
        for _, (q, limit) in row["buys"]
    ):
        raise ValueError("invalid reservation")
    buys, _ = rank.amended.audit.expected(row)
    amounts = {}
    for buy in buys:
        s = buy["symbol"]
        amount = Decimal(str(buy["maximum_reserved_inr"]))
        if not amount.is_finite() or amount <= 0 or s not in case["symbols"]:
            raise ValueError("unbound purchase")
        label = "outside"
        if s in obs:
            owned = obs[s][str(cost)][0]
            if owned is None:
                label = "unknown"
            elif owned is True:
                label = "same" if case["holdings"].get(s, 0) > 0 else "elsewhere"
            elif owned is False and s not in case["holdings"]:
                label = "new"
            else:
                raise ValueError("inconsistent ownership")
        amounts[s] = (label, amount)
    if sum(v for _, v in amounts.values()) > Decimal(str(case["cash"])) - Decimal(
        str(case["pending_cash"])
    ) + Decimal("0.005"):
        raise ValueError("overcommitted")
    return amounts


def side(values):
    mass = fsum(w for w, _ in values)
    return (
        fsum(w * r for w, r in values) / mass,
        100 * fsum(w for w, r in values if r > 0) / mass,
    )


def weighted(row, positions, cost, amounts):
    # Only invoked for complete matched evenings, excluding the same ties and unknowns.
    bands = defaultdict(lambda: [[], []])
    buckets = [[], []]
    for s, obs in row.items():
        change, place = positions[s]
        if not change or not obs["issuer"]:
            continue
        val = obs[str(cost)][2]
        entry = (float(amounts[s][1]), val)
        idx = int(change > 0)
        bands[min(2, (place - 1) // 5)][idx].append(entry)
        buckets[idx].append(entry)
    low, high = map(side, buckets)
    gaps = [side(b)[0] - side(a)[0] for a, b in bands.values() if a and b]
    return low, high, fmean(gaps) if gaps else None


def summary(rows):
    if not rows:
        return {"evenings": 0}
    low, high, band = zip(*rows, strict=True)
    gaps = [g for g in band if g is not None]
    return {
        "evenings": len(rows),
        "gap_pp": fmean(x[0] - y[0] for x, y in zip(high, low, strict=True)),
        "win_gap_pp": fmean(x[1] - y[1] for x, y in zip(high, low, strict=True)),
        "band_evenings": len(gaps),
        "band_gap_pp": fmean(gaps) if gaps else None,
    }


def accumulate(group, data, i, row, positions, cost, reserved, below):
    if i + 21 >= len(data):
        return
    start, end = int(data[i][0][:4]), int(data[i + 21][0][:4])
    if start < 2016 or (end > 2025 and start != 2026):
        return
    if rank.matched(row, positions, cost, True, Counter()) is None:
        return
    sample = weighted(row, positions, cost, reserved)
    if start == 2026:
        group["partial_2026"].append(sample)
        return
    rank.study.add_periods(group, sample, start, end)
    group["below" if below else "other"].append(sample)
    group[f"offset_{i % 21}"].append(sample)


def account(data, records, cost, total):
    flags = list(rank.signals(records["cases"], records["daily"]))
    subsets = {name: [] for name in GROUPS}
    by_group = {name: defaultdict(list) for name in GROUPS}
    count, amount = Counter(), Counter()
    for i, (plan, (below, positions)) in enumerate(
        zip(records["cases"], flags, strict=True)
    ):
        day, obs = data[i]
        if day != plan["case"]["session"]:
            raise ValueError("date drift")
        reserved = classify(plan, obs, cost)
        for label, cash in reserved.values():
            count[label] += 1
            amount[label] += cash
        for key in GROUPS:
            row = {
                s: obs[s]
                for s, (label, _) in reserved.items()
                if label in (("same", "elsewhere") if key == "held" else (key,))
            }
            subsets[key].append((day, row))
            accumulate(by_group[key], data, i, row, positions, cost, reserved, below)
    if sum(count.values()) != total:
        raise ValueError("reservation inventory drift")
    results = {}
    for key in GROUPS:
        subset = subsets[key] + [(data[-1][0], {})]
        base = rank.report(subset, flags, cost, True)
        group = by_group[key]
        for period in ("decade", "early", "late", "excluding_2021", "below", "other"):
            if len(group[period]) != base["periods"][period]["evenings"]:
                raise ValueError("matched coverage drift")
        results[key] = {
            "equal": base,
            "weighted": {k: summary(v) for k, v in group.items()},
        }
    return {
        "extra": cost,
        "all_dates": dict(count),
        "reserved_inr": {k: str(v) for k, v in amount.items()},
        "groups": results,
    }


def calculate():
    verify = rank.amended.audit.verified_json
    if rank.calculate() != verify(rank.OUTPUT, SOURCE):
        raise ValueError("different reference")
    audit = verify(rank.amended.OUTPUT, AUDIT)
    if audit["manifest"] != rank.amended.PIN:
        raise ValueError("different order source")
    data = rank.panel.load()
    rows = []
    for (records, info, ref), control in zip(
        rank.amended.load(), audit["accounts"], strict=True
    ):
        rank.panel.verify_shortlists(data, records)
        if (
            info["extra"] != control["extra"]
            or rank.amended.audit.nav_digest(records["capital"], records["daily"])
            != ref["daily"]["nav_sha256"]
        ):
            raise ValueError("account drift")
        rows.append(account(data, records, info["extra"], control["orders"]["buys"]))
    return {
        "runner": checksum(Path(__file__)),
        "source": SOURCE,
        "audit": AUDIT,
        "results": rows,
    }


if __name__ == "__main__":
    doc = calculate()
    with OUTPUT.open("x") as fp:
        json.dump(doc, fp, indent=2, allow_nan=False)
        fp.write("\n")
