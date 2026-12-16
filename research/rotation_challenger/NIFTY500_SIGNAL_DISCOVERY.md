# Nifty 500 signal discovery

Retrospective backtest · 1 January 2015 through 14 December 2026 · ₹10 lakh initial capital

## Fixed hypothesis

The reference first requires a current eligible equity with sufficient price history, common safety checks, a raw closing price of at least ₹50, a close above its 200-session average, nonzero volatility, and positive Breadth momentum. That momentum averages 120- and 240-session reference returns measured to 20 sessions before the decision. The retained reference blends the absolute momentum percentile with the same-industry percentile when at least three candidates in a group have positive momentum, including the stock itself. The literal `Unknown` uses only absolute momentum. The distinct `Unclassified` marker was treated as a group by this replay. The basket takes up to ten names, with at most two per group. [Missing-label sensitivity](NIFTY500_INDUSTRY_COVERAGE_STUDY.md)

Test one change. Give 75% weight to that industry momentum score and 25% to the cross-sectional percentile of the share of rising closes in the 60 comparisons ending 20 sessions before the decision. Flat days count as zero. A one-day gap cannot contribute more than one advancing close. Use the same positive-momentum pool for both ranks, with ties resolved by the existing deterministic rules. This tests whether frequent advances improve the order in which already-eligible setups surface. It may favor steady low-return moves or penalize genuine breakouts. The trial was recorded in the PRD before replay and used one weight and one lookback.

The four staggered sleeves, review dates, incumbent size buffer, breadth scaling, industry cap, position sizing, cash handling, next-open limits and exits are common to both arms. The separate two-place incumbent preference is outside this trial.

## How to read the evidence

The funnel counts stock-at-review rows. Each review has a five-session cadence. A fresh setup is the first appearance in its cohort or a reappearance after at least 20 intervening sessions without an appearance in that cohort. A drought counts consecutive scheduled reviews without a fresh setup. The exclusion tally assigns an eligible omission to the binding basket, industry or missing-classification rule based on the actual selection order. The absence of a next-open paper buy includes an existing position, insufficient sleeve cash and missed or canceled opens. It is not a count of failed signals.

The signal outcome uses a hypothetical next-session open and fifth-session close on the forward-normalized price series, charging half of round-trip cost at each end. It leaves the stipulated opening order unfilled if the account would cancel it for a known same-open share action or membership restriction. It excludes unresolved marks, known locks and announced exit windows within the horizon, and leaves incomplete terminal windows pending. The diagnostic uses no portfolio cash or buy limit, leaves cash dividends and unknown entitlements uncredited, and does not establish an executable or independent set of trades. The fixed portfolio replay uses the existing raw-open execution and verified action handling.

Historical membership is a dated overlay, with October 2026 industry labels. The comparison uses matching eligibility and data in both arms. It remains retrospective and does not validate deployment.

## Setup frequency and subsequent returns

Both rules had 60,086 eligible stock-at-review rows and 5,916 shortlist rows across 592 reviews. Every review produced a shortlist. The consistency rule changed the selected set in 546 reviews and surfaced 986 fresh setups versus 867. Reviews without a fresh setup fell from 113 to 90, and the longest run fell from four reviews to three. On average there were roughly 101 eligible stocks per review for ten target slots.

| Disposition of eligible rows | Reference | Consistency |
| --- | ---: | ---: |
| Selected | 5,916 | 5,916 |
| Omitted after basket filled | 53,860 | 53,628 |
| Omitted by two-per-industry cap | 310 | 542 |
| Omitted for missing industry field | 0 | 0 |
| Selected with a modeled next-open buy at 25 bps | 2,898 | 3,044 |
| Selected without a modeled next-open buy at 25 bps | 3,018 | 2,872 |

| Fresh five-session mark at 25 bps | Marked | Positive | Mean net |
| --- | ---: | ---: | ---: |
| Reference shortlist | 864 of 867 | 50.69% | +0.22% |
| Consistency shortlist | 982 of 986 | 48.98% | +0.08% |
| Promoted by consistency only | 672 of 674 | 47.92% | −0.13% |
| Displaced by consistency | 527 of 529 | 47.06% | −0.17% |
| Eligible but omitted by both | 3,447 of 3,469 | 45.58% | −0.14% |

The comparison cohorts deduplicate separately and may share an instrument on different reviews. Among promoted names, the mean net mark was −0.29% in rallies, +0.15% in sideways markets and −0.27% in bear conditions. For fresh shortlist marks overall, the reference and trial averaged +0.09% and −0.74% in rallies, +0.39% and +0.44% sideways, and +0.19% and +0.85% in bear conditions. This short-horizon bear improvement did not carry through to actual portfolio results.

| Year | Fresh setups, reference → trial | No-fresh reviews | Mature mean net at 25 bps |
| --- | ---: | ---: | ---: |
| 2015 | 57 → 63 | 15 → 12 | +0.43% → −0.34% |
| 2016 | 73 → 79 | 12 → 9 | −0.25% → −0.21% |
| 2017 | 70 → 77 | 12 → 8 | +1.76% → +0.71% |
| 2018 | 64 → 63 | 11 → 13 | −0.13% → −0.83% |
| 2019 | 75 → 79 | 6 → 8 | −0.69% → −0.32% |
| 2020 | 68 → 76 | 8 → 9 | +0.82% → +1.19% |
| 2021 | 82 → 103 | 9 → 4 | −0.05% → −0.02% |
| 2022 | 84 → 78 | 5 → 9 | −0.22% → +0.21% |
| 2023 | 79 → 95 | 9 → 4 | −0.12% → +0.77% |
| 2024 | 80 → 104 | 8 → 1 | +0.29% → −0.29% |
| 2025 | 73 → 85 | 11 → 7 | +0.50% → −0.47% |
| 2026 through 14 December | 62 → 84 | 7 → 6 | +0.56% → +0.47% |

## Fixed portfolio result

| Cost | Net CAGR, reference → trial | Instrument win rate | Maximum drawdown | Instrument entries | Trough to recovery |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 25 bps | 16.03% → 13.39% | 52.20% → 50.85% | 24.29% → 29.28% | 809 → 899 | 161 → 206 sessions |
| 35 bps | 15.53% → 12.91% | 51.32% → 50.74% | 24.24% → 29.55% | 809 → 893 | 163 → 207 sessions |
| 50 bps | 14.85% → 12.22% | 51.26% → 50.45% | 24.25% → 29.99% | 809 → 904 | 167 → 215 sessions |
| 100 bps | 12.79% → 10.13% | 48.99% → 48.59% | 25.92% → 31.68% | 806 → 903 | 175 → 219 sessions |

At 25 bps, the worst rolling 252-session return fell from −15.12% to −20.42%, and average exposure fell from 61.17% to 59.56% with unchanged sizing rules. Across 1,193 rally, 944 sideways and 823 bear sessions, average daily net returns in bps moved from +9.38 to +8.07, +5.04 to +5.16 and +4.03 to +2.17, respectively. The trial lagged in rally and bear at every cost. The prior-close median 20-session cohort return defines these regimes, with rally above +2%, bear below −2% and the inclusive interval sideways.

The 20 matched runs reproduce the saved reference, V3, V4 and buffered momentum metrics on the same 2,960 scored sessions. Against industry-ranked Buffered Breadth, the trial materially regressed in CAGR and drawdown at every cost under the one-point rule. Instrument win rate materially regressed at 25 bps. The three other win-rate differences are practical ties. The trial misses both the 15% fallback floor and the hard 25% drawdown cap at every tested cost. Reject it as a replacement. [Full year and regime funnel, promoted and displaced stock events, control comparisons, recovery and fill evidence](nifty500_buffered_signal_study.json)

## Reproduce

```sh
export PYTHONPATH=.:research/rotation_challenger
.venv/bin/python research/rotation_challenger/portfolio_research.py \
  --buffered-signal-study "$HOME/SwingTradingAIAssistantData"
```
