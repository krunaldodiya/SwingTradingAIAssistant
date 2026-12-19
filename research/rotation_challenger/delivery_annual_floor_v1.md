# Positive-year consistency and gains given back

## Question and protocol · 19 December 2026 IST

The owner prioritizes positive calendar years even when growth is modest. Measure the number of nonpositive years and the counts reaching at least 1%, 2% and 5% net of modeled costs. Use every complete 2015–2025 test year for the independent ₹10 lakh starts and the continuous accounts. Apply the same comparison to both cost levels where data exist. Exclude partial 2026. Keep the standard 25% drawdown ceiling and long-horizon objectives.

An initial look at selective sizing's losing independent years showed positive interim returns in each. Check the same definitions on all years, including winners. Measure the first January–November month-end reaching each threshold from starting equity. Count how often the account subsequently finished negative, fell short of the threshold or ended higher than that first crossing. Record remaining return on the account and annual return difference from that crossing. Report the median and worst year and the net shortfall across years below each target. Use only observed balances. Do not assume an exit at the month-end close, same-day liquidity or a risk-free way to lock the gain. Month-end milestones and end-year labels describe outcomes and are never passed to the strategy.

## Findings

[Calculation](delivery_annual_floor.py) · [Tests](test_delivery_annual_floor.py) · [Annual and interim evidence](delivery_annual_floor_v1.json)

| 2015–2025 years out of 11 | Positive | ≥1% | ≥2% | ≥5% | ≥1% before December then ended negative |
|---|---:|---:|---:|---:|---:|
| Independent daily | 7 | 6 | 6 | 4 | 2 |
| Independent selective | 6 | 6 | 6 | 4 | 5 |
| Continuous daily | 7 | 7 | 7 | 5 | 3 |
| Continuous selective | 7 | 7 | 7 | 5 | 4 |
| Continuous daily +25 bps | 7 | 5 | 5 | 5 | 3 |
| Continuous selective +25 bps | 7 | 5 | 5 | 5 | 4 |

All 11 selective years reached 1% at a month-end by November in each measured scenario. In independent 2018, +4.34% through August became −13.35% by December. In 2023, +3.51% through June became +55.14% by December. Exiting at the first gain risks missing large advances and the recorded close could not be used to trade a signal computed at that close. In 2025 both the independent and continuous selective accounts first reached 1% at the June close and ended in loss. The continuous selective portfolio had losing years in 2016, 2018, 2022 and 2025. The independent version also lost in 2024.

No account satisfied the positive-year goal. Review evidence of fading gains at decision time across both winners and losers before proposing any exposure change. Simulate only next-session actions with actual fill limits. Keep historical outcomes separate from any expectation of a minimum future return.
