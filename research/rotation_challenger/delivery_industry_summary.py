"""Compare frozen opening weights with the following month's price moves."""

import hashlib
import json
from itertools import pairwise
from pathlib import Path
from statistics import mean, median

HERE = Path(__file__).parent


def matched(months, opening):
    dates = list(pairwise(sorted(opening)))
    if [(m["from"], m["to"]) for m in months] != dates:
        raise ValueError("month mismatch")
    for m in months:
        effect = m["top10_fixed_weight_relative_pp"]
        if (m["matched_names"] == 10) != (effect is not None):
            raise ValueError("partial attribution")
        if effect is None:
            continue
        cash = opening[m["from"]]["cash_pct"] / 100
        if not 0 <= cash <= 1:
            raise ValueError("invalid cash")
        yield (
            m["from"],
            effect,
            -cash * m["price_index_pct"],
            m["portfolio_net_pct"] - m["benchmark_tri_pct"],
            m["price_index_pct"],
        )


def main():
    data = json.loads((HERE / "delivery_industry_forward_v1.json").read_bytes())
    for key, filename in [
        ("runner", "delivery_industry_forward.py"),
        ("source", "delivery_industry_exposure_v1.json"),
    ]:
        if hashlib.sha256((HERE / filename).read_bytes()).hexdigest() != data[key]:
            raise ValueError("receipt mismatch")
    source = json.loads((HERE / "delivery_industry_exposure_v1.json").read_bytes())
    books = {
        (a["cohort"], a["extra_round_trip_bps"]): a["monthly"]
        for a in source["accounts"]
    }
    for a in data["accounts"]:
        key = a["cohort"], a["extra_bps"]
        rows = list(matched(a["months"], books.pop(key)))
        print(key, len(a["months"]))
        for label, group in [
            ("all", rows),
            ("early", [r for r in rows if r[0] < "2019"]),
            ("late", [r for r in rows if r[0] >= "2019"]),
            ("up", [r for r in rows if r[4] > 0]),
            ("other", [r for r in rows if r[4] <= 0]),
        ]:
            if group:
                print(
                    label,
                    len(group),
                    sum(r[1] < 0 for r in group),
                    *(round(mean(r[i] for r in group), 4) for i in (1, 2, 3)),
                    round(median(r[1] for r in group), 4),
                )
    if books:
        raise ValueError("missing accounts")


if __name__ == "__main__":
    main()
