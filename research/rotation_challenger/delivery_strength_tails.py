"""Attribute stronger-minus-weaker spreads to gains and losses without re-ranking."""

import json
from math import fsum, isclose
from pathlib import Path
from statistics import fmean, median

import delivery_carried_strength as base
from delivery_reference_diagnostic import checksum

SOURCE = "e3036c0383821f029aff16f3a7dce41c8a15ba18735852f8eaf5393e017497b0"
OUTPUT = Path(__file__).with_name("delivery_strength_tails_v1.json")


def contributions(positions, extra):
    threshold = median(x[1] for x in positions.values() if x[1] is not None)
    groups = ([], [])
    for q, score, reason, a, b in positions.values():
        if score is not None and score != threshold and reason == "ok":
            groups[int(score < threshold)].append(base.payoff(q, a, b, extra))
    return tuple([100 * p / fsum(x for x, _ in g) for _, p in g] for g in groups)


def reconcile(record, strong, weak):
    for k, v in (("strong", strong), ("weak", weak)):
        if not v or not isclose(
            fsum(v), record[k]["return_pct"], rel_tol=0, abs_tol=1e-9
        ):
            raise ValueError("different monthly contribution")
    return record["day"], record["end"], strong, weak


def gaps(rows):
    return [fsum(a) - fsum(b) for _, _, a, b in rows]


def without(rows, year):
    subset = [r for r in rows if not int(r[0][:4]) <= year <= int(r[1][:4])]
    if not subset:
        return {"months": 0}
    return {"months": len(subset), "gap_pp": fmean(gaps(subset))}


def summarize(rows):
    n = len(rows)
    if not n:
        return {"months": 0}
    diffs = gaps(rows)
    gap = fmean(diffs)
    arms = [[v for r in rows for v in r[i]] for i in (2, 3)]
    wins = [sorted((x / n for x in arm if x > 0), reverse=True) for arm in arms]
    losses = [sorted(x / n for x in arm if x < 0) for arm in arms]
    gain = fsum(wins[0]) - fsum(wins[1])
    loss = fsum(losses[0]) - fsum(losses[1])
    if not isclose(gain + loss, gap, abs_tol=1e-9):
        raise ValueError("unbalanced gain and loss attribution")
    result = {
        "months": n,
        "gap_pp": gap,
        "gain_pp": gain,
        "loss_pp": loss,
        "strong_ahead": sum(v > 0 for v in diffs),
        "median_pp": median(diffs),
    }
    for k in (1, 3, 5):
        a, b = (fsum(v[:k]) for v in wins)
        x, y = (fsum(v[:k]) for v in losses)
        result[f"top_{k}"] = {
            "strong_only_pp": gap - a,
            "both_pp": gap - a + b,
            "symmetric_pp": gap - a + b - x + y,
        }
    return result


def analyze(account, quotes, extra):
    rows = []
    for r in account["records"]:
        if r["negative"] or not r["end"] or not r["strong"] or not r["weak"]:
            continue
        q = quotes[r["day"]]
        if q["end"] != r["end"]:
            raise ValueError("horizon drift")
        rows.append(reconcile(r, *contributions(q["positions"], extra)))
    result = {}
    for label, ref in account["periods"].items():
        start, end = map(int, label.split("-"))
        sample = [r for r in rows if start <= int(r[0][:4]) <= int(r[1][:4]) <= end]
        expected = ref["other"]["all"]
        summary = summarize(sample)
        if summary["months"] != expected["months"] or not isclose(
            summary["gap_pp"], -expected["gap_pp"], abs_tol=1e-9
        ):
            raise ValueError("unmatched reference")
        summary["omit_year"] = {
            str(y): without(sample, y) for y in range(start, end + 1)
        }
        disjoint = []
        for r in sample:
            if not disjoint or r[0] > disjoint[-1][1]:
                disjoint.append(r)
        summary["disjoint"] = summarize(disjoint)
        result[label] = summary
    return result


def calculate():
    private = base.capture.PRIVATE / "accounts.json"
    original = json.loads(base.OUTPUT.read_bytes())
    if (
        checksum(base.OUTPUT) != SOURCE
        or checksum(private) != original["private"]
        or base.calculate() != original
    ):
        raise ValueError("changed holdings study")
    quotes = json.loads(private.read_bytes())["records"]
    return {
        "source": SOURCE,
        "runner": checksum(Path(__file__)),
        "accounts": {
            k: analyze(v, quotes[k], int(k.split("_")[-1]))
            for k, v in original["results"].items()
        },
    }


if __name__ == "__main__":
    results = calculate()
    with OUTPUT.open("x") as out:
        json.dump(results, out, allow_nan=False, indent=2)
        out.write("\n")
