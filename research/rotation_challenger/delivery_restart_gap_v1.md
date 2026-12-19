# Independent January accounts versus continuous accounts

## Protocol · 19 December 2026 IST

[Independent years](delivery_year_reports_v1.md) reset cash, holdings, pending orders and allocation rotation. The continuous accounts retain all 4 across year boundaries. Both use the same ranking history. Compare calendar returns on identical sessions. Identify the January contribution and the February–December contribution using a symmetric split of the compounding interaction. For each interval multiply its return difference by the mean growth factor of the other interval. Verify the contributions add to the observed calendar return gap. Report positive and negative gaps separately, within-year drawdown differences, the 2016–2025 comparison excluding 2021, and the count of matched years. Keep the common 2015 origin and partial 2026 separate.

Recompute continuous completed positions from the saved fills with the engine's share and identifier conversions. Reconcile daily balances, final marked equity, count and wins. Separate January carryovers among all positions that fully exited that year from positions entered and closed in the same year. A position first bought in an earlier year can include additions and earlier partial sales. A win assigned to the exit year describes the entire trade. It cannot be treated as that year's net profit. Do not attribute the gap solely to idle cash, stock selection, notional size, fees or the first 4 sessions. No trade change.

## Findings

[Runner](delivery_restart_gap.py) · [Tests](test_delivery_restart_gap.py) · [Matched annual records](delivery_restart_gap_v1.json)

| Reset minus continuous, 2016–2025 | Daily | Selective |
|---|---:|---:|
| Years ahead | 2/10 | 1/10 |
| Years behind by at least 1 point | 7/10 | 7/10 |
| Mean annual gap, points | −3.37 | −3.51 |
| Median annual gap, points | −2.55 | −2.35 |
| January contribution, points | −1.77 | −1.66 |
| Remaining months, points | −1.61 | −1.85 |
| Mean gap excluding 2021, points | −2.74 | −2.53 |
| Average within-year drawdown reduction, points | −0.15 | −0.06 |

Each year receives equal weight. The mean measures a difference between annual returns. It is not a compounded growth rate. In 2021 selective sizing returned 61.82% from cash versus 74.11% carried forward. In 2024 it returned −0.83% from cash versus +8.09% carried forward. In 2019 resetting helped by 1.49 points. Average drawdown changes were inside tolerance. Both profiles had a larger than 1-point drawdown improvement from restarting in 2025.

In continuous selective sizing, 65 of 123 prior-year positions that closed were profitable, versus 492 of 1,054 opened and closed within their exit year. The comparable daily counts were 64/125 and 484/1,049. These groups differ in age and selection. The result does not justify retaining stocks because of calendar age. Keep the requested independent annual reports alongside the continuous results. For a cleaner attribution, start an empty and invested account at identical prior equity, preserve the same rotation and compare later fills. That would separate the influence of restarting account size from the loss of portfolio history.

Recreate via the restart gap module with the verified private histories kept in the dedicated data root. Both complete histories matched their reference fills and balances. Independent monthly compounding reproduced all 24 annual differences. A second calculation reproduced the aggregate bytes. This is retrospective evidence subject to the same membership limitations.
