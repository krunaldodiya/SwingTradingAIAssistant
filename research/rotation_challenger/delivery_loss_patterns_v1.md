# What preceded losing trades and losing months?

[Monthly records and matched results](delivery_loss_patterns_v1.json) · [Calculation](delivery_loss_patterns.py) · [Earlier streak study](delivery_loss_runs_v1.md)

The strongest repeatable clue concerns positions already held when a month began. After a negative month their average contribution was weaker in both 5-year periods, across both profiles and cost settings. They still contributed positively on average in the earlier period. A blanket sale would sacrifice rebounds.

## All 143 complete months from January 2015 through November 2026

| Continuous account | Negative months | Separate runs | Opening lots lost | Purchases lost | Opening lots lost more | Closed trades flat or profitable in losing months |
|---|---:|---:|---:|---:|---:|---:|
| Rank-First Daily | 67 | 34 | 57 | 51 | 40 | 31 |
| Daily +25 bp | 67 | 34 | 57 | 52 | 41 | 27 |
| Selective sizing | 66 | 33 | 55 | 52 | 40 | 30 |
| Selective +25 bp | 67 | 33 | 55 | 54 | 42 | 28 |

All 4 longest runs were 5 months. In the 33 selective-sizing losing months that continued an existing losing run, opening shares lost money in 29 and contributed the larger loss in 23. In the 77 other, nonnegative months opening shares lost money in only 2. This contemporaneous relationship cannot serve as a forecast.

## Information available at the prior month-end

Mean contribution of opening shares in percentage points of starting portfolio value. The other months follow a flat or positive month.

| Selective sizing | Prior month negative | Other months | Negative opening contribution after a losing month |
|---|---:|---:|---:|
| 2016–2020 | +0.22 | +1.05 | 16/31 |
| 2021–2025 | −0.21 | +2.65 | 11/25 |
| 2016–2020 +25 bp | +0.17 | +1.02 | 16/31 |
| 2021–2025 +25 bp | −0.27 | +2.61 | 11/25 |

These contributions depend on capital invested, holding duration and market conditions. Account for these before considering a rule. The month includes the first overnight gap, which an opening sale cannot avoid.

## Would avoiding entries have screened out losses?

Of 1,340 completed selective company trades, 711 lost and 629 won. A 3-session losing streak immediately before the entry would have flagged 77 losers and 78 winners. A prior losing calendar month flagged 320 losers and 307 winners. Among trades after 3 losing sessions, the mean contribution relative to other entries in the same month shifted from −3.69 bp to +21.10 bp between the 2 periods. No consistent case for pausing purchases.

## Reproduction and scope

Reconcile the 4 simulated continuous histories to their saved account results, daily holdings, cash and closing marks. Include the partial December through 14 December 2026 separately in the records and full trade census. Exclude open trades from wins. Calendar losses include open marks. Sum lifetime profits on the exit month separately from the monthly change in equity. The residual includes changes in open trade profits. Independently mark shares from the previous close through month-end or sale, adjust splits and security transfers, and prorate partial sales and sale fees within each allocation. Attribute the remaining change to this month's purchases including additions. Neither attribution is a simulated strategy change.

For entry cohorts use only prior-close market regime, prior 3 or more consecutive portfolio losses, trailing 20-session negative portfolio change when available, and previous completed month loss. Flags overlap. Monthly flag pairs give losing then winning completed trades by entry month. Normalize lifetime trade P&L by equity immediately before entry. Compare mean contributions within entry months having both groups and weight months equally. Prior-month loss has no within-month contrast. Split periods require entry and exit inside the window. Trades can overlap and recent cohorts are censored. Multiple exploratory comparisons and incomplete historical membership evidence preclude a walk-forward claim.

Next test opening lots after losing months by prior-known relative strength, with comparable capital and time at risk, counting avoided losses and forfeited winners after the earliest executable open. Require matched portfolio replay before any promotion.
