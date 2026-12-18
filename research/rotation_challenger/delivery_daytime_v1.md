# Relative daytime strength within the daily shortlist

18 December 2026 · Nifty 500 · [Diagnostic receipts](delivery_daytime_v1.json) · [Runner](delivery_daytime.py) · [Loss study](delivery_loss_timing_v1.md)

The stronger half underperformed. Both groups had already passed the same momentum and industry screen. A weaker intraday path does not necessarily imply a falling stock. Overnight appreciation can coexist with intraday weakness.

| Standard-cost comparison | Matched evenings | Stronger net | Weaker net | Stronger loss ≥10% | Weaker loss ≥10% |
|---|---:|---:|---:|---:|---:|
| All | 2,876 | 0.92% | 1.60% | 17.48% | 13.86% |
| 2016–2020 | 1,216 | 0.43% | 1.04% | 16.09% | 12.69% |
| 2021–2025 | 1,218 | 1.11% | 2.09% | 19.29% | 14.90% |
| Weak market | 726 | 0.79% | 1.94% | 17.10% | 12.88% |
| Both sides within ±1% opening gap | 2,758 | 0.99% | 1.48% | 17.37% | 13.86% |
| Every shortlisted name scored | 2,042 | 0.78% | 1.36% | 17.74% | 13.98% |

Net outcomes are hypothetical 20-session price returns after charges. Overall win rates were 50.98% versus 51.98%. At an extra 25 bp, average net returns fell to 0.67% and 1.34%. The weaker half led in 17 of 21 staggered samples under each cost model. Dates within each sample are separated by at least 21 sessions. Samples overlap each other and are not independent replications.

## Method and boundaries

Use the native daily shortlist before portfolio-specific retention. Sum 60 log close/open ratios through the decision session on raw EQ bars with positive volume. Split valid scores in half, drop an odd middle name and skip ties across the split. Choose groups before checking outcomes. Use a separate ₹25,000 nominal budget per observation at the 3% maximum entry price, whole shares, next opening to the open 20 sessions later, standard delivery charges and the standalone 0.5% prior-volume cap. Apply the same future event and quote exclusions as the matched-funding diagnostic. The narrow-gap subset retains only observations within ±1% of the prior close on both sides. Give each matched evening equal weight. No financing, aggregate liquidity sharing, dividends, portfolio churn or risk-reduction claims are implied. Different missing-quote counts (168 versus 42) warrant caution.

The inverse direction was discovered retrospectively. Stock size, price, opening auction effects and overnight momentum can explain the result. No inference about the performance of buying weak stocks in general follows.

## Portfolio gate

Test a priority-only change among buy requests across all regimes (the funding audit found just 34 underfunded reviews in weak markets). Prefer lower trailing daytime strength within the same selected set, retaining original order on ties and reverting the entire review on missing history. Leave existing selection, sells, sizing, cash, price ceilings, custody and volume limits unchanged. Reproduce all control accounts. Compare both cost levels, full and complete-year results, recovery, fees and risk. No change to the scanner.
