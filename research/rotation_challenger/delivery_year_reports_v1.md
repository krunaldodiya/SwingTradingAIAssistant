# Independent yearly swing simulations

## Scope

Each January starts with ₹10,00,000 in cash, ₹2,50,000 per allocation, 0 holdings, 0 pending orders and the first allocation due. The first session provides a decision for the next open. No December orders, shares or proceeds roll forward. Month boundaries within a year preserve the portfolio. At each year-end any open positions are marked at their closing values, with no invented liquidation or exit fee. 2026 stops on 14 December.

Use 2 profiles and standard modeled Angel One delivery charges. The profiles share the verified daily selection, sell rules, 0.5% volume cap, calendar and whole-share treatment. Selective sizing uses its previously frozen decision-close indicators, including the trailing 20 versus 252-session volatility of a separate daily reference series. Prior prices, liquidity, industry and indicator history remain available for signal warm-up. The reference account supplies no cash, orders or positions to the test portfolios. The 2015 opening equity and year-end balances must agree with the published continuous profiles. Later years can differ from continuous results.

## Reading the reports

- Net change includes realized and unrealized gains and modeled fees. Each return uses that period's actual starting value. Monthly gains sum to the annual change before rounding. Monthly returns compound within that year only.
- A completed trade runs from opening a position to its last sale across allocations. Attribute its whole net result to the exit month. Partially sold and still-open positions do not count as closed. Monthly win rate and monthly portfolio return can have different signs.
- Profit factor divides gross profits on net winning trades by absolute losses on net losing trades. Payoff divides average gain by average loss magnitude. No losses make these ratios undefined. No completed trades leave win rate undefined.
- Sharpe uses daily portfolio returns with a 0% hurdle, sample standard deviation and annualization by the square root of 252. Short monthly estimates are noisy. Drawdown measures losses from the highest equity since the period began, including opening equity. Monthly drawdowns reset the high at the month boundary, while annual drawdowns retain the high across months.
- Do not compound the independent yearly results or use them as proof of continuous drawdown compliance. Historical membership remains incomplete. No probability, execution guarantee or live promotion follows from these simulations.

## Reproduction

Run [the annual driver](delivery_year_replay.py) with the frozen capacity checkout first on the Python path and the main repository as the original source, following the [reference workflow](delivery_sideways_exposure_v1.md). Use a fresh destination for the [aggregate output](delivery_year_reports_v1.json). The optional rebound trial shares the corrected input preparation only. [Annual calculations](delivery_year_reports.py) verify fills, cash, liquidity, closed trades, daily marks and monthly totals. [Tests](test_delivery_year_reports.py) cover positions spanning months, January resets and undefined ratios.

## Verification · 19 December 2026 IST

Both profiles cover 2,961 trading sessions each across 12 separate years. All 288 monthly records reconcile to opening and closing capital and total closed wins. The 2015 accounts both finish at ₹10,27,736.29, matching their original controls. In that year the volatility signal lacks enough history to alter selection weights. Selective sizing was profitable in 6 of 11 full years. Its best was 2021 (+61.82%) and worst was 2018 (−13.35%). The first-year closed-trade profit factor was 0.80 despite positive account performance because the latter includes changes in open holdings.

## Hypothetical fixed deposit and return concentration

[Calculation](delivery_year_hurdle.py) · [Matched results](delivery_year_hurdle_v1.json) · [Tests](test_delivery_year_hurdle.py)

The owner's illustrative 7.5% effective annual return is held constant for comparison. No claim is made about actual bank rates. All values are before personal tax. For the continuous portfolio use the simulation's inclusive day count of 4,366 days divided by 365.25. With reinvestment ₹10 lakh becomes ₹23.74 lakh versus ₹51.47 lakh for selective sizing. The simulation's drawdown reached 26.11%. This comparison does not equate the risks.

For independent ₹10 lakh January starts use the 11 full calendar years ending 2025 and exclude partial 2026. The fixed scenario earns ₹75,000 per year, ₹8.25 lakh across the 11 runs. Selective sizing earns ₹14.90 lakh in total but beats the hurdle in only 2017, 2020, 2021 and 2023. Its median return is 2.77%. The 2021 result of 61.82% is a single year's return. Its 3 strongest years contributed ₹14,87,932.58 and the remaining 8 contributed ₹2,260.75. Removing the best observations is hindsight sensitivity only. The historical ranking cannot anticipate those years. Carry the fixed hurdle, annual median and contribution of exceptional years as diagnostics for later tests.
