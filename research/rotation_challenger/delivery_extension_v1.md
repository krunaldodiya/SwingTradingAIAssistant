# First purchases after unusually high closes

18 December 2026 · [Results](delivery_extension_v1.json) · [Runner](delivery_extension.py) · [Matched fund periods](NIFTY500_FUND_PERIODS.md)

**Keep the current research control.** At standard costs the trial moved all three measures in the desired direction by less than one percentage point. Higher costs reversed the growth and win-rate gains. Both drawdowns exceeded 25%.

| Daily account | Net CAGR | Win rate | Max drawdown | Peak to recovery | Closed positions |
|---|---:|---:|---:|---:|---:|
| Control | 13.66% | 46.75% | 26.95% | 496 sessions | 1,339 |
| Entry screen | 13.74% | 47.29% | 26.36% | 496 sessions | 1,309 |
| Control stressed | 11.22% | 45.15% | 29.66% | 546 sessions | 1,351 |
| Entry screen stressed | 11.14% | 45.05% | 29.17% | 546 sessions | 1,312 |

Simulated ₹10 lakh, January 2015 through 14 December 2026. Same daily weak-market retention, four allocations, 0.5% volume limit and Angel One delivery assumptions. Stress adds 25 bps round trip. Through 2025, including 2015, the trial returned 12.98% annually versus 12.89% for control.

| Carried portfolio CAGR | 2016–20 | 2021–25 | 2016–25 |
|---|---:|---:|---:|
| Control | 7.44% | 20.86% | 13.95% |
| Entry screen | 7.40% | 21.09% | 14.04% |
| Entry screen stressed | 4.69% | 18.12% | 11.21% |
| Parag Parikh Flexi Cap Direct | ≈15.83% | 20.75% | 18.25% |

The [fund factsheet](https://amc.ppfas.com/downloads/digital-factsheet/2025/december-2025/) reports the final five and ten years, with the earlier period inferred from rounded values. The simulated ten-year return trails Nifty 500 TRI at 14.76%. All annual factors reconcile to terminal values within one paisa. These retrospective windows share holdings and are not unseen validation.

Skip only a first funded issuer whose adjusted close exceeds the 20-session mean plus twice the population standard deviation, including that evening. Protect held names, pending sales and concurrent duplicate purchases across allocations. Do not redistribute released cash. Standard skipped 210 of 1,550 first reservations across 205 evenings. Stress skipped 223 of 1,565 across 215 evenings. These are planned quantities before fills. Later portfolios can diverge.

Use the [synchronized simulator and procedure](delivery_peak_budget_v1.md) with this runner and its imported valuation helper. Both controls matched the archived synchronized accounts. The historical inputs predate the later split corrections. No paper or live change.
