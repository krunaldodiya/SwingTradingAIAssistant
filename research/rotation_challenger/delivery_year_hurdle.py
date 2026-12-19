"""Owner's hypothetical fixed return and concentration of independent annual gains."""

import json
from datetime import date
from math import isclose, isfinite
from pathlib import Path
from statistics import median

import delivery_year_reports as years
from delivery_reference_diagnostic import checksum

OUTPUT = Path(__file__).with_name("delivery_year_hurdle_v1.json")
RATE = 0.075


def independent(rows):
    if [r["year"] for r in rows] != list(range(2015, 2026)):
        raise ValueError("expected 11 complete years")
    wins = []
    gains = []
    for row in rows:
        a = row["annual"]
        if (
            a["start"] != years.START
            or not isfinite(a["gain"])
            or not isclose(a["end"] - years.START, a["gain"], abs_tol=0.005, rel_tol=0)
            or not isclose(a["return"], 100 * a["gain"] / years.START, abs_tol=1e-8)
        ):
            raise ValueError("not a common fresh start")
        gains.append((a["gain"], row["year"]))
        if a["gain"] > years.START * RATE:
            wins.append(row["year"])
    ranked = sorted(gains, reverse=True)
    return {
        "annual_hurdle_inr": years.START * RATE,
        "years_ahead": wins,
        "median_return_pct": median(r["annual"]["return"] for r in rows),
        "total_gain_inr": sum(v for v, _ in gains),
        "fixed_total_gain_inr": len(rows) * years.START * RATE,
        "strongest_years": [y for _, y in ranked[:3]],
        "top3_gain_inr": sum(v for v, _ in ranked[:3]),
        "remaining8_gain_inr": sum(v for v, _ in ranked[3:]),
        "remaining8_fixed_gain_inr": 8 * years.START * RATE,
    }


def continuous(account):
    first = date.fromisoformat(account["annual"]["2015"]["first"])
    last = date.fromisoformat(account["annual"]["2026"]["last"])
    days = (last - first).days + 1
    end = account["ending_nav_inr"]
    m = account["metrics"]
    if days != 4366 or not isclose(
        100 * ((end / years.START) ** (365.25 / days) - 1), m["cagr"], abs_tol=1e-8
    ):
        raise ValueError("different continuous period")
    return {
        "first": str(first),
        "last": str(last),
        "fixed_end_inr": years.START * (1 + RATE) ** (days / 365.25),
        "simulated_end_inr": end,
        "simulated_cagr_pct": m["cagr"],
        "drawdown_pct": -m["dd"],
    }


def main():
    study = json.loads(years.OUTPUT.read_bytes())
    control = years.framework.split.OUTPUT
    trial = years.selective.OUTPUT
    if (
        study["control"] != checksum(control)
        or study["selective"] != checksum(trial)
        or study["runner"] != checksum(Path(years.__file__))
    ):
        raise ValueError("changed evidence")
    (base,) = [
        r["account"]
        for r in json.loads(control.read_bytes())["results"]
        if r["account"]["cohort"] == "bear_hold"
        and r["account"]["extra_round_trip_bps"] == 0
    ]
    (candidate,) = [
        r["trial"] for r in json.loads(trial.read_bytes())["results"] if r["extra"] == 0
    ]
    results = {}
    for label, account in (("daily", base), ("selective", candidate)):
        rows = [
            r for r in study["results"] if r["profile"] == label and r["year"] < 2026
        ]
        results[label] = {"fresh": independent(rows), "continuous": continuous(account)}
    with OUTPUT.open("x") as f:
        json.dump(
            {
                "runner": checksum(Path(__file__)),
                "source": checksum(years.OUTPUT),
                "assumed_rate": RATE,
                "results": results,
            },
            f,
            indent=2,
            allow_nan=False,
        )
        f.write("\n")


if __name__ == "__main__":
    main()
