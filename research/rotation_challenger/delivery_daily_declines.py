"""Broad daily falls in existing positions, with year-frequency controls."""

import json
from collections import Counter
from math import comb, isclose, prod
from pathlib import Path

import delivery_joint_losses as prior
from delivery_reference_diagnostic import checksum

SOURCE = "3d8d06a1bd1da19bc620e63f5056c3dedc331a004cb9738db5a79904dafa418b"
OUTPUT = Path(__file__).with_name("delivery_daily_declines_v1.json")


def lots(previous, row):
    """Remove sales from the previous book before mapping to closing identities."""
    orig = {}
    for part, s, _, q, p in previous:
        factor = row["actions"].get(s, 1)
        orig[part, s] = (q * factor, p / factor)
    buys = Counter()
    for part, s, _, q, _, _ in row["orders"]:
        if q < 0:
            old, price = orig[part, s]
            if old + q < -1e-7:
                raise ValueError("sale exceeds carried shares")
            orig[part, s] = (old + q, price)
        else:
            buys[part, s] += q
    old_qty, old_basis = Counter(), Counter()
    for (part, s), (qty, price) in orig.items():
        key = part, row["transfers"].get(s, s)
        old_qty[key] += qty
        old_basis[key] += price * qty
    for (part, s), qty in buys.items():
        old_qty[part, row["transfers"].get(s, s)] += qty
    return checked(row, old_qty, old_basis, buys)


def checked(row, total, basis, buys):
    additions = Counter()
    for (part, s), qty in buys.items():
        additions[part, row["transfers"].get(s, s)] += qty
    result = []
    for part, s, issuer, qty, p in row["book"]:
        k = part, s
        if not isclose(total.pop(k, 0), qty, rel_tol=0, abs_tol=1e-7):
            raise ValueError("different shares")
        old = qty - additions[k]
        if old > 1e-7:
            result.append((issuer, old * p, basis[k]))
    if any(abs(q) > 1e-7 for q in total.values()):
        raise ValueError("missing holding")
    return result


def events(rows, labels):
    book = []
    peak = prior.source.patterns.START
    last = None
    result = []
    for r in rows:
        flag, _ = prior.warning(lots(book, r))
        book = r["book"]
        peak = max(peak, r["nav"])
        result.append(
            {
                "flag": flag,
                "trigger": flag is True and last is not True,
                "regime": labels[r["date"]],
                "dd": 1 - r["nav"] / peak,
                "exposure": sum(q * p for _, _, _, q, p in book) / r["nav"],
            }
        )
        last = flag
    return result


def chance(total, picks, qualifying):
    """Probability of at least one hit without replacement."""
    return 1 - comb(total - qualifying, picks) / comb(total, picks)


def expected(records, dates, nav, lo, hi, horizon):
    start = next(i for i, d in enumerate(dates) if d >= str(lo))
    stop = max(i for i, d in enumerate(dates) if d[:4] <= str(hi)) + 1
    dateset = range(start, stop - horizon - 1)
    known = {i: dates[i][:4] for i in dateset if records[i]["flag"] is not None}
    sizes = Counter(known.values())
    counts = Counter(y for i, y in known.items() if records[i]["trigger"])
    anchor = start + 1
    observed = episodes = 0
    estimate = 0.0
    for t in range(start + 2, stop):
        left = max(anchor, t - horizon)
        if t <= left or nav[t] > 0.95 * max(nav[left:t]):
            continue
        episodes += 1
        possible = [
            i
            for i in range(left - 1, t - 1)
            if i in known and nav[t] <= 0.95 * nav[i + 1]
        ]
        observed += any(records[i]["trigger"] for i in possible)
        qualifying = Counter(known[i] for i in possible)
        estimate += 1 - prod(
            1 - chance(sizes[y], counts[y], n) for y, n in qualifying.items()
        )
        anchor = t + horizon
    reference = prior.coverage(records, nav, start, stop, horizon)
    if (observed, episodes) != (reference["warned"], reference["episodes"]):
        raise ValueError("different episode definitions")
    return {"observed": observed, "expected": estimate, "episodes": episodes}


def analyze(rows, labels, ref):
    dates = [r["date"] for r in rows]
    nav = [r["nav"] for r in rows]
    records = events(rows, labels)
    regions = {}
    for period, windows in ref["periods"].items():
        a, b = map(int, period.split("-"))
        regions[period] = {}
        for window, control in windows.items():
            h = int(window)
            result = prior.period(records, dates, nav, a, b, h)
            for k in ("all_dates", "all_hits", "episodes"):
                if result["coverage"][k] != control["coverage"][k]:
                    raise ValueError("different underlying declines")
            result["frequency_control"] = expected(records, dates, nav, a, b, h)
            regions[period][window] = result
    return {"periods": regions, "unknown": sum(e["flag"] is None for e in records)}


def calculate():
    if checksum(prior.OUTPUT) != SOURCE or prior.calculate() != json.loads(
        prior.OUTPUT.read_bytes()
    ):
        raise ValueError("different controls")
    references = json.loads(prior.OUTPUT.read_bytes())["accounts"]
    path = prior.source.patterns.runs.source.PRIVATE / "accounts.json"
    labels = {
        d: regime
        for d, _, _, _, regime in json.loads(path.read_bytes())["records"][0]["daily"]
    }
    return {
        "runner": checksum(Path(__file__)),
        "source": SOURCE,
        "accounts": {
            k: analyze(rows, labels, references[k])
            for k, rows in prior.source.accounts().items()
        },
    }


if __name__ == "__main__":
    data = calculate()
    with OUTPUT.open("x") as fh:
        json.dump(data, fh, indent=2, allow_nan=False)
        fh.write("\n")
