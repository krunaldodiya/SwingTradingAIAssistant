"""Retrospective signal frequency and five-session forward price diagnostics."""

import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

import study

from swing_trading_ai_assistant.historical_evaluation import shared_strategy as shared


def main():  # noqa: C901 - causal signal and outcome accounting
    data, cross, sectors, membership, days = study.load(Path(sys.argv[1]))
    positions = {day: i for i, day in enumerate(cross[0])}
    counters = {
        p: {
            "sessions": 0,
            "signal_sessions": 0,
            "no_signal_sessions": 0,
            "max_no_signal_streak": 0,
            "ranked_rows": 0,
            "sector_missing": 0,
            "empty_book_shortlist_rows": 0,
        }
        for p in ("swing-growth-v3", "swing-growth-v4")
    }
    streak = dict.fromkeys(counters, 0)
    last = {p: {} for p in counters}
    groups = defaultdict(
        lambda: {
            "sessions": 0,
            "signal_sessions": 0,
            "ranked_rows": 0,
            "unique_events": 0,
            "mature": 0,
            "wins": 0,
            "return_sum_pct": 0.0,
        }
    )
    events = []
    rank_quality = defaultdict(list)
    for i, day in enumerate(days):
        n = positions[day]
        ranks = shared.rankings(
            data,
            cross,
            n,
            study.cohort(data, membership, day),
            profiles=tuple(counters),
        )
        prior = cross[0][n - 1]
        value = cross[1].get(prior)
        regime = (
            "unknown"
            if value is None
            else "rally"
            if value > 2
            else "bear"
            if value < -2
            else "sideways"
        )
        for profile, ranked in ranks.items():
            c = counters[profile]
            c["sessions"] += 1
            c["ranked_rows"] += len(ranked)
            c["sector_missing"] += sum(not sectors.get(x) for x in ranked)
            c["empty_book_shortlist_rows"] += len(
                shared.select(ranked, sectors, set(), set(ranked))
            )
            if ranked:
                c["signal_sessions"] += 1
                streak[profile] = 0
            else:
                c["no_signal_sessions"] += 1
                streak[profile] += 1
                c["max_no_signal_streak"] = max(
                    c["max_no_signal_streak"], streak[profile]
                )
            keys = ((profile, "year", str(day.year)), (profile, "regime", regime))
            for key in keys:
                groups[key]["sessions"] += 1
                groups[key]["signal_sessions"] += bool(ranked)
                groups[key]["ranked_rows"] += len(ranked)
            for rank, symbol in enumerate(ranked, 1):
                if i - last[profile].get(symbol, -100000) < 20:
                    continue
                last[profile][symbol] = i
                for key in keys:
                    groups[key]["unique_events"] += 1
                row = {
                    "profile": profile,
                    "date": day.isoformat(),
                    "symbol": symbol,
                    "rank": rank,
                    "regime": regime,
                    "sector_known": bool(sectors.get(symbol)),
                    "outcome": "PENDING",
                    "net_pct": None,
                }
                if i + 5 < len(days):
                    window = days[i + 1 : i + 6]
                    series = data[symbol]
                    if all(d in series.date_to_idx for d in window):
                        entry = series.bars[series.date_to_idx[window[0]]].open
                        exit_price = series.bars[series.date_to_idx[window[-1]]].close
                        net = 100 * (
                            (exit_price * (1 - 0.00125)) / (entry * (1 + 0.00125)) - 1
                        )
                        row.update(outcome="MATURE", net_pct=net)
                        rank_quality[
                            (profile, "top_5" if rank <= 5 else "rank_6_plus")
                        ].append(net)
                        for key in keys:
                            groups[key]["mature"] += 1
                            groups[key]["wins"] += net > 0
                            groups[key]["return_sum_pct"] += net
                    else:
                        row["outcome"] = "MISSING_BARS"
                events.append(row)
    for c in groups.values():
        c["win_rate_pct"] = 100 * c["wins"] / c["mature"] if c["mature"] else None
        c["mean_net_pct"] = c["return_sum_pct"] / c["mature"] if c["mature"] else None
    payload = {
        "status": "retrospective_exploratory_not_live_safety_complete",
        "range": [str(days[0]), str(days[-1])],
        "profile_counts": counters,
        "groups": [
            {"profile": p, "dimension": d, "value": v, **metrics}
            for (p, d, v), metrics in sorted(groups.items())
        ],
        "assumptions": [
            "repeated symbol suppressed for 20 sessions per profile",
            "next session open to fifth session close, 25 bps round trip, no fills or portfolio limits",
            "no live safety archive; sector mapping current; empty-book shortlist is hypothetical",
            "calendar is observed union not independently complete",
            "survivor bias and unresolved corporate actions",
            "overlapping outcomes are not independent",
        ],
        "rank_quality": [
            {
                "profile": profile,
                "rank_band": band,
                "events": len(values),
                "win_rate_pct": 100 * sum(v > 0 for v in values) / len(values),
                "mean_net_pct": sum(values) / len(values),
            }
            for (profile, band), values in sorted(rank_quality.items())
        ],
        "event_count": len(events),
    }
    (study.HERE / "signal_funnel.json").write_text(json.dumps(payload, indent=2) + "\n")
    with (study.HERE / "signal_events.csv").open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(events[0]))
        writer.writeheader()
        writer.writerows(events)


if __name__ == "__main__":
    main()
