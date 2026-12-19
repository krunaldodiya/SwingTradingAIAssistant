# Does weakening rank warn of losses in shortlisted holdings?

## Protocol · 19 December 2026 IST

Use the corrected [shortlists and ownership panel](delivery_setup_results_v1.md) and [dated ranking evidence](delivery_amended_audit_v1.md). Freeze these choices before inspecting returns. Retrospective research only.

- Primary population is companies already held at the decision close across the Selective Sizing account. Compare stocks improving against stocks slipping over 20 sessions. Use only unambiguous security identifiers with unchanged symbols at both endpoints. Rank both endpoints on exactly their common set. Exclude ties, missing identity, unknown issuer or absent prior rank. Pool changes alone cannot move the measured ranks. Signal uses no future inputs.
- Use matched evenings with both groups and complete in-scope outcomes. Equal weight per evening and per observation within each side. Reuse the next-open to 20-session-later open labels including cost, limit and action exclusions. Show hypothetical net returns, win rates, average winners and losers, worst intratrade moves, sample sizes, 21 offsets and 2016–20, 2021–25, excluding 2021 and partial 2026 separately. Show by decision year within the decade. These overlapping observations do not estimate portfolio returns.
- To test weakness visible in advance, separate dates where the independent Daily reference closed below its previous year-end NAV from other dates. Never use the final outcome of the current year to select a decision. Compare separately at both costs. Check current-rank confounding by requiring same-evening pairs inside bands 1–5, 6–10 and 11+ of the full current ranking. Average matched band gaps within each evening. Report new-company comparisons separately.
- Require a mean return advantage of at least 1 percentage point at both costs with the same direction in both halves, without 2021 and after band matching, and check win rate and downside before pursuing a separate portfolio test. No automatic selling or reweighting. Historical point-in-time membership and actual execution remain unproven.

## Results · 19 December 2026 IST

The tie exclusion refers to unchanged positions in the common set. The archived ordering already resolves equal scores. This test does not distinguish raw score ties.

**Keep the current rules.** On 1,876 matched evenings, improving holdings returned 1.14% and slipping holdings returned 0.43%. The 0.71-point advantage fell to 0.35 when comparing stocks inside similar current ranks. It was positive in 17 of 21 start offsets, but below the 1-point hurdle at both costs. The signal was particularly weak when the independent Daily reference was below its previous year-end value.

| Held companies | Matched evenings | Net gap in points | Same-band evenings | Same-band gap | Win rate, improving vs slipping |
|---|---:|---:|---:|---:|---:|
| 2016–25 | 1,876 | +0.71 | 1,745 | +0.35 | 52.14% vs 50.14% |
| 2016–20 | 1,017 | +0.58 | 936 | +0.26 | 53.73% vs 51.99% |
| 2021–25 | 841 | +0.88 | 791 | +0.44 | 49.99% vs 47.91% |
| Excluding 2021 | 1,727 | +0.52 | 1,611 | +0.19 | 50.42% vs 49.42% |
| Below previous year-end | 739 | +0.01 | 676 | −0.50 | 53.13% vs 54.24% |
| At or above previous year-end | 1,137 | +1.16 | 1,069 | +0.89 | 51.50% vs 47.48% |
| +25 bp, 2016–25 | 1,873 | +0.72 | 1,737 | +0.38 | 51.52% vs 49.11% |
| +25 bp, below previous year-end | 804 | +0.09 | 738 | −0.44 | 52.47% vs 53.68% |

- Standard costs, held companies. Average winning returns were +10.00% vs +9.44%, losing returns −8.50% vs −8.63%, and average worst moves from the entry open −9.01% vs −9.05%. An exit based on slippage in rank would also affect 1,942 winning appearances. The gap was negative in 2024 and 2025. The offsets overlap one another and cannot be counted as independent trials.
- Exclusions within the 2016–25 holding sample include 3,577 unchanged ranks, 2,273 unavailable comparisons and 367 evenings with incomplete outcomes. The paired sample contains 7,666 improving and 4,012 slipping appearances. The 5-year splits exclude straddling horizons. The decision-year breakdown includes year-crossing horizons within the decade.
- New means absent from the account at this close. Only 116 evenings paired new companies at standard cost. Their mean returns were −0.53% vs −0.94%, with the advantage reversing across the 5-year periods. Cost changes can change existing ownership and reference NAV, hence the matched samples.
- The sample tests hypothetical separate purchases, including repeat appearances. These are neither realized trades nor forecasts of portfolio drawdown. Check the actual allocation decisions before drawing conclusions about which additions were funded. The independent reference can differ from Selective Sizing.

[Analysis](delivery_rank_movement.py) · [Aggregate results including yearly and partial 2026 figures](delivery_rank_movement_v1.json) · [Tests](test_delivery_rank_movement.py). Run delivery_rank_movement in the research environment with the private corrected plan and outcome captures present and a fresh output path.
