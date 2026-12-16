"""Flag same-day fill mismatches and neutralize known event-day price contributions."""

import csv
import json
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path

import portfolio_utilization
import rotation
import study


def audit(panel, fills, events, bps):  # noqa: C901 - chronological ledger audit
    data, cross, _, _, days = panel
    daily = portfolio_utilization.reconstruct(days, data, cross, fills, bps)
    byday = defaultdict(list)
    for fill in fills:
        byday[fill["day"]].append(fill)
    accounts = defaultdict(float)
    event_effects = []
    opening_mismatches = 0
    raw_curve = [1_000_000.0]
    neutral_curve = raw_curve.copy()
    for row in daily:
        session = row["day"]
        todays_fills = byday[session]
        effect = 0.0
        for symbol in events[session]:
            series = data.get(symbol)
            if series is None:
                continue
            index = series.date_to_idx.get(date.fromisoformat(session))
            if not index:
                continue
            close = series.bars[index].close
            contribution = accounts[symbol] * (close - series.bars[index - 1].close)
            for fill in todays_fills:
                if fill["symbol"] == symbol:
                    side = 1 if fill["side"] == "BUY" else -1
                    contribution += (
                        side * float(fill["quantity"]) * (close - float(fill["price"]))
                    )
            if contribution:
                event_effects.append(
                    {
                        "day": session,
                        "symbol": symbol,
                        "price_contribution_inr": contribution,
                    }
                )
            effect += contribution
        for fill in todays_fills:
            symbol = fill["symbol"]
            accounts[symbol] += (1 if fill["side"] == "BUY" else -1) * float(
                fill["quantity"]
            )
            if fill["phase"] == "OPEN":
                series = data[symbol]
                bar = series.bars[series.date_to_idx[date.fromisoformat(session)]]
                opening_mismatches += abs(float(fill["price"]) - bar.open) > 1e-7
        neutral_curve.append(
            neutral_curve[-1] * ((row["nav"] - effect) / raw_curve[-1])
        )
        raw_curve.append(row["nav"])
    length = (study.END - study.START).days + 1
    return {
        "opening_mismatches": opening_mismatches,
        "event_effects": event_effects,
        "modeled": rotation.summary(raw_curve, length),
        "event_price_move_removed": rotation.summary(neutral_curve, length),
    }


if __name__ == "__main__":
    panel = study.load(Path(sys.argv[1]))
    prior_events = json.loads(
        (study.HERE / "corporate_action_matches.json").read_text()
    )
    events = defaultdict(set)
    for event in prior_events["events"]:
        if event["notices"]:
            events[event["date"]].add(event["symbol"])
    results = []
    for filename in (
        "portfolio_fills.csv",
        "selective_fills.csv",
        "signal_exit_fills.csv",
    ):
        accounts = defaultdict(list)
        with (study.HERE / filename).open() as stream:
            for fill in csv.DictReader(stream):
                accounts[fill["model"], int(fill["bps"])].append(fill)
        for (model, bps), fills in sorted(accounts.items()):
            results.append(
                {"model": model, "bps": bps, **audit(panel, fills, events, bps)}
            )
    (study.HERE / "action_fill_sensitivity.json").write_text(
        json.dumps(
            {
                "method": "Hold fills fixed; remove marked price contribution for symbol-dates with notices in the prior jump-matching artifact. Fees remain. This is a diagnostic scenario, not a corrected total return or upper bound.",
                "tested_notice_dates": {k: sorted(v) for k, v in events.items() if v},
                "results": results,
            },
            indent=2,
        )
        + "\n"
    )
