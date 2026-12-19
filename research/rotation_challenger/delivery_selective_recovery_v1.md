# Selective sizing and time below peak

## Protocol · 19 December 2026 IST

Compare the [selective sizing experiment](delivery_sideways_exposure_v1.md) with its daily control at standard costs and +25 bps. Match every balance and fill, check the highest recorded drawdown and dates, and reconstruct realized plus marked gains. Keep simulated portfolios intact across years. This is retrospective diagnosis on previously examined accounts. It cannot establish independent walk-forward performance.

- A decline starts at the last high before a lower close and ends at the first close at or above that high. Retain unfinished declines and show their observed duration separately. Report every episode reaching 10%, full-series peak dates and trough dates, and time below peak. A decline ending exactly at its prior peak counts as recovered.
- Compare on identical dates. Count sessions at least 10%, 20% and 25% below each account's own high, average depth including high-water closes, and root mean square depth. Carry prior highs into both 5-year slices. Exclude the entire interval spanning both maximum declines as a sensitivity check, without resetting either high-water mark.
- For the distinct peak dates of both maximum declines measure returns to the common trough and through recovery for each portfolio from the same starting date. Also compare every complete trailing 252-session window within 2016–2025 using its preceding close as starting value. Compare compounded returns, maximum loss from a peak inside the window and how often both metrics improve by at least 1 percentage point. Overlapping windows are descriptive. Report complete calendar years separately. No new trading rule or promotion.

## Findings

[Aggregate record](delivery_selective_recovery_v1.json) · [Private capture runner](delivery_selective_history.py) · [Independent calculation](delivery_selective_recovery.py)

| All 2,961 closes | Daily | Selective | Daily +25 bps | Selective +25 bps |
|---|---:|---:|---:|---:|
| Average depth | 10.20% | 10.00% | 11.57% | 11.37% |
| Sessions down ≥10% | 1,451 | 1,436 | 1,685 | 1,601 |
| Sessions down ≥20% | 209 | 187 | 384 | 389 |
| Sessions down ≥25% | 10 | 4 | 29 | 21 |
| Sessions down ≥20% outside main episode | 150 | 130 | 291 | 216 |

The baseline peaked on 7 September 2018, selective sizing on 23 January 2018. Both bottomed on 23 March 2020 and recovered on 14 September 2020 at standard costs. The 155 additional sessions from peak to recovery are entirely explained by the earlier high. With higher costs selective sizing recovered 1 session sooner from the trough. Both experienced the same 26.04% standard-cost decline from the August 2015 peak. The later 2024 decline ended in July 2026 for selective sizing and November 2026 for the baseline at standard costs. Under stress only selective sizing regained its 2024 high by the cutoff.

Across 2,227 overlapping 252-session intervals selective sizing earned more in 1,388, suffered a smaller maximum decline in 909 and improved both by at least 1 point in 380. Both deteriorated by at least 1 point in 270. At +25 bps these counts were 1,514, 792, 379 and 223. Average window drawdown worsened by 0.27 and 0.24 points respectively. The worst full-period loss improved but the effect is uneven. Keep selective sizing as the research lead and retain the daily control. Neither qualifies for deployment. Investigate the shared 2015 decline separately from later exposure choices.

Run the capture module with the original repository and frozen capacity checkout as in the selective sizing study. Run the independent calculation with that private evidence in the dedicated root and a fresh report destination. All 6 controls matched. Both selective records matched their earlier accounts. The aggregate reproduced byte for byte.
