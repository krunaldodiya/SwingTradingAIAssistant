# Keeping a top-20 industry peer during rallies

**Sensitivity warning.** This trial treated unclassified stocks as industry peers. [Removing those comparisons](delivery_neutral_industry_v1.md) lowered net CAGR from 15.13% to 13.98%. Historical industry timing is unverified.

[Predeclared rule](delivery_sector_hold.py) at b6fc49d3. [Trial](delivery_sector_hold_v1.json) and [control](delivery_bear_hold_capacity_v2.json). Run the trial against the frozen ffaeec2d execution checkout first on the module path with the main repository as the original evidence root. All six original accounts reproduced. Both arms use daily reviews, weak-market retention, delivery fees and the shared 0.5% liquidity cap.

| January 2015 through 14 December 2026 | Net CAGR | Wins | Maximum decline | Modeled costs |
|---|---:|---:|---:|---:|
| Control | 13.66% | 46.75% | 26.95% | ₹849,996 |
| Industry peer | 15.13% | 45.45% | 27.35% | ₹824,295 |
| Control +25 bp | 11.22% | 45.15% | 29.66% | ₹1,205,589 |
| Industry peer +25 bp | 12.49% | 43.97% | 29.22% | ₹1,186,359 |

The standard trial changed 991 of 1,355 rally reviews. The 1,549 changed targets count decisions, not completed trades. Costs decreased by ₹25,701, but holdings and subsequent balances changed too. The CAGR improvement exceeds one point at both costs, as does the win-rate loss. Neither drawdown change exceeds one point. Both breach 25%. The trial peaked on 8 February 2024, bottomed on 7 April 2025 and regained the peak after 695 sessions at standard costs. Under stress it remained below peak at the end. Ending balances include one unliquidated security worth ₹183,422 or ₹139,437 respectively.

Compounding calendar-year returns with carried holdings, standard CAGR rose from 7.44% to 9.87% in 2016–20 and fell from 20.86% to 20.60% in 2021–25. Over 2016–25 the result was 15.11% versus 13.95% for the control, within one point of the Nifty 500 total return of 14.76% and below Parag Parikh Flexi Cap Direct at 18.25% [in the matched study](NIFTY500_FUND_PERIODS.md). These are overlapping retrospective comparisons. No independent forward validation.

Keep the rule experimental. Next isolate whether the longer decline came from retained peers, other holdings, or exposure changes before attempting a risk adjustment.
