# Rank-First Daily with a fresh cash start in 2021

17 December 2026 · Retrospective research · Five complete years · Zero genuinely unseen years

Both simulations began with ₹10 lakh and no holdings. The active allocation on 1 January 2021 was the third of four, as determined by the entire trading calendar starting in 2015. The separate delivery adapter now accepts that exact historical sequence when explicitly requested. The earlier saved chronology already used the correct sequence. The two flat-cost controls reproduced every recorded daily NAV and fill digest. The new comparison recalculates quantities and available cash using the modeled Angel One delivery tariff throughout, with a separate 25 basis point round-trip stress.

## Results through 31 December 2025

| Daily policy | Extra friction | Net CAGR | Win rate | Max drawdown | Fees and modeled friction | Ending equity |
|---|---:|---:|---:|---:|---:|---:|
| Original | None | 16.37% | 46.30% | 24.89% | ₹367,694 | ₹2,134,081 |
| Retain strong holdings in declines | None | 17.74% | 47.40% | 23.77% | ₹344,800 | ₹2,262,115 |
| Original | 25 bp | 13.66% | 45.48% | 26.72% | ₹539,390 | ₹1,896,903 |
| Retain strong holdings in declines | 25 bp | 15.51% | 46.09% | 25.95% | ₹516,082 | ₹2,055,988 |

Across 1,240 sessions the challenger improves growth, win rate and drawdown by more than a point at base costs. Only growth clears that margin under stress. The [Nifty 500 TRI comparison](nifty500_daily_delivery_attribution_v1.json) returned 16.88% annually for the five calendar years. Its gap to the challenger is under one point. This does not establish a material lead or outperformance of top funds.

The result depends on strong years. The challenger gained 52.36% in 2021 and 57.69% in 2023, with losses in 2022 and 2025. The same strategy starting in 2015 had lower annual growth and exceeded the risk ceiling in the [full replay](NIFTY500_DAILY_BEAR_HOLD_V1.md). Neither comparison applies the separate shared liquidity cap. Delayed sales, legacy identity issues in the V3 and V4 controls, limited historical membership and the short retrospective window still matter. No promotion.

## Recovery after the scoring window

All four accounts remained underwater at year-end 2025. In the separate extension through 14 December 2026, recovery from the April 2025 trough took 407 sessions for the challenger and 413 for the reference at base costs. The 123-session difference in peak-to-recovery time mainly reflects a later peak. Neither stressed account recovered by the cutoff. The extension is excluded from the table.

## Reproduction

From this branch, run [the isolated runner](delivery_chronology.py) with the original repository as the argument to `--original-repo` and the research module directory on the Python import path. Use a clean output directory with the retained aggregate result set aside. The three exchange index inputs are verified before use and temporary links are removed. Historical market data stays under the dedicated data root. [Verify annual totals](verify_delivery_chronology.py) against the [saved accounts](delivery_chronology_v1.json), including costs, coverage, annual compounding, win counts, trades and drawdown. [Tests](test_delivery_chronology.py) reject a reset phase, changed calendar, missing session and altered fee.
