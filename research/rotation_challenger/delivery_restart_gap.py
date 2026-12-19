"""Matched calendar-year restart sensitivity for the two standard-cost profiles."""

import json
from datetime import date
from math import isclose, isfinite
from pathlib import Path
from statistics import fmean, median

import delivery_selective_recovery as recovery
import delivery_year_reports as years
import portfolio_research as engine
from delivery_reference_diagnostic import checksum

OUTPUT = Path(__file__).with_name("delivery_restart_gap_v1.json")


def parts(new_jan, new_year, old_jan, old_year):
    if any(
        not isfinite(v) or v <= -100 for v in (new_jan, new_year, old_jan, old_year)
    ):
        raise ValueError("invalid calendar return")
    a, b = 1 + new_jan / 100, 1 + old_jan / 100
    x, y = (1 + new_year / 100) / a, (1 + old_year / 100) / b
    jan = (a - b) * (x + y) * 50
    rest = (x - y) * (a + b) * 50
    if not isclose(jan + rest, new_year - old_year, abs_tol=1e-8):
        raise ValueError("compounding mismatch")
    return jan, rest


def classify(trips, year):
    closed = [t for t in trips if t["exit"][:4] == year]
    wins = sum(t["net_pnl"] > 0 for t in closed)
    result = {"win_rate_pct": 100 * wins / len(closed) if closed else None}
    for key, prior in (("prior", True), ("same", False)):
        group = [t for t in closed if (t["entry"][:4] < year) == prior]
        result[key] = {
            "closed": len(group),
            "wins": sum(t["net_pnl"] > 0 for t in group),
        }
    return result


def ledger(rows, ref):
    recovery.audit.verify_control(ref, rows)
    recovery.audit.sales.verify_nav(rows)
    d = date.fromisoformat
    actions = {d(r["date"]): r["actions"] for r in rows if r["actions"]}
    transfers = {d(r["date"]): r["transfers"] for r in rows if r["transfers"]}
    fills = [
        (d(r["date"]), "OPEN", s, "BUY" if q > 0 else "SELL", abs(q), p, f, a)
        for r in rows
        for a, s, _, q, p, f in r["orders"]
    ]
    marks = {s: p for _, s, _, _, p in rows[-1]["book"]}
    book = engine.round_trips.aggregate(
        engine.terminal_unit_fills(fills, actions, transfers), marks, 0
    )
    trips = book["round_trips"]
    m = ref["metrics"]
    if (
        not isclose(book["nav"], ref["ending_nav_inr"], abs_tol=0.005, rel_tol=0)
        or len(trips) != m["closed_round_trips"]
        or not isclose(
            100 * sum(t["net_pnl"] > 0 for t in trips) / len(trips),
            m["win_rate_pct"],
            abs_tol=1e-8,
        )
    ):
        raise ValueError("different portfolio outcomes")
    return trips


def paired(rows, ref, reset):
    trips = ledger(rows, ref)
    results = []
    start = years.START
    for r in reset:
        y = str(r["year"])
        block = [x for x in rows if x["date"][:4] == y]
        original = ref["annual"][y]
        new = r["annual"]
        if (
            block[0]["date"] != r["from"]
            or block[-1]["date"] != r["through"]
            or len(block) != r["sessions"]
            or new["start"] != years.START
        ):
            raise ValueError("different dates or capital")
        prev = start
        for i, m in enumerate(r["months"], 1):
            prefix = f"{y}-{i:02d}"
            close = max(x["date"] for x in block if x["date"][:7] == prefix)
            if m["month"] != prefix or m["through"] != close:
                raise ValueError("different month")
            if i == 1:
                january = next(x["nav"] for x in block if x["date"] == close)
        start = block[-1]["nav"]
        old = 100 * (start / prev - 1)
        if not isclose(old, original["period_return_pct"], abs_tol=1e-8):
            raise ValueError("different return")
        jan, rest = parts(
            r["months"][0]["return"], new["return"], 100 * (january / prev - 1), old
        )
        results.append(
            {
                "year": r["year"],
                "continuous_pct": old,
                "reset_pct": new["return"],
                "delta_pp": new["return"] - old,
                "january_pp": jan,
                "later_pp": rest,
                "dd_improvement_pp": original["drawdown_pct"] - new["drawdown"],
                "reset_win_pct": new["win_rate"],
                "continuous_trades": classify(trips, y),
            }
        )
    if [r["year"] for r in results] != list(range(2015, 2027)) or abs(
        results[0]["delta_pp"]
    ) > 1e-8:
        raise ValueError("missing year or changed origin")
    decade = results[1:-1]
    return {
        "years": results,
        "decade": summary(decade),
        "without_2021": summary([r for r in decade if r["year"] != 2021]),
    }


def summary(records):
    result = {
        "years": len(records),
        "median_delta_pp": median(r["delta_pp"] for r in records),
        "better": sum(r["delta_pp"] > 0 for r in records),
        "higher_1pp": sum(r["delta_pp"] >= 1 for r in records),
        "lower_1pp": sum(r["delta_pp"] <= -1 for r in records),
        "dd_better_1pp": sum(r["dd_improvement_pp"] >= 1 for r in records),
        "mean": {
            k: fmean(r[k] for r in records)
            for k in ("delta_pp", "january_pp", "later_pp", "dd_improvement_pp")
        },
    }
    for key in ("prior", "same"):
        result[key] = {
            k: sum(r["continuous_trades"][key][k] for r in records)
            for k in ("closed", "wins")
        }
    return result


def main():
    src = json.loads(years.OUTPUT.read_bytes())
    path = recovery.history.PRIVATE / "accounts.json"
    if (
        src["runner"] != checksum(Path(years.__file__))
        or src["control"] != checksum(years.framework.split.OUTPUT)
        or src["selective"] != checksum(years.selective.OUTPUT)
        or checksum(path) != json.loads(recovery.OUTPUT.read_bytes())["private"]
    ):
        raise ValueError("changed evidence")
    (daily,) = [
        r["rows"] for r in recovery.audit.sales.paths.books() if r["extra"] == 0
    ]
    (selective,) = [
        r["rows"] for r in json.loads(path.read_bytes())["records"] if r["extra"] == 0
    ]
    (control,) = [
        r["account"]
        for r in json.loads(years.framework.split.OUTPUT.read_bytes())["results"]
        if r["account"]["cohort"] == "bear_hold"
        and r["account"]["extra_round_trip_bps"] == 0
    ]
    (candidate,) = [
        r["trial"]
        for r in json.loads(years.selective.OUTPUT.read_bytes())["results"]
        if r["extra"] == 0
    ]
    reports = {
        k: paired(rows, ref, [r for r in src["results"] if r["profile"] == k])
        for k, rows, ref in (
            ("daily", daily, control),
            ("selective", selective, candidate),
        )
    }
    with OUTPUT.open("x") as f:
        json.dump(
            {
                "runner": checksum(Path(__file__)),
                "years": checksum(years.OUTPUT),
                "recovery": checksum(recovery.OUTPUT),
                "reports": reports,
            },
            f,
            allow_nan=False,
            indent=2,
        )
        f.write("\n")


if __name__ == "__main__":
    main()
