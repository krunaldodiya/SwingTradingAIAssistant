# How long did an extra review actually retain a position?

## Protocol · 19 December 2026 IST

Reproduce both [retention accounts](delivery_winner_delay_v1.md) and record their modified orders before reading future observations. For each intervention compare the unchanged plan for that same book against the altered plan. Separately replay the independent daily control, whose holdings can differ. Never assume a canceled reservation was an executed buy. Check all balances, fills and changed dates. No order or outcome affects an earlier decision.

- Let the first opening after the decision be time 0. Measure the residual position after its planned partial sale. Count the first later open where the remaining position falls below the number of shares earmarked for retention and the first complete allocation exit. Stop at 20 sessions. An intervening increase cannot erase a prior reduction. Distinguish continuing positions from unobserved endpoints. Exclude security transitions and quantity adjustments from the affected duration counts. This measures position continuity, not tax lots.
- Check how often the removed candidate was bought at the next open in the independent control and how often the trial bought it later. Compare the same allocation and security. Measure cash flows at the open and over the next 20 sessions in both accounts. Observations can overlap. Never sum across events as portfolio profit.
- At the recorded quantities compare price-only performance over 4 and 20 sessions after the first open, giving each evening equal weight. Use the same complete basket at both horizons, positive quotes and volume, event exclusions, original incoming limit, and isolated participation limits. Exclude missing legs rather than scoring them as losses. Report sensitivity by historical half and excluding 2021. These are hypothetical fixed horizons. Actual portfolio returns and timing come from the separate account replay.

## Decision · 19 December 2026 IST

Keep the rejection. The [audited results](delivery_delay_analysis_v1.json) show that 100 of 149 retained positions exited the allocation 4 sessions later. Only 17 continued without a complete exit through session 20. The independent control purchased 141 of the 149 displaced candidates at the first open. The trial purchased 77 within the next 4 sessions and 105 within 20. Across 142 changed dates, average opening buy spend fell from ₹115,376 to ₹78,851. Buy spend over the subsequent 20 sessions increased from ₹425,350 to ₹432,627. These are overlapping allocation flows in portfolios with different histories.

| Decision dates and cost scenario | Complete evenings | Held minus displaced, 4 sessions (pp) | 20 sessions (pp) |
|---|---:|---:|---:|
| 2016–2020 standard | 63 | −1.08 | −1.55 |
| 2021–2025 standard | 53 | +0.46 | −1.03 |
| 2016–2025 standard | 116 | −0.38 | −1.31 |
| 2016–2025 excluding 2021 standard | 111 | −0.73 | −1.77 |
| 2016–2025 stressed | 114 | −0.50 | −1.00 |

Gross returns weight each name equally within each side and each evening equally across dates. Weighting names by opening value instead gave −1.29 points at 20 sessions over the standard decade. The stressed 20-session difference before rounding was −0.99695 points, inside tolerance. Both costs excluded 4 incomplete evenings over the full history. The 4-session comparison reversed between halves. The eligible retained positions underperformed over 20 sessions in both halves despite the broader earlier diagnostic. Actual portfolio outcomes include earlier exits, later purchases, and costs. The research has incomplete historical membership evidence.

## Verification

Run [capture](delivery_delay_history.py) with the same frozen capacity checkout and original repository argument as the retention trial, then [analysis](delivery_delay_analysis.py) against the private records and original control books in a fresh output location. All 6 references and both trial accounts reproduced. The analysis checks the balance and order fingerprints, reconstructs daily gains, and produced identical aggregate bytes on repetition. No deployment changes.
