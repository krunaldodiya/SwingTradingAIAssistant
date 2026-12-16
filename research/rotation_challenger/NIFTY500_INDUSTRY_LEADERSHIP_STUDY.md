# Nifty 500 industry leadership experiment

16 December 2026 IST · 1 January 2015 to 14 December 2026 · ₹10 lakh initial NAV

## Fixed ranking change

The reference averages each eligible stock’s absolute momentum percentile and its industry percentile where the original ranker has enough peers. The candidate adds a measure of strength across other eligible names in the same industry. At the original review close, it counts how many of those peers are both above their 200-session average and positive on the existing slow-momentum measure. It takes 75% of the original stock score and 25% of that peer fraction. The stock itself is excluded from the peer numerator and denominator. Weak peers with otherwise valid, eligible rotation inputs remain in the denominator. Fewer than four other valid peers or a missing classification leaves the stock score unchanged. No threshold or weight was selected using the resulting returns.

Both accounts use the same entry eligibility, two-per-industry cap, breadth-dependent exposure, holding buffer, exits, prior-close sizing, rank-first cash reservations, next-open fills and action records. The reference has to match the saved rank-first account at every cost on CAGR, closed-instrument win rate, maximum drawdown, instrument entries, closed trips, turnover and fees. The common runner reconciles both daily and terminal NAV to the fill ledgers. Win rate counts profitable closed positions from flat to flat after modeled fees, aggregated by instrument across sleeves.

## Results

**Keep the frozen research reference.** Peer breadth reduced drawdown by 2.20–2.57 percentage points across the cost grid, but it also reduced net CAGR by 1.84–2.14 points and instrument win rate by 2.74–3.81 points at every cost. The independent one-point gates fail for both regressions. The candidate reaches the 15% fallback band at 25 and 35 bps and falls below it at 50 and 100 bps. It never reaches the 25% primary floor.

| Round-trip cost | Reference CAGR | Candidate CAGR | Reference win rate | Candidate win rate | Reference max drawdown | Candidate max drawdown |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 25 bps | 17.78% | 15.81% | 52.98% | 49.82% | 24.86% | 22.52% |
| 35 bps | 17.50% | 15.37% | 52.59% | 48.78% | 24.80% | 22.42% |
| 50 bps | 16.93% | 14.79% | 51.86% | 49.08% | 24.86% | 22.29% |
| 100 bps | 14.81% | 12.97% | 49.01% | 46.27% | 25.02% | 22.82% |

The ordered targets changed on 590 of 592 reviews. The target set changed on 512 reviews, comprising 211 rally, 167 sideways and 134 bear reviews. The candidate replaced 1,044 target slots in total. At 25 bps it opened 824 instrument positions versus 769, while mean invested exposure slipped from 61.97% to 61.27%. Total modeled fees fell from ₹272,337 to ₹252,082. The weaker return persisted despite lower fees.

At 25 bps the candidate improved mean bear-session return from 4.18 to 4.44 bps, while rally sessions fell from 10.66 to 10.21 bps and sideways sessions fell from 5.29 to 3.41 bps. The labels use prior-close cohort median 20-session return, with rally above +2%, bear below −2%, and sideways between. The comparison covers 1,193 rally, 823 bear and 944 sideways sessions.

At 25 bps the deepest drawdown recovered in 118 sessions from its trough versus 162 for the reference. The longest underwater period increased from 392 to 422 sessions, the worst rolling 252-session return worsened from −14.05% to −14.38%, and the share of positive rolling years fell from 78.85% to 75.93%. Calendar 2016 was the weakest year in both accounts, at −3.10% for the reference and −5.68% for the candidate.

## Evidence limits

The industry classification is a retained mapping with sparse independently dated labels, and the original cohort uses an October 2026 fallback on 92.75% of its selected slots. Both limitations affect the reference and the candidate. These are paired retrospective comparisons on the same panel. The same evidence cannot establish unbiased historical returns or validate deployment. Financing, spread and impact outside the modeled fees and the retained-price limitations are inherited from the frozen reference. [Membership audit](NIFTY500_MEMBERSHIP_EVIDENCE_AUDIT.md) · [Industry label audit](NIFTY500_INDUSTRY_COVERAGE_STUDY.md)

## Reproduce

```bash
PYTHONPATH=.:research/rotation_challenger .venv/bin/python research/rotation_challenger/portfolio_research.py --buffered-industry-leadership "$HOME/SwingTradingAIAssistantData"
PYTHONPATH=.:research/rotation_challenger .venv/bin/pytest -q --no-cov research/rotation_challenger tests/market_data/test_nse_bhavcopy.py
```

[Matched account results and review decisions](nifty500_buffered_industry_leadership.json)
