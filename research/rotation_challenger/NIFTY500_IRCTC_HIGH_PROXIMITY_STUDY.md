# IRCTC successor repair and high-proximity rank trial

16 December 2026 IST · Nifty 500 · 1 January 2015 to 14 December 2026 · ₹10 lakh starting NAV

## IRCTC ownership and matched replay

The NSE circular specifies a five-for-one split on the 28 October 2021 ex-date with a 29 October record date. The three digest-verified NSE Bhavcopies show the predecessor EQ ISIN through the ex-date and the successor EQ ISIN on 29 October. The on-disk actions schedule already applies the factor to the predecessor, so the close-time transfer on 29 October moves the existing post-split shares and their lot economics. Both codes are execution-locked over those two sessions. The new code enters the account through custody and still requires its own ranked eligibility and regular execution checks for new orders. [NSE split circular](https://archives.nseindia.com/content/circulars/FAOP49906.pdf)

| NSE session | Raw EQ ISIN | Raw close | Action |
| --- | --- | ---: | --- |
| 27 October 2021 | INE335Y01012 | ₹4,130.15 | Pre-split units |
| 28 October 2021 | INE335Y01012 | ₹913.50 | Book the existing five-for-one split once |
| 29 October 2021 | INE335Y01020 | ₹845.70 | Carry holdings into the successor at the real close |

At 25 bps, two sleeves held 8 and 9 predecessor shares across the split. The corrected ledger sells the resulting 40 and 45 shares at ordinary next-open executions on 25 November and 10 November, at ₹863 and ₹856 respectively. No trades print on either action date for those IDs. The 1,271 unpriced instrument-sessions drop to zero at both costs. The seven other matched profiles retain their exact CAGR, win rate, drawdown, entry and closed-position counts, turnover and fees.

| Fast cost | Net CAGR before → after | Win rate before → after | Max drawdown before → after | Ending NAV gain |
| ---: | ---: | ---: | ---: | ---: |
| 25 bps | 12.30% → 12.85% | 45.81% → 45.81% | 40.27% → 40.27% | ₹242,012 |
| 50 bps | 11.23% → 11.66% | 44.71% → 44.47% | 42.92% → 42.92% | ₹169,809 |

Fast now has an accountable on-panel result. It moves above unbuffered Breadth by CAGR at both costs, with practical ties under the one-point rule. Industry rank-first still has the highest CAGR and closed-position win rate on the corrected lagged panel. Fast's drawdown exceeds 25% at both costs. [Corrected eight-profile matrix and raw successor trades](nifty500_irctc_corrected_profile_matrix.json)

## Fixed high-proximity ranking

For an already-eligible stock, divide its adjusted close 20 sessions before the review by its highest adjusted close over the 252 consecutive verified exchange sessions ending at that same date. Rank that ratio cross-sectionally among already-eligible names with complete windows. Blend 75% of the percentile of the existing industry score with 25% of the proximity percentile. With a missing or gapped window, the stock keeps its original percentile. The current close and the intervening 20 closes never enter the proximity component. The same rank-first cash reservation, exposure, holdings buffer, action accounting and next-open fills apply. Corrected lagged membership is the primary history and frozen membership the secondary history.

## Rank trial outcome

**Reject the fixed high-proximity blend.** It materially reduced net CAGR and closed-instrument win rate and increased maximum drawdown in all four matched comparisons. It breached the 25% drawdown ceiling at both costs in both histories. The selected universe and underlying eligibility rules were unchanged, and neither the reference nor the candidate had unpriced holdings.

| Membership | Round-trip cost | CAGR before → after | Win rate before → after | Max drawdown before → after | New positions before → after |
| --- | ---: | ---: | ---: | ---: | ---: |
| Corrected lagged | 25 bps | 14.53% → 12.67% | 51.77% → 50.09% | 24.27% → 26.89% | 835 → 1175 |
| Corrected lagged | 50 bps | 13.80% → 11.47% | 50.85% → 49.79% | 24.78% → 27.83% | 834 → 1179 |
| Frozen original | 25 bps | 17.78% → 14.77% | 52.98% → 51.47% | 24.86% → 26.30% | 769 → 1106 |
| Frozen original | 50 bps | 16.93% → 13.67% | 51.86% → 50.00% | 24.86% → 27.47% | 766 → 1107 |

The proximity input is available for 63,782 of 64,563 eligible stock-reviews on corrected lagged membership and 59,353 of 60,086 on frozen membership. The blend changes target composition on 552 of 592 reviews on the corrected history and 530 on the original history. At 25 bps, corrected-history fees rose from ₹227,256 to ₹242,883 as new positions rose from 835 to 1,175. On frozen membership, fees rose from ₹272,337 to ₹274,892 and new positions from 769 to 1,106. The saved account results include full costs, review lists, annual and market-regime attribution.

At 25 bps on corrected lagged membership, the compounded sideways-session return rose from 27.90% to 37.53%, while rally fell from 194.66% to 132.03% and bear from 34.34% to 30.39%. On frozen membership, sideways fell from 55.77% to 47.18%, rally from 237.99% to 181.38%, and bear from 34.35% to 25.27%. These disjoint session subsets describe matched attribution. The corrected-history sideways improvement did not repeat on the frozen history.

Both studies inherit the exploratory nature of the incomplete membership archive and the retained industry mapping. Neither result provides grounds for promotion.

## Reproduce

```bash
PYTHONPATH=.:research/rotation_challenger .venv/bin/python research/rotation_challenger/portfolio_research.py --nifty500-irctc-and-high-proximity "$HOME/SwingTradingAIAssistantData"
PYTHONPATH=.:research/rotation_challenger .venv/bin/pytest -q --no-cov research/rotation_challenger tests/market_data/test_nse_bhavcopy.py
```

[High-proximity account and review evidence](nifty500_high_proximity_study.json)
