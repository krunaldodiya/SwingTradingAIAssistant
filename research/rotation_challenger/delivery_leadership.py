"""Descriptive participation gaps. Overlapping 20-session windows are dependent."""

import json
from collections import defaultdict
from datetime import date
from math import isfinite
from statistics import mean

import delivery_small_add_study as study
import portfolio_research as research


def compare(rows, evidence, prices, tri, start, end):
    dates = [r[0] for r in rows]
    if (
        dates != sorted(set(dates))
        or dates != [r[0] for r in evidence]
        or len(dates) != len(prices)
        or len(tri) != len(prices)
    ):
        raise ValueError("session mismatch")
    nav = [r[1] + r[2] for r in rows]
    if not all(isfinite(x) and x > 0 for series in (prices, tri, nav) for x in series):
        raise ValueError("invalid level")
    groups = defaultdict(list)
    for i in range(20, len(rows) - 1):
        if not start <= int(dates[i][:4]) <= end or int(dates[i + 1][:4]) > end:
            continue
        _, _, n, k, median = evidence[i]
        if median is None or not isfinite(median) or not 0 < k <= n:
            raise ValueError("missing participation evidence")
        group = (
            "flat_or_down"
            if prices[i] <= prices[i - 20]
            else "divergent"
            if median <= 0
            else "broad"
        )
        index = tri[i] / tri[i - 20] - 1
        account = nav[i] / nav[i - 20] - 1
        next_index = tri[i + 1] / tri[i] - 1
        next_account = nav[i + 1] / nav[i] - 1
        groups[group].append(
            (
                index * 100,
                account * 100,
                account < index,
                rows[i][2] / nav[i] * 100,
                (next_account - next_index) * 10000,
                k / n * 100,
            )
        )
    return {
        key: {
            "observations": len(values),
            **dict(
                zip(
                    (
                        "tri_pct",
                        "account_pct",
                        "lag_fraction",
                        "closing_exposure_pct",
                        "next_close_excess_bps",
                        "median_coverage_pct",
                    ),
                    map(mean, zip(*values, strict=True)),
                    strict=True,
                )
            ),
        }
        for key, values in groups.items()
    }


def main():
    root = research.study.HERE
    source, digest = research.daily_switching_frozen_source()
    evidence = source["decision_regime_evidence"]
    days = [date.fromisoformat(r[0]) for r in evidence]
    files = [
        root / x
        for x in (
            "official_nifty500_price.json",
            "official_nifty500_tri.json",
            "nifty500_daily_delivery_closeout_v1.json",
            "official_nifty500_special_session.json",
        )
    ]
    quotes = research.official_nifty500_price(days, files[0], allowed_extra=set())
    prices = [quotes[d] for d in days]
    tri = research.official_nifty500_total_return(days, files[1], allowed_extra=set())
    result = {
        "regime_digest": digest,
        "sources": {p.name: study.file_sha(p) for p in files},
    }
    accounts = json.loads(files[2].read_bytes())["accounts"]
    if [a["extra_round_trip_bps"] for a in accounts] != [0, 25]:
        raise ValueError("incomplete account comparison")
    for a in accounts:
        result[str(a["extra_round_trip_bps"])] = {
            str(start) + "-" + str(end): compare(
                a["daily"], evidence, prices, tri, start, end
            )
            for start, end in [(2016, 2020), (2021, 2025), (2016, 2025)]
        }
    study.stable_json(root / "delivery_leadership_v1.json", result)


if __name__ == "__main__":
    main()
