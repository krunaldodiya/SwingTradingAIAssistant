"""Reconstruct daily cash and exposure from the frozen portfolio fill ledger."""

import csv
import json
import statistics
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path

import precommitted
import study


def fills_by_session(days, fills):
    byday = defaultdict(list)
    sessions = set(days)
    for f in fills:
        session = date.fromisoformat(f["day"])
        if session not in sessions or f["phase"] not in ("OPEN", "INTRADAY"):
            raise ValueError("fill outside replay sessions or supported phases")
        if f["side"] not in ("BUY", "SELL"):
            raise ValueError("invalid fill side")
        byday[session].append(f)
    return byday


def reconstruct(  # noqa: C901 - explicit daily accounting and action ordering
    days,
    data,
    cross,
    fills,
    bps,
    *,
    starting_equity=1_000_000.0,
    share_actions=None,
    gap_marks=None,
    position_transfers=None,
    verified_close_marks=None,
    active_symbols=None,
):
    byday = fills_by_session(days, fills)
    previous = dict(zip(cross[0][1:], cross[0][:-1], strict=True))
    holdings = defaultdict(float)
    cash = starting_equity
    rows = []
    for day in days:
        for symbol, multiplier in (share_actions or {}).get(day, {}).items():
            holdings[symbol] *= multiplier
        new = buys = sells = 0
        turnover = fees = 0.0
        for phase in ("OPEN", "INTRADAY"):
            changes = defaultdict(float)
            for f in (x for x in byday[day] if x["phase"] == phase):
                qty, price, fee = (
                    float(f["quantity"]),
                    float(f["price"]),
                    float(f["fee"]),
                )
                sign = 1 if f["side"] == "BUY" else -1
                changes[f["symbol"]] += sign * qty
                cash -= sign * qty * price + fee
                turnover += qty * price
                fees += fee
                buys += sign == 1
                sells += sign == -1
            for symbol, change in changes.items():
                old = holdings[symbol]
                current = old + change
                if current < -1e-7:
                    raise ValueError(f"negative position {day} {symbol}")
                if old < 1e-7 and current > 1e-7:
                    new += 1
                holdings[symbol] = max(0.0, current)
        for predecessor, successor in (position_transfers or {}).get(day, {}).items():
            if any(f["symbol"] in (predecessor, successor) for f in byday[day]):
                raise ValueError("fill violates the successor transition lock")
            precommitted.transfer_position(holdings, predecessor, successor)
        if cash < -0.01:
            raise ValueError(f"negative cash {day}: {cash}")
        active = {s: q for s, q in holdings.items() if q > 1e-7}
        if active_symbols is not None:
            active_symbols.append(frozenset(active))
        missing = {s: q for s, q in active.items() if day not in data[s].date_to_idx}
        # These marks were already supplied to the replay as valuation-only
        # gaps. Keep their admission separate from unresolved held marks.
        verified = {
            s: q
            for s, q in missing.items()
            if s in (verified_close_marks or {}).get(day, {})
        }
        value = sum(
            q
            * (
                gap_marks[day][s]
                if s in missing and gap_marks is not None
                else data[s].bars[data[s].date_to_idx[day]].close
            )
            for s, q in active.items()
        )
        nav = cash + value * (1 - bps / 20000)
        prior = previous.get(day)
        indicator = cross[1].get(prior)
        regime = (
            "unknown"
            if indicator is None
            else "rally"
            if indicator > 2
            else "bear"
            if indicator < -2
            else "sideways"
        )
        rows.append(
            {
                "day": str(day),
                "regime": regime,
                "nav": nav,
                "invested": value,
                "cash": cash,
                "exposure_pct": 100 * value / nav,
                "cash_pct": 100 * cash / nav,
                "holdings": len(active),
                "new_entries": new,
                "buy_fills": buys,
                "sell_fills": sells,
                "turnover": turnover,
                "fees": fees,
                **(
                    {
                        "unpriced_positions": {
                            s: q for s, q in missing.items() if s not in verified
                        }
                    }
                    if gap_marks is not None
                    else {}
                ),
                **(
                    {"verified_close_positions": verified}
                    if verified_close_marks is not None
                    else {}
                ),
            }
        )
    return rows


def summarize(rows):
    return {
        "sessions": len(rows),
        "mean_exposure_pct": statistics.mean(r["exposure_pct"] for r in rows),
        "median_exposure_pct": statistics.median(r["exposure_pct"] for r in rows),
        "mean_cash_pct": statistics.mean(r["cash_pct"] for r in rows),
        "median_cash_pct": statistics.median(r["cash_pct"] for r in rows),
        "idle_sessions": sum(r["invested"] < 0.01 for r in rows),
        "fully_deployed_sessions": sum(
            r["cash_pct"] <= 1 and r["invested"] >= 0.01 for r in rows
        ),
        "mean_holdings": statistics.mean(r["holdings"] for r in rows),
        "new_entries": sum(r["new_entries"] for r in rows),
        "turnover_inr": sum(r["turnover"] for r in rows),
        "fees_inr": sum(r["fees"] for r in rows),
    }


def main():
    panel = study.load(Path(sys.argv[1]))
    data, cross, _, _, days = panel
    grouped = defaultdict(list)
    with (study.HERE / "portfolio_fills.csv").open() as f:
        for row in csv.DictReader(f):
            grouped[row["model"], int(row["bps"])].append(row)
    expected = {
        (r["model"], r["bps"]): r
        for r in json.loads((study.HERE / "portfolio_research.json").read_text())[
            "results"
        ]
    }
    if set(grouped) != set(expected):
        raise ValueError("fill accounts differ from research accounts")
    daily, monthly, summaries = [], [], []
    for (model, bps), fills in sorted(grouped.items()):
        rows = reconstruct(days, data, cross, fills, bps)
        if abs(rows[-1]["nav"] - expected[model, bps]["nav"]) > 0.01:
            raise ValueError(f"NAV mismatch: {model} {bps}")
        daily.extend(dict(model=model, bps=bps, **r) for r in rows)
        months = defaultdict(list)
        regimes = defaultdict(list)
        for row in rows:
            months[row["day"][:7]].append(row)
            regimes[row["regime"]].append(row)
        for month, values in months.items():
            monthly.append(
                dict(
                    model=model,
                    bps=bps,
                    month=month,
                    partial=month == str(days[-1])[:7],
                    **summarize(values),
                    buy_fills=sum(r["buy_fills"] for r in values),
                    sell_fills=sum(r["sell_fills"] for r in values),
                )
            )
        summary = dict(
            model=model,
            bps=bps,
            **summarize(rows),
            months_one_new=sum(
                sum(x["new_entries"] for x in v) == 1 for v in months.values()
            ),
            months_20_to_30_new=sum(
                20 <= sum(x["new_entries"] for x in v) <= 30 for v in months.values()
            ),
            regimes={k: summarize(v) for k, v in regimes.items()},
        )
        summaries.append(summary)
    study.write_csv(study.HERE / "portfolio_utilization_daily.csv", daily)
    study.write_csv(study.HERE / "portfolio_utilization_monthly.csv", monthly)
    (study.HERE / "portfolio_utilization.json").write_text(
        json.dumps(
            {
                "method": "Gross marked stock value divided by NAV after estimated liquidation fees. Fully deployed: cash/NAV <= 1% with holdings. New entries are aggregate instrument flat-to-positive episodes, not signals.",
                "results": summaries,
            },
            indent=2,
        )
        + "\n"
    )


if __name__ == "__main__":
    main()
