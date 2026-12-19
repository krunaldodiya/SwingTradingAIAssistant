"""Compare complete annual outcomes and month-end thresholds without simulated exits."""

import json
from math import isclose, isfinite
from pathlib import Path
from statistics import median

import delivery_restart_gap as gap
from delivery_reference_diagnostic import checksum

OUTPUT = Path(__file__).with_name("delivery_annual_floor_v1.json")
YEARS = range(2015, 2026)
FLOORS = (1, 2, 5)


def year(y, start, months):
    if (
        y not in YEARS
        or len(months) != 12
        or any(not isfinite(x) or x <= 0 for x in [start, *months])
    ):
        raise ValueError("invalid year or balance")
    returns = [100 * (v - start) / start for v in months]
    first = {}
    for target in FLOORS:
        t = next((i for i, v in enumerate(returns[:-1]) if v >= target), None)
        first[str(target)] = (
            None
            if t is None
            else {
                "month": t + 1,
                "level_pct": returns[t],
                "later_pp": returns[-1] - returns[t],
                "remaining_return_pct": 100 * (months[-1] - months[t]) / months[t],
            }
        )
    return {"year": y, "net_pct": returns[-1], "first": first}


def summary(records):
    values = [r["net_pct"] for r in records]
    floors = {}
    for f in FLOORS:
        hit = [r for r in records if r["first"][str(f)] is not None]
        changes = [r["first"][str(f)]["later_pp"] for r in hit]
        floors[str(f)] = {
            "met": sum(v >= f for v in values),
            "shortfall_sum_pp": sum(max(f - v, 0) for v in values),
            "crossed_before_december": len(hit),
            "crossed_then_negative": [r["year"] for r in hit if r["net_pct"] < 0],
            "crossed_then_below": sum(r["net_pct"] < f for r in hit),
            "ended_above_crossing": sum(v > 0 for v in changes),
            "median_later_pp": median(changes) if changes else None,
        }
    return {
        "nonpositive": [r["year"] for r in records if r["net_pct"] <= 0],
        "worst_pct": min(values),
        "median_pct": median(values),
        "floors": floors,
    }


def fresh(records):
    if [r["year"] for r in records] != list(YEARS):
        raise ValueError("missing annual reset")
    result = []
    for r in records:
        y = r["year"]
        start = gap.years.START
        ends = []
        for i, m in enumerate(r["months"], 1):
            if m["month"] != f"{y}-{i:02d}" or m["start"] != start:
                raise ValueError("month continuity")
            start = m["end"]
            ends.append(start)
        entry = year(y, gap.years.START, ends)
        if not isclose(entry["net_pct"], r["annual"]["return"], abs_tol=1e-8):
            raise ValueError("annual drift")
        result.append(entry)
    return result


def continuous(rows, account):
    gap.ledger(rows, account)
    dates = [r["date"] for r in rows]
    if dates != sorted(set(dates)):
        raise ValueError("calendar drift")
    ends = {r["date"][:7]: r["nav"] for r in rows}
    start = gap.years.START
    result = []
    for y in YEARS:
        series = [ends[f"{y}-{m:02d}"] for m in range(1, 13)]
        entry = year(y, start, series)
        if not isclose(
            entry["net_pct"],
            account["annual"][str(y)]["period_return_pct"],
            abs_tol=1e-8,
        ):
            raise ValueError("continuous annual drift")
        result.append(entry)
        start = series[-1]
    return result


def main():
    history = gap.recovery.history
    private = history.PRIVATE / "accounts.json"
    source = json.loads(gap.OUTPUT.read_bytes())
    controls = gap.years.framework.split.OUTPUT
    reference = gap.years.selective.OUTPUT
    trial = json.loads(gap.years.OUTPUT.read_bytes())
    if (
        source["years"] != checksum(gap.years.OUTPUT)
        or source["recovery"] != checksum(gap.recovery.OUTPUT)
        or checksum(private) != json.loads(gap.recovery.OUTPUT.read_bytes())["private"]
        or trial["control"] != checksum(controls)
        or trial["selective"] != checksum(reference)
    ):
        raise ValueError("changed annual inputs")
    studies = {}
    for profile in ("daily", "selective"):
        studies[profile + "_fresh"] = fresh(
            [
                r
                for r in trial["results"]
                if r["profile"] == profile and r["year"] in YEARS
            ]
        )
    base = {
        r["account"]["extra_round_trip_bps"]: r["account"]
        for r in json.loads(controls.read_bytes())["results"]
        if r["account"]["cohort"] == "bear_hold"
    }
    sized = {
        r["extra"]: r["trial"] for r in json.loads(reference.read_bytes())["results"]
    }
    for profile, items, refs in (
        ("daily", gap.recovery.audit.sales.paths.books(), base),
        ("selective", json.loads(private.read_bytes())["records"], sized),
    ):
        if sorted(r["extra"] for r in items) != [0, 25]:
            raise ValueError("incomplete scenarios")
        for r in items:
            studies[f"{profile}_continuous_{r['extra']}"] = continuous(
                r["rows"], refs[r["extra"]]
            )
    with OUTPUT.open("x") as file:
        json.dump(
            {
                "source": checksum(gap.OUTPUT),
                "runner": checksum(Path(__file__)),
                "summaries": {name: summary(v) for name, v in studies.items()},
                "records": studies,
            },
            file,
            allow_nan=False,
            indent=2,
        )
        file.write("\n")


if __name__ == "__main__":
    main()
