# Nifty 500 rank-first review duration

16 December 2026 IST · corrected lagged 2015–14 December 2026 · ₹10 lakh starting NAV

**Keep the 20-session schedule.** The 40-session cycle halved the number of reviews and cut turnover by about 43%, but it reduced win rates and pushed drawdown above 25% at both costs. The 20-session controls reproduced the saved corrected lagged rank-first accounts. All four accounts reconciled and had zero unpriced holding sessions.

| Round-trip cost | Net CAGR, 20 → 40 | Closed-instrument win rate, 20 → 40 | Max drawdown, 20 → 40 | Fees, 20 → 40 |
| ---: | ---: | ---: | ---: | ---: |
| 25 bps | 14.53% → 13.43% | 51.77% → 50.45% | 24.27% → 27.28% | ₹227,256 → ₹129,059 |
| 50 bps | 13.80% → 12.83% | 50.85% → 49.45% | 24.78% → 27.88% | ₹432,773 → ₹248,148 |

The schedule changes from 148 to 74 reviews per sleeve, keeping offsets 0, 5, 10 and 15. All buys checked against an actual next-session open after their own sleeve's scheduled review. Existing action locks, restrictions, gap exits, and membership and close-time selection rules were preserved.

| Completed episode, inclusive trading sessions | 20-session cycle median / p90 | 40-session cycle median / p90 |
| --- | ---: | ---: |
| Instrument across sleeves, at both costs | 36 / 111 | 56 / 136 |
| Pooled sleeve positions, at both costs | 21 / 101 | 41 / 121 |

The portfolio episode calculation nets simultaneous same-open buys and sells by instrument. No such mixed-side group occurred in these four accounts. The sleeve-level and portfolio ledgers reconcile to the same ending NAV. At 25 bps, instrument closures fell from 821 to 557 and fees fell 43.21%. On the common prior-close regime labels, sideways mean daily net return improved from 3.16 to 4.06 bps, while rally fell from 9.50 to 8.14 bps and bear fell from 4.17 to 3.56 bps. At 50 bps the CAGR decline is a practical tie, around 0.96 percentage points, while both accuracy and drawdown regress materially.

The lagged membership history remains exploratory. The result applies to cadence in this matched Nifty 500 study and keeps the existing exposure and portfolio rules. The archived Nifty 200 duration studies used a different cohort. [Derived matched accounts and episode audit](nifty500_rank_first_duration_study.json)

```bash
PYTHONPATH=.:research/rotation_challenger .venv/bin/python research/rotation_challenger/portfolio_research.py --nifty500-rank-first-duration "$HOME/SwingTradingAIAssistantData"
```
