# Swing setup research review · 19 December 2026

[NewTrading’s swing trading guide](https://www.newtrading.io/swing-trading-strategies/) discusses 7 approaches using chart examples. It provides no matched Nifty 500 portfolio comparison under our execution rules.

**Highest priority from this guide — compression before an upside break.** Section 5 suggests comparing price-band contraction and expansion, direction and volume. The [prior breakout study](delivery_turtle_entry_v1.md) required a 20-session high for every initial purchase, which cut CAGR from 13.66% to 8.69%. The [volume check](NIFTY500_VOLUME_SELECTION_CHECK.md) used signed turnover over a different horizon. Selective sizing measures portfolio risk. None isolates whether *prior stock-level compression* improves otherwise similar breakouts.

## Proposed diagnostic before any change

These are proposed research choices. Freeze the comparison before inspecting outcomes.

1. Within the original shortlist, label an upside break when the adjusted close exceeds the highest high of the preceding 20 sessions. Require consecutive verified prices, a stable identifier and consistent adjustments. Define compression using only data through the preceding session. Use the width of a 20-session Bollinger envelope (4 population standard deviations divided by its positive mean) in the lowest quarter of its previous 120 widths. Reject missing histories from the measured comparison and report counts. This is a simple band-width proxy, distinct from the full TTM setup.
2. Compare compressed versus ordinary breakouts on matched evenings, including counts of qualifying names, unfilled signals and missed winners. Separate new companies from additions. Keep volume outside the primary comparison. A second check can compare turnover against its preceding 20-session median within the same groups. Do not tune parameters based on these outcomes.
3. Use common next-open to 20-session-later opening returns after costs with corporate actions and liquidity checks. Give each evening equal weight. Report sample coverage, overlap sensitivity, both 5-year periods, outcomes without 2021, adverse moves and win/loss sizes. Keep partial 2026 separate. If too few evenings qualify, record insufficient evidence.
4. If the effect persists, test a preference among qualified names with ordinary selection as fallback. Preserve daily reviews, existing exits, sizing, exposure limits and the control portfolio. Require full-portfolio results at both cost levels before adoption. Keep the 25% drawdown ceiling and 1-point comparison tolerance.

## Other ideas

Momentum already drives selection. The [rebound test](delivery_rebound_v1.md) examined one pullback setup, without establishing an advantage. Range support and RSI divergence need levels identifiable before entry, without hindsight-selected turning points. Event anticipation requires dated announcements and proof of when they became available. Neither Fibonacci levels nor the guide’s chart examples justify changing any rule. No implementation or trade follows from this review.
