# April 2021 additions and price availability

[3-notice comparison](delivery_april_replay_v1.md) · [Archive check](delivery_april_quotes.py) · [Quote counts](delivery_april_quotes_v1.json) · [Tests](test_delivery_amended_cases.py)

For each decision from 29 April through 3 June 2021, the incoming stock needed 241 consecutive EQ sessions including that close. The 25 rolling windows span 265 distinct exchange files beginning 13 May 2020. All matched the saved archive digests. The audit required the exact symbol and security identifier and rejected ambiguous rows.

| Incoming company | EQ sessions per window | Complete windows | Evidence |
|---|---:|---:|---|
| Burger King India | 92–116 | 0/25 | No matching rows on the first 149 dates. First EQ observation on 14 December 2020. |
| Infibeam Avenues | 231 | 0/25 | 10 BE sessions from 10 December through 23 December 2020 were inside every lookback. EQ resumed 24 December. |

Each gap is sufficient to fail the existing EQ history requirement. No BE observations were treated as tradable EQ quotes. This does not establish a suspension, an official listing date, or continuous investability. The audit leaves the simulations unchanged.
