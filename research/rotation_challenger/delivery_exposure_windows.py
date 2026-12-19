"""Verify matched deployment accounts against closing capital and calendar periods."""

import json
from math import isclose, prod
from pathlib import Path

import delivery_full_target as trial

ROOT = Path(__file__).parent
CONTROL = ROOT / "delivery_bear_hold_capacity_v2.json"


def windows(row):
    balances = row["annual_balances"]
    returns = row["metrics"]["annual_return_pct"]
    values = {}
    for year in range(2015, 2027):
        key = str(year)
        balance = balances[key]
        if not balance["through"].startswith(key + "-") or not isclose(
            balance["ending_nav_inr"],
            balance["ending_cash_inr"] + balance["marked_holdings_inr"],
            abs_tol=0.01,
            rel_tol=0,
        ):
            raise ValueError("year-end balance mismatch")
        values[year] = balance["ending_nav_inr"]
        if year > 2015 and not isclose(
            values[year],
            values[year - 1] * (1 + returns[key] / 100),
            abs_tol=0.01,
            rel_tol=0,
        ):
            raise ValueError("annual return mismatch")
    if not isclose(values[2026], row["ending_nav_inr"], abs_tol=0.01, rel_tol=0):
        raise ValueError("partial year mismatch")

    def growth(first, last):
        return 100 * (
            (values[last] / values[first - 1]) ** (1 / (last - first + 1)) - 1
        )

    return {
        "2016-20": growth(2016, 2020),
        "2021-25": growth(2021, 2025),
        "2016-25": growth(2016, 2025),
        "excluding_2021": 100
        * (
            prod(1 + returns[str(y)] / 100 for y in range(2016, 2026) if y != 2021)
            ** (1 / 9)
            - 1
        ),
        "rolling_five": [growth(y, y + 4) for y in range(2016, 2022)],
        "2026_partial": returns["2026"],
    }


def paired():
    doc = json.loads(trial.OUTPUT.read_bytes())
    if (
        doc["runner"] != trial.audit.checksum(Path(trial.__file__))
        or doc["source"] != trial.audit.REFERENCE
        or trial.audit.checksum(CONTROL) != doc["source"]
    ):
        raise ValueError("source mismatch")
    pairs = []
    refs = json.loads(CONTROL.read_bytes())["results"]
    for arm in doc["results"]:
        fee = arm["extra"]
        (base,) = [
            r
            for r in refs
            if r["cohort"] == "bear_hold"
            and r["cap_fraction"]
            and r["extra_round_trip_bps"] == fee
        ]
        candidate = arm["trial"]
        if (
            candidate["extra_round_trip_bps"] != fee
            or candidate["cap_fraction"] != base["cap_fraction"]
            or candidate["status"] != "VERIFIED"
            or candidate["cohort"] != base["cohort"]
        ):
            raise ValueError("unmatched execution settings")
        score = trial.compare_metrics(base["metrics"], candidate["metrics"])
        if any(arm[k] != v for k, v in score.items()):
            raise ValueError("score mismatch")
        for row, key in ((base, "baseline_use"), (candidate, "trial_use")):
            use = arm[key]
            if not (
                use["sessions"] == arm["counts"]["reviews"] == 2961
                and 0 <= use["in_band"] <= use["sessions"]
                and isclose(
                    use["mean"], row["metrics"]["mean_exposure_pct"], abs_tol=1e-7
                )
            ):
                raise ValueError("deployment mismatch")
        pairs.append({"extra": fee, "base": windows(base), "trial": windows(candidate)})
    if [r["extra"] for r in pairs] != [0, 25]:
        raise ValueError("missing cost pair")
    return pairs


if __name__ == "__main__":
    print(json.dumps(paired(), indent=2))
