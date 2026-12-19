"""Compare carried stocks by trailing strength after a losing portfolio month."""

import json
from collections import Counter
from math import fsum, isfinite
from pathlib import Path
from statistics import fmean, median

import delivery_carried_quotes as capture
from delivery_peer_switch import charge
from delivery_reference_diagnostic import checksum

OUTPUT = Path(__file__).with_name("delivery_carried_strength_v1.json")


def summarize(items):
    if not items:
        return {}
    capital = fsum(x for x, _ in items)
    return {
        "n": len(items),
        "return_pct": 100 * fsum(y for _, y in items) / capital,
        "equal_pct": 100 * fmean(y / x for x, y in items),
        "winners": sum(y > 0 for _, y in items),
        "losses": sum(y < 0 for _, y in items),
        "lost_pp": 100 * fsum(min(0, y) for _, y in items) / capital,
        "won_pp": 100 * fsum(max(0, y) for _, y in items) / capital,
    }


def payoff(q, a, b, extra):
    if (
        any(not isfinite(x) or x <= 0 for x in (q, a, b))
        or int(q) != q
        or extra not in (0, 25)
    ):
        raise ValueError("invalid quote or quantity")

    def cash(p):
        return q * p * (1 - charge(p, int(q), "SELL", extra / 20000))

    return q * a, cash(b) - cash(a)


def measure(positions, extra):
    known = [v[1] for v in positions.values() if v[1] is not None]
    if not all(isfinite(v) for v in known):
        raise ValueError("invalid history")
    threshold = median(known) if known else None
    groups = {"weak": [], "strong": []}
    excluded = Counter()
    for q, score, reason, a, b in positions.values():
        if score is None:
            excluded["history"] += 1
        elif score == threshold:
            excluded["tie"] += 1
        elif reason != "ok":
            excluded[reason] += 1
        else:
            groups["weak" if score < threshold else "strong"].append(
                payoff(q, a, b, extra)
            )
    return {"excluded": dict(excluded), **{k: summarize(v) for k, v in groups.items()}}


def aggregate(rows):
    if not rows:
        return {"months": 0}
    out = {"months": len(rows)}
    for k in ("weak", "strong"):
        out[k] = {
            name: sum(r[k][name] for r in rows) for name in ("n", "winners", "losses")
        }
        for name in ("return_pct", "equal_pct", "lost_pp", "won_pp"):
            out[k][name] = fmean(r[k][name] for r in rows)
    gaps = [r["weak"]["return_pct"] - r["strong"]["return_pct"] for r in rows]
    return {
        **out,
        "gap_pp": fmean(gaps),
        "median_gap_pp": median(gaps),
        "weak_behind": sum(x < 0 for x in gaps),
        "weak_negative": sum(r["weak"]["return_pct"] < 0 for r in rows),
    }


def period(rows, start, end, negative):
    sample = [
        r
        for r in rows
        if r["negative"] == negative
        and r["end"]
        and start <= int(r["day"][:4]) <= int(r["end"][:4]) <= end
    ]
    matched = [r for r in sample if r["weak"] and r["strong"]]
    disjoint = []
    for r in matched:
        if not disjoint or r["day"] > disjoint[-1]["end"]:
            disjoint.append(r)
    complete = [r for r in matched if set(r["excluded"]) <= {"tie"}]
    return {
        "eligible": len(sample),
        "all": aggregate(matched),
        "disjoint": aggregate(disjoint),
        "complete": aggregate(complete),
    }


def analyze(rows, quotes, monthly, extra):
    ends = {r["date"][:7]: r for r in rows}
    calendar = [r["date"] for r in rows]
    expected = [r["date"] for r in list(ends.values())[:-1]]
    if list(quotes) != expected or len(expected) != 143:
        raise ValueError("calendar drift")
    records = []
    previous = capture.patterns.START
    for d, m in zip(expected, monthly[:-1], strict=True):
        q = quotes[d]
        positions = q["positions"]
        row = ends[d[:7]]
        i = calendar.index(d)
        terminal = calendar[i + 21] if i + 21 < len(calendar) else None
        if (
            m["month"] != d[:7]
            or q["end"] != terminal
            or capture.quantities(row["book"])
            != {s: v[0] for s, v in positions.items()}
            or abs(100 * (row["nav"] / previous - 1) - m["net_pct"]) > 1e-8
        ):
            raise ValueError("month mismatch")
        records.append(
            {
                "day": d,
                "end": terminal,
                "negative": row["nav"] < previous,
                **measure(positions, extra),
            }
        )
        previous = row["nav"]
    return {
        "records": records,
        "periods": {
            f"{a}-{b}": {
                k: period(records, a, b, k == "loss") for k in ("loss", "other")
            }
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
    path = capture.PRIVATE / "accounts.json"
    source = json.loads(path.read_bytes())
    reference = json.loads(capture.patterns.OUTPUT.read_bytes())["accounts"]
    accounts = capture.accounts()
    if (
        source["runner"] != checksum(Path(capture.__file__))
        or source["source"] != capture.SOURCE
        or accounts.keys() != reference.keys()
        or source["records"].keys() != reference.keys()
    ):
        raise ValueError("source mismatch")
    results = {
        name: analyze(
            rows,
            source["records"][name],
            reference[name]["months"],
            int(name.split("_")[-1]),
        )
        for name, rows in accounts.items()
    }
    return {
        "private": checksum(path),
        "runner": checksum(Path(__file__)),
        "source": capture.SOURCE,
        "results": results,
    }


if __name__ == "__main__":
    data = calculate()
    with OUTPUT.open("x") as file:
        json.dump(data, file, allow_nan=False, separators=(",", ":"))
        file.write("\n")
