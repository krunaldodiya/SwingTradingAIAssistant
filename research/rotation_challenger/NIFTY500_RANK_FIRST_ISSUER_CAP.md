# Rank-first 5% issuer cap · Nifty 500

17 December 2026 IST · ₹10 lakh · 1 January 2015–14 December 2026 · 2,961 exchange sessions

The predeclared rule clips new buy reservations to 5% of closing portfolio NAV per issuer. It uses the corrected industry-ranked Buffered Breadth Rank-first account with four sleeves and 25/50 bps round-trip costs. Existing ranks, phases, exits, 3% next-open price limits and whole-share constraints apply. [Research PRD](../../docs/prd/2026-12-15-long-horizon-swing-research-prd.md) · [Drawdown evidence behind the hypothesis](NIFTY500_RANK_FIRST_DRAWDOWN_ATTRIBUTION.md)

## What the cap measures

At each scheduled decision close, sum the issuer's marked shares across all sleeves and any other outstanding buy reservations at their limit prices. Apply booked share-unit changes and effective custody transitions before measuring holdings. A verified BE close can mark an existing holding. An unverified held mark blocks new reservations. Measure the new reservation at its original limit and keep its rank priority. Release the unused cash without expanding later orders. The ledger credits sales after execution and keeps the existing exit path. Mark-to-market drift can raise a holding above 5% without forcing a sale.

The fill audit requires each buy to consume one unique prior-close reservation at the next observed EQ open. Amount, sleeve and issuer must match the reservation, and the open must be within its original limit. Recorded fills retain the baseline's corporate-action safeguards. Identity aggregation follows the retained verified custody chain, and the universe still inherits historical roster and industry evidence gaps.

## Matched results

**Keep the uncapped research reference.** The fixed cap lowered maximum drawdown by 4.87 and 5.30 percentage points, respectively. It cost 2.19 and 1.80 points of net CAGR. Both losses exceed the one-point materiality threshold and the previously specified roughly one-point return sacrifice for this scale of risk reduction. The cap clears the hard 25% drawdown limit at both costs, while both net CAGRs sit below the 15% fallback floor. [Matched accounts, episodes and reservation audit](nifty500_rank_first_issuer_cap_2026-12-17.json)

| Cost | Metric | Uncapped | 5% cap |
|---|---|---:|---:|
| 25 bps | Net CAGR | 14.15% | 11.97% |
| 25 bps | Closed-instrument win rate | 52.62% | 53.64% |
| 25 bps | Max drawdown | 24.54% | 19.67% |
| 25 bps | Average invested / cash | 62.18% / 37.89% | 50.20% / 49.86% |
| 25 bps | Gross turnover / fees | ₹19.03Cr / ₹2.38L | ₹13.66Cr / ₹1.71L |
| 25 bps | New / closed instrument positions | 815 / 802 | 849 / 837 |
| 50 bps | Net CAGR | 13.12% | 11.32% |
| 50 bps | Closed-instrument win rate | 51.98% | 52.86% |
| 50 bps | Max drawdown | 25.22% | 19.91% |
| 50 bps | Average invested / cash | 62.21% / 37.94% | 50.17% / 49.95% |
| 50 bps | Gross turnover / fees | ₹17.82Cr / ₹4.45L | ₹13.11Cr / ₹3.28L |
| 50 bps | New / closed instrument positions | 821 / 808 | 852 / 840 |

The uncapped controls reproduced ending NAV and the frozen headline metrics at both costs. All four accounts reconciled with zero held-unpriced sessions and zero flagged unresolved held actions. Win rate improved by 1.03 pp at 25 bps and 0.88 pp at 50 bps. The latter is a practical tie. Lower exposure came with higher counts of distinct flat-to-long instrument positions.

### Recovery and lost upside

The uncapped worst drawdown ran from 15 July 2024 to 3 March 2025 at both costs and recovered in 478 and 491 sessions from the peak. With the cap, the worst trough shifted to 23 March 2020. The 25 bps account took 135 sessions to recover from its 7 February 2020 peak. The 50 bps account took 489 sessions from its 7 September 2018 peak. The worst rolling 252-session returns improved from −15.65% to −13.26% and from −16.69% to −13.53%, respectively.

Using the five deepest uncapped episodes at each cost as common date windows, the cap reduced the decline and gained less over the ensuing rebound in every comparison. The largest lost rebound was from the 3 March 2025 trough to the reference recovery. At 25 bps the rebound went from 33.08% to 26.83%, and at 50 bps it went from 33.98% to 25.87%. The largest calendar-year shortfall was 2023, when returns fell from 36.64% to 24.65% and from 35.34% to 23.95%. The annual evidence marks 2026 through 14 December.

| Prior-close regime | Sessions | Mean net bps/session, 25 bps uncapped → capped | 50 bps uncapped → capped |
|---|---:|---:|---:|
| Bear | 864 | 2.24 → 2.62 | 1.89 → 2.33 |
| Sideways | 953 | 5.39 → 4.23 | 5.05 → 4.09 |
| Rally | 1,144 | 9.03 → 7.16 | 8.62 → 6.90 |

### Orders affected and verification

The cap resized or cancelled 1,735 and 1,731 reservations across 475 and 470 review closes, respectively. Full cancellations accounted for 894 and 890 of those orders. The removed bid notional at original limits totaled ₹4.53Cr and ₹4.32Cr across the study. This sums intended orders over time. At 25/50 bps, 2,811/2,821 unique reservations matched exactly the actual buy-fill counts. No review used an unverifiable held mark.

All 606 selected regression tests passed. The focused checks covered split units, effective issuer aliases, holdings across sleeves, pending buys, missing marks, price gaps, preserved exit timing and duplicate consumption of a reservation.

## Reproduce

```sh
PYTHONHASHSEED=0 PYTHONPATH=.:research/rotation_challenger .venv/bin/python \
  research/rotation_challenger/portfolio_research.py --nifty500-rank-first-issuer-cap \
  "$HOME/SwingTradingAIAssistantData"
```

Use the exact runner in an isolated copy of the derived research directory when reproducing after a source change. Restore the archived bytes as `portfolio_research.py`. The run reads retained market evidence from the established data root. [Exact runner, gzip](portfolio_research.rank_first_issuer_cap_2026-12-17.py.gz)

## Complete-year sensitivity

Using only 2015–2025, the geometric mean of the eleven annual net returns fell from 13.52% to 11.46% at 25 bps and from 12.49% to 10.83% at 50 bps. The cap helped in 2016 and 2022 by more than one point at both costs. Its smaller 2024 gain was a practical tie. In 2023 alone the base-cost annual return fell from 36.64% to 24.65%.

To check whether one year explained the entire result, omit each complete calendar year in turn from the retained annual return series for both arms. Take the tenth root of the product of the ten remaining growth factors, subtract one and compare the two rates. At base costs the cap trailed by 1.22–2.60 percentage points in every omission. At doubled costs it trailed by 0.83–2.17 points. Omitting 2023 gave the smallest gap in both cases. This is a sensitivity calculation on existing portfolio paths. Later years retain the effects of past holdings, and the omitted years are not independent validation sets.
