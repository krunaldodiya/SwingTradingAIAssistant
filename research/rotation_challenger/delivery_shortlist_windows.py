"""Paired calendar windows with continuous holdings and no partial 2026."""

import json
from math import isclose
from pathlib import Path

HERE = Path(__file__).parent


def account(file, extra, arm):
    rows = json.loads((HERE / f"delivery_{file}_v1.json").read_bytes())["results"]
    (result,) = [
        r["account"]
        for r in rows
        if r.get("arm") == arm
        and r["account"]["cohort"] == "bear_hold"
        and r["account"]["extra_round_trip_bps"] == extra
    ]
    if result["status"] != "VERIFIED" or result["cap_fraction"] != 0.005:
        raise ValueError("unverified account")
    return result


def compare(base, challenger):
    for year in map(str, range(2015, 2026)):
        stamps = set()
        for a in (base, challenger):
            b = a["annual_balances"][year]
            prev = (
                1000000
                if year == "2015"
                else a["annual_balances"][str(int(year) - 1)]["ending_nav_inr"]
            )
            period = a["annual"][year]
            if b["through"] != period["last"] or not isclose(
                b["ending_nav_inr"] / prev,
                1 + period["period_return_pct"] / 100,
                abs_tol=1e-9,
            ):
                raise ValueError("year-end mismatch")
            stamps.add((period["first"], period["last"]))
        if len(stamps) != 1:
            raise ValueError("different sessions")

    def growth(a, start, end):
        b = a["annual_balances"]
        return 100 * (
            (b[str(end)]["ending_nav_inr"] / b[str(start - 1)]["ending_nav_inr"])
            ** (1 / (end - start + 1))
            - 1
        )

    return {
        f"{start}-{end}": round(
            growth(challenger, start, end) - growth(base, start, end), 4
        )
        for n in (1, 5, 10)
        for start in range(2016, 2027 - n)
        for end in [start + n - 1]
    }


def windows(extra):
    return compare(
        account("split_controls", extra, None),
        account("resilience_parts", extra, "shortlist"),
    )


if __name__ == "__main__":
    print(json.dumps({str(x): windows(x) for x in (0, 25)}, indent=2))
