"""Lag daily regimes before grouping returns and charges. Diagnostics only."""

import json
from collections import defaultdict
from math import fsum, log, log1p
from statistics import mean

import delivery_small_add_study as study
import portfolio_research as research


def summarize(days, rows, start, end):
    if [r[0] for r in rows] != [r[0] for r in days] or [r[0] for r in rows] != sorted(
        {r[0] for r in rows}
    ):
        raise ValueError("unmatched daily dates")
    groups = defaultdict(list)
    nav = [sum(row[1:3]) for row in rows]
    for i in range(1, len(rows)):
        if start <= int(rows[i][0][:4]) <= end:
            groups[days[i - 1][1]].append(
                (
                    log(nav[i] / nav[i - 1]),
                    log1p(rows[i][9] / nav[i]),
                    rows[i - 1][2] / nav[i - 1],
                    rows[i][9],
                )
            )
    out = {}
    for label, observations in groups.items():
        returns, costs, exposure, fees = zip(*observations, strict=True)
        out[label] = {
            "sessions": len(returns),
            "mean_log_net_bps": mean(returns) * 10000,
            "mean_log_fee_bps": mean(costs) * 10000,
            "prior_invested_pct": mean(exposure) * 100,
            "charges_inr": fsum(fees),
        }
    return out


def main():
    source, digest = research.daily_switching_frozen_source()
    ledger = research.study.HERE / "nifty500_daily_delivery_closeout_v1.json"
    accounts = json.loads(ledger.read_bytes())["accounts"]
    summary = {"regime_source": digest, "ledger": study.file_sha(ledger)}
    for account in accounts:
        summary[str(account["extra_round_trip_bps"])] = {
            f"{a}-{b}": summarize(
                source["decision_regime_evidence"], account["daily"], a, b
            )
            for a, b in [(2016, 2020), (2021, 2025), (2016, 2025)]
        }
    study.stable_json(research.study.HERE / "delivery_regime_summary_v1.json", summary)


if __name__ == "__main__":
    main()
