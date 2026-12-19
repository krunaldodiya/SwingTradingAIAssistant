"""Audit the duration and displaced reservations of the extra-review trial."""

import json
from collections import Counter, defaultdict
from math import isfinite
from pathlib import Path
from statistics import fmean

import delivery_delay_history as history
import delivery_winner_audit as audit
from delivery_reference_diagnostic import checksum

OUTPUT = Path(__file__).with_name("delivery_delay_analysis_v1.json")


def transition(row, s):
    return (
        s in row["actions"] or s in row["transfers"] or s in row["transfers"].values()
    )


def duration(rows, phase, s, q):
    reduced = None
    for j, row in enumerate(rows[:21]):
        if transition(row, s):
            return "transition", None, None
        n = sum(v for a, t, _, v, _ in row["book"] if a == phase and s == t)
        if n < q and reduced is None:
            reduced = j
        if not n:
            return "complete", reduced, j
    return ("complete" if len(rows) >= 21 else "censored"), reduced, None


def bought(rows, phase, s):
    return next(
        (
            j
            for j, row in enumerate(rows, 1)
            if any(
                a == phase and t == s and q > 0 for a, t, _, q, _, _ in row["orders"]
            )
        ),
        None,
    )


def cash(rows, phase):
    buys = sales = 0.0
    for row in rows:
        for a, _, _, q, p, f in row["orders"]:
            if a == phase:
                if q > 0:
                    buys += q * p + f
                else:
                    sales -= q * p + f
    return buys, sales


def leg_returns(event, weighted=False):
    sides = []
    for key in ("held", "removed"):
        legs = []
        weights = []
        for leg in event[key].values():
            paths = leg["paths"]
            if any(paths[h][0] != "measured" for h in ("4", "20")):
                return None
            _, a, b = paths["4"]
            _, c, d = paths["20"]
            if a != c or not all(isfinite(v) and v > 0 for v in (a, b, c, d)):
                raise ValueError("invalid opening or endpoint")
            legs.append((100 * (b / a - 1), 100 * (d / a - 1)))
            weights.append(a * leg["qty"] if weighted else 1)
        sides.append(
            tuple(fmean(values, weights=weights) for values in zip(*legs, strict=True))
        )
    return sides


def returns(event):
    sides = leg_returns(event)
    if sides is None:
        return None
    return tuple(x - y for x, y in zip(*sides, strict=True))


def validate(event, row):
    phase = event["phase"]
    held, removed = event["held"], event["removed"]
    book = {s: (n, p) for a, s, _, n, p in row["book"] if a == phase}
    if (
        event["date"] != row["date"]
        or phase != str(history.trial.rotation.PHASES[event["index"] % 4])
        or not held
        or len(held) != len(removed)
        or removed.keys() & book.keys()
    ):
        raise ValueError("inconsistent decision")
    for s, v in held.items():
        if book.get(s) != (v["before"], v["price"]) or v["qty"] > v["before"]:
            raise ValueError("different holding")
    for v in [*held.values(), *removed.values()]:
        if not (v["qty"] > 0 and v["price"] > 0):
            raise ValueError("invalid size")

    def value(legs):
        return sum(v["qty"] * v["price"] for v in legs.values())

    if value(held) > value(removed) + 1e-6:
        raise ValueError("excess retention")


def observe(event, span, base, counts, timing):
    phase = event["phase"]
    for s, v in event["held"].items():
        state, partial, flat = duration(span, phase, s, v["qty"])
        counts["duration_" + state] += 1
        if state == "complete":
            for name, j in (("first_reduction", partial), ("first_exit", flat)):
                timing[name][str(j) if j is not None else "still_held"] += 1
    for s in event["removed"]:
        if span and bought(span[:1], phase, s):
            raise ValueError("removed reservation filled")
        if base and not transition(base[0], s):
            counts["control_observable"] += 1
            counts["control_bought_at_open"] += int(bought(base[:1], phase, s) == 1)
        for h in (4, 20):
            if len(span) > h and not any(transition(row, s) for row in span[: h + 1]):
                counts[f"later_observable_{h}"] += 1
                counts[f"later_bought_{h}"] += int(
                    bought(span[1 : h + 1], phase, s) is not None
                )


def summarize(record, base, counts):
    events, rows = record["events"], record["rows"]
    indices = [e["index"] for e in events]
    if (
        indices != sorted(set(indices))
        or any(i < 0 or i >= len(rows) for i in indices)
        or len(events) != counts["changed"]
        or sum(len(e["held"]) for e in events) != counts["retentions"]
        or [r["date"] for r in rows] != [r["date"] for r in base]
    ):
        raise ValueError("inconsistent coverage")
    n = Counter(evenings=len(events), retentions=counts["retentions"])
    timing = defaultdict(Counter)
    flows = defaultdict(list)
    groups = defaultdict(list)
    for e in events:
        i = e["index"]
        validate(e, rows[i])
        span = rows[i + 1 : i + 22]
        control = base[i + 1 : i + 22]
        observe(e, span, control, n, timing)
        if len(span) == 21:
            n["cash_windows"] += 1
            for label, window in (("control", control), ("trial", span)):
                for period, w in (("open", window[:1]), ("next20", window[1:])):
                    flows[label + "_" + period].append(cash(w, e["phase"]))
        gap = returns(e)
        if gap is None:
            n["excluded_evenings"] += 1
            continue
        sides = leg_returns(e)
        weighted = leg_returns(e, weighted=True)
        wgaps = tuple(x - y for x, y in zip(*weighted, strict=True))
        for g in audit.sales.peer.periods(e["date"], span[20]["date"], i):
            if not g.startswith("offset_"):
                groups[g].append((*sides[0], *sides[1], *gap, *wgaps))
    names = (
        "held4",
        "held20",
        "removed4",
        "removed20",
        "gap4",
        "gap20",
        "value_gap4",
        "value_gap20",
    )
    return {
        "extra": record["extra"],
        "counts": n,
        "timing": timing,
        "mean_cash_inr_buy_sell": {
            k: list(map(fmean, zip(*v, strict=True))) for k, v in flows.items()
        },
        "gross_pct": {
            g: dict(
                zip(names, map(fmean, zip(*v, strict=True)), strict=True), dates=len(v)
            )
            for g, v in groups.items()
        },
    }


def main():
    path = history.PRIVATE / "accounts.json"
    doc = json.loads(path.read_bytes())
    ref = history.trial.framework.split.OUTPUT
    trial = json.loads(history.trial.OUTPUT.read_bytes())
    if (
        doc["source"] != history.SOURCE
        or checksum(history.trial.OUTPUT) != history.SOURCE
        or doc["runner"] != checksum(Path(history.__file__))
        or trial["source"] != checksum(ref)
        or [r["extra"] for r in doc["records"]] != [0, 25]
    ):
        raise ValueError("changed source")
    controls = {
        r["account"]["extra_round_trip_bps"]: r["account"]
        for r in json.loads(ref.read_bytes())["results"]
        if r["account"]["cohort"] == "bear_hold"
    }
    base = {r["extra"]: r["rows"] for r in audit.sales.paths.books()}
    results = []
    for record, experiment in zip(doc["records"], trial["results"], strict=True):
        k = record["extra"]
        if experiment["account"]["extra_round_trip_bps"] != k:
            raise ValueError("different costs")
        audit.compare(controls[k], experiment, base[k])
        audit.verify_control(experiment["account"], record["rows"])
        audit.sales.verify_nav(record["rows"])
        results.append(summarize(record, base[k], experiment["counts"]))
    with OUTPUT.open("x") as f:
        json.dump(
            {
                "source": history.SOURCE,
                "runner": checksum(Path(__file__)),
                "private": checksum(path),
                "results": results,
            },
            f,
            allow_nan=False,
            indent=2,
            sort_keys=True,
        )
        f.write("\n")


if __name__ == "__main__":
    main()
