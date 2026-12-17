# Daily-only Rank-first review and retention test

Policy frozen 17 December 2026 IST before replay. Evaluate the full corrected Nifty 500 window from 1 January 2015 to 14 December 2026 with ₹10 lakh, four sleeves starting with equal capital, and 25 and 50 bps round-trip costs. On each trading close review exactly one sleeve in the repeated order 0, 5, 10, 15, exhausting all four in four sessions. Keep the native ranking, exposure, reserved cash, buffered targets, whole shares, next-open limits, custody and hard exits. The close makes a review decision each session. The engine can reserve zero buys and any existing opening veto can prevent execution.

Compare daily native selection with one retention variant. At the same close, select first from already-held names still eligible and among the first 20 in the full native ranking. Order those incumbents by current rank and apply the native two-per-industry and ten-stock limits. Then fill open slots from the current native top-ten shortlist, keeping the same limits and fixed per-slot weight. A name outside those two lists cannot enter through this variant. Honor the existing hard exits. Reproduce the five-session Rank-first historical control on the same grid and replay the existing V3 and V4 controls. Keep provisional control results separate where identity, marks, or held corporate actions fail accounting admission. No production activation.

Measure net CAGR, closed-instrument win rate, drawdown and recovery, exposure, fees, turnover, and unique dates with at least one executed buy in each calendar month. A buy date counts once across all sleeves, including adds. A zero-buy session can still contain a review, a reservation, or a sale.

## Results

Both daily variants operated on all 2,961 review closes, and both exceeded 25% maximum drawdown at each cost. Retention reduced turnover and fees versus plain daily ranking and raised net CAGR by 0.75 points at 25 bps and 1.45 points at 50 bps. It also lowered closed-instrument win rate by 2.51 and 2.95 points. The daily variants remain research comparisons. [Matched accounts and monthly buy dates](nifty500_rank_first_daily_only_2026-12-17_v1.json)

| Cost | Account | Net CAGR | Instrument win | Max drawdown | Peak to recovery | Mean exposure | New instrument entries | Gross turnover | Fees |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 25 bps | Five-session control | 14.15% | 52.62% | 24.54% | 478 sessions | 62.18% | 815 | ₹19.03Cr | ₹2.38L |
| 25 bps | Daily | 13.44% | 49.48% | 28.70% | 496 sessions | 69.82% | 1,841 | ₹49.40Cr | ₹6.17L |
| 25 bps | Daily + top-20 retention | 14.19% | 46.97% | 28.14% | 591 sessions | 73.54% | 969 | ₹33.50Cr | ₹4.19L |
| 25 bps | V3 diagnostic | 7.52% | 38.00% | 38.90% | 1423 sessions | 67.66% | 865 | ₹27.43Cr | ₹3.43L |
| 25 bps | V4 diagnostic | 6.96% | 38.78% | 33.92% | 1419 sessions | 59.95% | 760 | ₹25.65Cr | ₹3.21L |
| 50 bps | Five-session control | 13.12% | 51.98% | 25.22% | 491 sessions | 62.21% | 821 | ₹17.82Cr | ₹4.45L |
| 50 bps | Daily | 10.86% | 47.32% | 31.37% | 545 sessions | 69.79% | 1,838 | ₹41.35Cr | ₹10.34L |
| 50 bps | Daily + top-20 retention | 12.31% | 44.36% | 28.56% | 583 sessions | 73.37% | 968 | ₹29.33Cr | ₹7.33L |
| 50 bps | V3 diagnostic | 5.14% | 37.94% | 42.59% | 1480 sessions | 67.81% | 861 | ₹23.34Cr | ₹5.84L |
| 50 bps | V4 diagnostic | 5.08% | 38.28% | 38.26% | 1440 sessions | 60.14% | 761 | ₹22.96Cr | ₹5.74L |

All accounts reconciled. The six Rank-first accounts had no unpriced held sessions or flagged unresolved held events. The four V3 and V4 accounts remain unranked because each held the same unresolved 6 June 2022 Varun Beverages bonus entitlement, `INE200M01013`. Their statistics above are provisional diagnostics. [Existing entitlement evidence](NIFTY500_FIXED_CHRONOLOGY.md#2022-varun-beverages-evidence)

## Buy frequency and review coverage

| Cost | Account | Unique buy dates | Zero-buy sessions | Median buy dates per complete month | Range per complete month | Complete months with no buys |
|---|---|---:|---:|---:|---:|---:|
| 25 bps | Five-session control | 592 | 2,369 | 4 | 3–5 | 0 |
| 25 bps | Daily | 2,860 | 101 | 20 | 13–23 | 0 |
| 25 bps | Daily + top-20 retention | 2,366 | 595 | 17 | 2–22 | 0 |
| 25 bps | V3 diagnostic | 547 | 2,414 | 4 | 0–13 | 20 |
| 25 bps | V4 diagnostic | 462 | 2,499 | 3 | 0–13 | 37 |
| 50 bps | Five-session control | 592 | 2,369 | 4 | 3–5 | 0 |
| 50 bps | Daily | 2,861 | 100 | 20 | 13–23 | 0 |
| 50 bps | Daily + top-20 retention | 2,365 | 596 | 17 | 2–22 | 0 |
| 50 bps | V3 diagnostic | 541 | 2,420 | 4 | 0–13 | 20 |
| 50 bps | V4 diagnostic | 460 | 2,501 | 3 | 0–13 | 37 |

The audit counted 741 reviews for sleeve 0 and 740 each for sleeves 5, 10 and 15 at both costs in both daily variants. Every executed buy matched its own sleeve's prior-close reservation and opening limit. Plain daily recorded 100–101 sessions with zero buys, while retention recorded 595–596. A zero-buy session still received its scheduled sleeve review. December 2026 is excluded from complete-month summary statistics. Its ten observed sessions had two buy dates in the five-session control, ten in plain daily and six with retention.

Retention changed the shortlist on 2,735 and 2,738 review closes, preserving 5,883 and 5,899 incumbent slots outside the ordinary native top ten across the two costs. Turnover dropped 32.2% and 29.1% versus plain daily. Drawdown stayed above 25%, and win rate fell with retention. The worst episode for plain daily peaked in September 2018 and troughed in March 2020. The worst retention episode peaked in July 2024 and troughed in April 2025, so recovery lengths describe different episodes.

## Regimes

| Regime | Sessions | 25 bps daily net mean, control / daily / retention | 50 bps daily net mean, control / daily / retention |
|---|---:|---:|---:|
| Rally | 1,193 | 8.28 / 8.83 / 9.38 bps | 7.88 / 7.89 / 8.61 bps |
| Sideways | 945 | 3.78 / 2.02 / 3.11 bps | 3.44 / 0.97 / 2.35 bps |
| Bear | 823 | 4.81 / 5.49 / 4.50 bps | 4.45 / 4.70 / 4.06 bps |

Both daily profiles earned less than the five-session control in sideways sessions at both costs. Retention recovered part of that loss versus plain daily and improved rally returns, while giving up some bear return. Worst rolling 252-session losses at 25/50 bps were 15.65%/16.69% for the five-session control, 23.54%/25.22% for plain daily, and 21.44%/21.83% for retention. The evidence includes every calendar year, identified prior-close regimes, monthly counts and account digests.

All 217 focused tests passed. Evidence SHA-256 `c4d536147fd90d409fb64adbe33f78b03fab017bc0238fffa4ccd308fddf4299`.

## Reproduction

```sh
PYTHONHASHSEED=0 PYTHONPATH=.:research/rotation_challenger .venv/bin/python research/rotation_challenger/portfolio_research.py \
  --nifty500-rank-first-daily-only "$HOME/SwingTradingAIAssistantData"
```

The runner checks the daily shortlist against the native shortlist on common review dates, then audits the daily buy fills against the prior close's sleeve, reserved quantity, and opening limit. Its ordinary ledger reconciliation and corporate-action checks run on each account. Cash, custody and fills remain sleeve-specific. Month-end activity uses actual execution dates. December 2026 is partial through the 14th. Model costs cover the specified round-trip rates. Archive membership, eligibility and action coverage limit the retrospective comparison, and the close-to-open model leaves auction capacity unmeasured.
