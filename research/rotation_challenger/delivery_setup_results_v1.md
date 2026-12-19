# Quiet periods before breakouts and peer strength · 19 December 2026

**Keep the existing shortlist.** The [breakout hypothesis](newtrading_swing_review.md) reversed direction between periods. The turnover check was too sparse. The [industry hypothesis](swing_series_research.md) still needs dated industry labels. None justifies a portfolio change.

## Matched evenings, 2016–2025

Net returns from the next open to the open 20 sessions later. Each evening gets equal weight. Gaps are preferred minus comparison in percentage points at standard costs. Period splits require both endpoints inside the period.

| Preferred vs comparison | Evenings | Preferred | Comparison | Gap | 2016–20 | 2021–25 | Excluding 2021 |
|---|---:|---:|---:|---:|---:|---:|---:|
| Compressed vs ordinary breakout | 147 | 1.99% | 1.37% | +0.62 | −0.98 | +3.15 | +0.32 |
| Above vs at or below median turnover within compressed breakouts | 2 | 5.53% | −0.06% | +5.59 | −1.94 | +13.11 | +5.59 |
| Leading industry proxy vs remaining classified stocks | 1,316 | 0.95% | 1.04% | −0.10 | +0.59 | −0.82 | +0.03 |

The compressed group won 53.57% vs 53.17%. Winners averaged +10.92% vs +9.53%, losers −8.32% vs −7.90%, and average worst moves from the entry open were −8.49% vs −8.75%. The median evening gap was −1.88 points. Only 10 of 21 non-overlapping start offsets favored compression. These offsets share observations across horizons and are not independent trials. A strict filter would have excluded 108 winning appearances among 206 ordinary breakouts in the paired sample.

Only 6 evenings matched new companies against new companies. For holdings already in the portfolio, compression led by 0.17 points on 128 evenings and trailed by 0.09 without 2021. At +25 bp the overall compression gap remained +0.62 points. Industry leadership won more often (51.62% vs 50.16%) but had smaller winners and larger losses. The new-company industry gap changed from +0.69 points to +1.91 at higher costs on different samples (143 vs 151 evenings). Holdings depend on the simulated account at that cost level.

## Coverage and limits

- Of 24,548 appearances over 2,457 evenings, 449 were compressed breaks, 1,119 other breaks, 22,703 ordinary days and 277 unclassified. The previous 20-session band width had to be among the lowest 25% against 120 earlier widths. The decision close had to exceed the prior 20 highs. Turnover uses closing price times volume against its prior 20-session median.
- 422 compressed and 1,027 other breaks were measurable before matching. The comparison excluded 113 evenings with an incomplete in-scope observation, then required both groups. New and held samples are independently matched. Unknown ownership stays outside those splits. A signal can recur. These hypothetical ₹25,000 trades have a 3% opening cap, event and volume checks, with no competing orders. They do not establish account returns or actual fills.
- The retrospective industry proxy requires at least 4 other measurable peers. Their average returns must beat the remaining ranked universe excluding the candidate at 5, 20 and 60 sessions. Static industry labels and incomplete membership history preclude walk-forward conclusions. 10,396 appearances lacked this comparison. No inference about losing-month holdings follows.
- The [panel receipt](delivery_setup_panel_v1.json) covers 29,588 appearances including 2015 and partial 2026. The [report](delivery_setup_results.py) checks each of 2,960 decision-date shortlist sets at both cost levels against the [corrected plans](delivery_amended_audit_v1.md). Only the date is compared at the terminal close. [Aggregate results](delivery_setup_results_v1.json) separate partial 2026, unmeasured reasons, ownership and offsets. Run delivery_setup_panel in the capacity checkout then delivery_setup_results in the original research checkout with the private captures and fresh output paths.
