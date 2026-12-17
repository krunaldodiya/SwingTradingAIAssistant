# Daily Rank-First · Evening decisions and executed purchases

[Monthly table](nifty500_daily_review_monthly_bridge_2026-12-17.csv) · [Source ledger](nifty500_rank_first_daily_issuer_limit_2026-12-17_v1.json)

The table covers the **plain daily** arm at both costs, one row per month and cost. It does not describe the later smaller-position experiment or real brokerage activity. December 2026 ends on the 14th and is excluded from typical-month figures.

| Monthly count | Median of 143 full months at 25 bps | November 2026 at 25 bps |
|---|---:|---:|
| Evening reviews | 21 | 20 |
| Shortlist appearances, including repeats | 210 | 200 |
| Buy reservations | 58 | 53 |
| Purchases from these evenings, including the next month's open | 57 | 53 |
| Purchases executed within the month | 56 | 52 |
| Trading days with purchases | 20 | 16 |
| Trading days with an entry into a company absent from the portfolio | 10 | 4 |

A November 30 review resulted in two December 1 purchases. One October review purchase executed in November. Of the 53 purchases from November decisions, 48 increased exposure to companies already held and five introduced a company absent at the decision close. A re-entry can occur more than once. A shortlist appearance is neither a distinct issuer nor an order.

Columns ending in **in_month**, plus **buy_dates_in_month** and **fresh_dates_in_month**, use the opening date. Other columns use the evening date. **fresh_decisions** counts trading closes leading to at least one fresh entry. **pending** covers reservations beyond the replay cutoff. Counts are not capital, portfolio return, or win rate. Medians are independent and need not add up.

## Verify from the retained ledger

Run from this report's directory. This recomputes and compares every field without writing to the data root.

```python
import json, csv, collections, statistics
from pathlib import Path

data = json.loads(
    Path("nifty500_rank_first_daily_issuer_limit_2026-12-17_v1.json").read_bytes()
)
out = []
for acct in data["results"]:
    if acct["arm"] != "daily":
        continue
    rows = acct["review_ledger"]
    assert (
        len(rows) == data["sessions"]
        and all(x["opening"] == y["review"] for x, y in zip(rows, rows[1:]))
        and rows[-1]["opening"] is None
    )
    months = collections.defaultdict(collections.Counter)
    for x in rows:
        m = months[x["review"][:7]]
        f = x["filled"]
        fresh = f.get("new_portfolio_issuer", 0)
        n = sum(f.values())
        assert n + sum(x["opening_failures"].values()) == x["placed"]
        assert x["shortlist_count"] == x["placed"] + sum(x["close_reasons"].values()), x
        m.update(
            reviews=1,
            appearances=x["shortlist_count"],
            reservations=x["placed"],
            no_reservation_days=int(not x["placed"]),
            pending=x["opening_failures"].get("after_replay_cutoff", 0),
            fills_from_reviews=n,
            fresh_entries=fresh,
            fresh_decisions=int(fresh > 0),
            adds=n - fresh,
        )
        if x["opening"]:
            months[x["opening"][:7]].update(
                fills_in_month=n,
                fresh_in_month=fresh,
                buy_dates_in_month=int(n > 0),
                fresh_dates_in_month=int(fresh > 0),
            )
    for k in sorted(months):
        m = months[k]
        assert (
            m["buy_dates_in_month"]
            == acct["buy_frequency"]["by_month"][k]["unique_buy_dates"]
        )
        out.append(
            dict(
                month=k,
                cost_bps=acct["bps"],
                partial=int(k == "2026-12"),
                **dict(sorted(m.items())),
            )
        )
    assert sum(m["fills_in_month"] for m in months.values()) == sum(
        acct["buy_fill_types"].values()
    )
    complete = [v for k, v in months.items() if k != "2026-12"]
    print(
        acct["bps"],
        {k: statistics.median(m[k] for m in complete) for k in complete[0]},
        months["2026-11"],
    )

with Path("nifty500_daily_review_monthly_bridge_2026-12-17.csv").open() as file:
    assert list(csv.DictReader(file)) == [
        {k: str(v) for k, v in row.items()} for row in out
    ]
```
