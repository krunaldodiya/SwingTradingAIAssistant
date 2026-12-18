"""Temporal reliability of pre-entry forecasts grouped by decision year."""

import json
from hashlib import sha256
from math import isclose
from pathlib import Path


def checksum(path):
    return sha256(path.read_bytes()).hexdigest()


SOURCE = Path(__file__).with_name("delivery_episode_rank_v1.json")


def temporal(scores, model):
    years = {k: v for k, v in scores.items() if k.isdigit()}
    if set(years) != set(map(str, range(2016, 2027))):
        raise ValueError("incomplete decision years")
    for field in ("n", "wins"):
        if sum(r[field] for r in years.values()) != scores["all"][field]:
            raise ValueError("unreconciled counts")
    forecast = model + "_expected"
    brier = model + "_brier"
    for field in (forecast, brier):
        if not isclose(
            sum(r[field] * r["n"] for r in years.values()) / scores["all"]["n"],
            scores["all"][field],
            abs_tol=1e-12,
            rel_tol=0,
        ):
            raise ValueError("unreconciled scores")
    years.pop("2026")
    n = sum(r["n"] for r in years.values())
    errors = {
        year: 100 * (r[forecast] - r["wins"] / r["n"]) for year, r in years.items()
    }

    def avg(field):
        return sum(r[field] * r["n"] for r in years.values()) / n

    worst = max(errors, key=lambda k: abs(errors[k]))
    return {
        "n": n,
        "predicted": 100 * avg(forecast),
        "observed": 100 * sum(r["wins"] for r in years.values()) / n,
        "annual_gap_pp": sum(abs(v) * years[k]["n"] for k, v in errors.items()) / n,
        "worst_year": worst,
        "worst_signed_pp": errors[worst],
        "brier": avg(brier),
        "better_than_half": sum(r[brier] < 0.25 for r in years.values()),
    }


def audit():
    data = json.loads(SOURCE.read_bytes())
    if data["runner"] != checksum(SOURCE.with_name("delivery_episode_rank.py")) or data[
        "source"
    ] != checksum(SOURCE.with_name("delivery_sector_hold_v1.json")):
        raise ValueError("changed source")
    return [
        (r["arm"], r["extra"], model, temporal(r["scores"], model))
        for r in data["reports"]
        for model in ("rank", "pool")
    ]


if __name__ == "__main__":
    for arm, cost, model, result in audit():
        print(
            arm,
            cost,
            model,
            *(round(v, 6) if isinstance(v, float) else v for v in result.values()),
        )
