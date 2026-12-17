"""Paired checks on complete years and the verified weak-market daily paths."""

import json
from math import isfinite, prod
from pathlib import Path
from unittest.mock import patch

import delivery_bear_hold as trial
import delivery_small_add_study as study
import portfolio_research as engine

SOURCE = Path(__file__).with_name("delivery_bear_hold_v1.json")


def compare_years(base, candidate):
    years = sorted(base)
    if (
        len(years) < 2
        or set(base) != set(candidate)
        or years != list(range(years[0], years[-1] + 1))
    ):
        raise ValueError("missing or unpaired years")

    def score(selected):
        def compound(mapping):
            return 100 * (
                prod(1 + mapping[y] / 100 for y in selected) ** (1 / len(selected)) - 1
            )

        old, new = compound(base), compound(candidate)
        return {"baseline_pct": old, "candidate_pct": new, "delta_pp": new - old}

    best = max(years, key=candidate.get)
    omissions = {str(y): score([k for k in years if k != y]) for y in years}
    return {
        "best_candidate_year": best,
        "without_best": omissions[str(best)],
        "leave_one_out": omissions,
        "carried_windows": {
            f"{years[i]}-{years[i + n - 1]}": score(years[i : i + n])
            for n in (5, 10)
            for i in range(len(years) - n + 1)
        },
    }


def verify_curve(curve, row, count):
    if (
        len(curve) != count + 1
        or any(not isfinite(x) or x <= 0 for x in curve)
        or engine.paper_digest(curve) != row["nav_sha256"]
    ):
        raise ValueError("daily NAV length, value or digest mismatch")


def annual():
    saved = json.loads(SOURCE.read_bytes())
    if saved["runner"] != study.file_sha(Path(trial.__file__)):
        raise ValueError("unmatched study runner")
    grouped = {}
    for account in saved["results"]:
        if not account["valid"] or not account["complete_years"]["valid"]:
            raise ValueError("incomplete account")
        grouped[account["delivery_extra_bps"], account["arm"]] = {
            int(r["period"]): r["net_return_pct"]
            for r in account["by_calendar_year"]
            if not r["partial_period"]
        }
    return {
        str(b): compare_years(grouped[b, "baseline"], grouped[b, "bear_hold"])
        for b in (0, 25)
    }


def main():
    saved = json.loads(SOURCE.read_bytes())
    summary = {"source": study.file_sha(SOURCE), "annual": annual()}
    original = engine.matrix_account
    curves = {}
    dates = []

    def capture(*args, **kwargs):
        curve, fills = original(*args, **kwargs)
        row = saved["results"][len(curves)]
        days = args[0][-1]
        if not dates:
            dates.extend(days)
        if list(days) != dates:
            raise ValueError("unmatched trading grid")
        verify_curve(curve, row, len(days))
        key = (
            row["delivery_extra_bps"],
            "native" if row["arm"] == "baseline" else row["arm"],
        )
        if key in curves:
            raise ValueError("duplicate account")
        curves[key] = curve
        return curve, fills

    with patch.object(engine, "matrix_account", capture):
        trial.main()
    if len(curves) != 4 or len(dates) != 2961:
        raise ValueError("incomplete replay")
    for key, count in (
        ("full", len(dates)),
        ("complete", sum(d.year < 2026 for d in dates)),
    ):
        duration = (dates[count - 1] - dates[0]).days + 1
        summary[key] = engine.paired_retry_block_intervals(
            {k: c[: count + 1] for k, c in curves.items()}, duration
        )
    study.stable_json(SOURCE.with_name("delivery_bear_reliability_v1.json"), summary)


if __name__ == "__main__":
    main()
