"""Do concurrent underwater holdings precede further portfolio losses?"""

import json
from collections import Counter
from math import isfinite
from pathlib import Path
from statistics import fmean, median

import delivery_carried_quotes as source
from delivery_reference_diagnostic import checksum
from delivery_sale_outcomes import settle

OUTPUT = Path(__file__).with_name("delivery_joint_losses_v1.json")


def warning(lots):
    value, cost = Counter(), Counter()
    for issuer, v, c in lots:
        if not issuer or not all(isfinite(x) and x > 0 for x in (v, c)):
            raise ValueError("invalid issuer lot")
        value[issuer] += v
        cost[issuer] += c
    total = sum(value.values())
    if len(value) < 3:
        return None, total
    loss = [s for s in value if value[s] < cost[s]]
    return (
        3 * len(loss) >= 2 * len(value) and 3 * sum(value[s] for s in loss) >= 2 * total
    ), total


def events(rows, labels):
    previous = None
    peak = source.patterns.START
    ledger = {}
    result = []
    for row in rows:
        ledger = settle(ledger, row)
        lots = [(issuer, q * p, ledger[a, s][1]) for a, s, issuer, q, p in row["book"]]
        flag, total = warning(lots)
        nav = row["nav"]
        peak = max(nav, peak)
        result.append(
            {
                "flag": flag,
                "trigger": flag is True and previous is not True,
                "regime": labels[row["date"]],
                "dd": 1 - nav / peak,
                "exposure": total / nav,
            }
        )
        previous = flag
    return result


def comparable(a, b):
    return (
        b["flag"] is False
        and a["regime"] == b["regime"]
        and abs(a["dd"] - b["dd"]) <= 0.05
        and abs(a["exposure"] - b["exposure"]) <= 0.10
    )


def match(records, indices, horizon):
    used = set()
    pairs = []
    for i in indices:
        if not records[i]["trigger"]:
            continue
        for j in range(i - horizon - 2, max(indices.start - 1, i - 253), -1):
            if j not in used and comparable(records[i], records[j]):
                pairs.append((i, j))
                used.add(j)
                break
    return pairs


def follow(nav, i, horizon):
    end = i + 1 + horizon
    if i < 0 or end >= len(nav) or horizon < 1:
        raise ValueError("incomplete interval")
    start = nav[i + 1]
    return {
        "net": 100 * (nav[end] / start - 1),
        "worst": 100 * (min(nav[i + 1 : end + 1]) / start - 1),
    }


def compare(nav, pairs, horizon):
    if not pairs:
        return {"n": 0}
    a, b = ([follow(nav, p[k], horizon) for p in pairs] for k in (0, 1))
    diff = [x["net"] - y["net"] for x, y in zip(a, b, strict=True)]
    return {
        "n": len(a),
        "gap_pp": fmean(diff),
        "median_gap_pp": median(diff),
        "worse": sum(x < 0 for x in diff),
        **{
            key: {
                "return_pct": fmean(r["net"] for r in group),
                "negative": sum(r["net"] < 0 for r in group),
                "worst_path_mean_pct": fmean(r["worst"] for r in group),
                "breach_5pct": sum(r["worst"] <= -5 + 1e-10 for r in group),
            }
            for key, group in (("warning", a), ("control", b))
        },
    }


def coverage(records, nav, start, stop, horizon):
    """First 5% drop from a trailing close, with a full horizon between events."""
    if not 0 <= start < stop <= len(nav) or horizon < 1 or len(records) != len(nav):
        raise ValueError("invalid window")
    dates = range(start, stop - horizon - 1)
    signals = [i for i in dates if records[i]["trigger"]]

    def hit(i):
        return follow(nav, i, horizon)["worst"] <= -5 + 1e-10

    episodes = warned = 0
    anchor = start + 1
    for t in range(start + 2, stop):
        if t <= anchor or nav[t] > 0.95 * max(nav[max(anchor, t - horizon) : t]):
            continue
        episodes += 1
        warned += any(
            max(anchor, t - horizon) <= i + 1 < t and nav[t] <= 0.95 * nav[i + 1]
            for i in signals
        )
        anchor = t + horizon
    return {
        "episodes": episodes,
        "warned": warned,
        "signals": len(signals),
        "hits": sum(map(hit, signals)),
        "all_dates": len(dates),
        "all_hits": sum(map(hit, dates)),
    }


def period(records, dates, nav, lo, hi, horizon):
    start = next(i for i, d in enumerate(dates) if d >= str(lo))
    stop = max(i for i, d in enumerate(dates) if d[:4] <= str(hi)) - horizon
    indices = range(start, stop)
    triggers = [i for i in indices if records[i]["trigger"]]
    pairs = match(records, indices, horizon)
    # No shared sessions across either arm in the retained pairs.
    taken = set()
    separate = []
    for i, j in pairs:
        spans = set(range(i, i + horizon + 2)) | set(range(j, j + horizon + 2))
        if not spans.intersection(taken):
            taken.update(spans)
            separate.append((i, j))
    outcomes = [follow(nav, i, horizon) for i in triggers]
    return {
        "eligible": len(indices),
        "coverage": coverage(records, nav, start, stop + horizon + 1, horizon),
        "triggers": len(triggers),
        "negative": sum(r["net"] < 0 for r in outcomes),
        "net_pct": fmean(r["net"] for r in outcomes) if outcomes else None,
        "matched": compare(nav, pairs, horizon),
        "disjoint": compare(nav, separate, horizon),
    }


def analyze(rows, labels):
    dates = [r["date"] for r in rows]
    if dates != list(labels) or dates != sorted(set(dates)):
        raise ValueError("calendar mismatch")
    nav = [r["nav"] for r in rows]
    records = events(rows, labels)
    return {
        "unknown": sum(r["flag"] is None for r in records),
        "warnings": sum(r["flag"] is True for r in records),
        "starts": sum(r["trigger"] for r in records),
        "periods": {
            f"{a}-{b}": {str(h): period(records, dates, nav, a, b, h) for h in (5, 20)}
            for a, b in (
                (2015, 2026),
                (2016, 2020),
                (2021, 2025),
                (2016, 2025),
                (2022, 2025),
            )
        },
    }


def calculate():
    base = source.patterns
    if checksum(base.OUTPUT) != source.SOURCE or base.calculate() != json.loads(
        base.OUTPUT.read_bytes()
    ):
        raise ValueError("unverified account histories")
    path = base.runs.source.PRIVATE / "accounts.json"
    labels = {
        d: regime
        for d, _, _, _, regime in json.loads(path.read_bytes())["records"][0]["daily"]
    }
    return {
        "runner": checksum(Path(__file__)),
        "source": source.SOURCE,
        "accounts": {k: analyze(rows, labels) for k, rows in source.accounts().items()},
    }


if __name__ == "__main__":
    results = calculate()
    with OUTPUT.open("x") as file:
        json.dump(results, file, indent=2, allow_nan=False)
        file.write("\n")
