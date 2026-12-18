# Where did the ten-year fund gap come from?

18 December 2026 · Rank-First Daily · continuous Nifty 500 paper simulation with weak-market retention, shared 0.5% liquidity cap and modeled Angel One delivery costs

| INR lump-sum annualized return | 2016–2020 | 2021–2025 | 2016–2025 |
|---|---:|---:|---:|
| Daily simulation | 7.44% | 20.86% | 13.95% |
| Daily simulation, extra 25 bp | 4.93% | 18.46% | 11.49% |
| Parag Parikh Flexi Cap Direct | ≈15.83% | 20.75% | 18.25% |
| Nifty 500 TRI | ≈12.72% | 16.87% | 14.76% |
| Nippon India Small Cap Direct | — | 28.18% | — |
| Nifty Smallcap 250 TRI | — | 23.30% | — |

**Interpretation.** The simulated second half tied Parag Parikh under the one-point rule. That advantage disappeared with higher costs. The earlier five years explain the persistent decade deficit. The later five-year simulation starts with existing positions. A fresh 2021 cash start asks a different question. None of these comparisons constitutes unseen validation.

**Reproduction.** Use the capped bear_hold records in delivery-capacity-v2 checkpoint c7821140, research/rotation_challenger/delivery_bear_hold_capacity_v2.json. At December 31 of 2015, 2020 and 2025 the standard-cost NAVs were ₹1,027,736.29, ₹1,471,669.75 and ₹3,794,917.93. Stressed values were ₹1,009,172.98, ₹1,283,615.39 and ₹2,994,452.96. Divide ending by starting wealth and take the fifth or tenth root less one. Fund NAVs already include fund expenses. Comparisons exclude personal taxes and investor exit loads. The simulation uses historical prices and modeled charges, with incomplete dividend and historical universe evidence.

[Parag Parikh December 2025 factsheet](https://amc.ppfas.com/downloads/digital-factsheet/2025/december-2025/) reports the last five and ten years. Infer the earlier five years from rounded terminal wealth ratios for the same end date, 53547/25685 for Direct and 39677/21808 for the index. These are approximate. The reported 12.84% turnover excluding equity arbitrage is a snapshot. It cannot be compared directly with our cumulative gross order value.

[Nippon India Small Cap December 2025 product note](https://mf.nipponindiaim.com/FundsAndPerformance/ProductNotes/NipponIndia-Small-Cap-Fund-Dec-2025.pdf) shows 69% small-cap exposure at that date and a very high risk rating. Of the 11.31 percentage point annualized difference from the Nifty 500, 6.43 points separate the two benchmarks and 4.88 separate the fund from its benchmark. These are arithmetic spreads, not causal attribution. The managers describe growth, valuation and diversification. A single portfolio snapshot cannot reconstruct five years of holdings.

## Research decisions

1. Retain the matched decade, both five-year periods, stress results and drawdown ceiling. Check the earlier deficit separately for cash drag, churn, industry weights and stock returns before adding new signals.
2. Test quality within industry and size groups only where dated evidence permits. [Nifty500 Multicap Momentum Quality 50](https://www.niftyindices.com/indices/equity/strategy-indices/nifty500-multicap-momentum-quality50) combines momentum with profitability, leverage and EPS growth variability. Our three-year ROE stability proxy differs. [Earlier ROE tests](NIFTY500_FILING_RECOVERY_STUDY.md) lowered growth across all eight runs. Preserve missing values and require the PRD coverage gate. Do not backfill current financial statements into earlier decisions.
3. Keep the separate exposure-lag study. Faster risk cuts need a real portfolio replay including sales, recovery and re-entry fees before adoption. A strong short window does not offset failure of the full-period risk gate.

The funds are retrospective examples, not a preselected universe of winners. [SPIVA India year-end 2025](https://www.spglobal.com/spdji/en/spiva/article/spiva-india-year-end-2025/) supplies category context. [REA](https://github.com/morluto/rea) is for software analysis. Published fund disclosures support hypotheses but do not identify proprietary execution logic.
