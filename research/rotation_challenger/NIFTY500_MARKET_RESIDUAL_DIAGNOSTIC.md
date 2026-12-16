# Market-residual momentum failed the paired signal screen

Market-residual momentum selected worse 20-session opportunities than the original slow momentum on the matched Nifty 500 candidate pool. Its mean paired lift was **−0.687 percentage points at 25 bps** and **−0.685 points at 50 bps**. Excluding partial 2026 gave **−0.709** and **−0.707 points**. The factor’s 90.41% ranked-observation coverage cleared the preregistered 90% floor. The outcome comparison failed, so the research stopped before a portfolio replay. Rank-first remains the isolated paper profile. [Full signal evidence](nifty500_market_residual_diagnostic_2026-12-16.json)

| Candidate scoring vs original slow momentum | Usable pairs / changed-name pairs | Mean lift at 25 bps | Mean lift at 50 bps | Excluding 2026, 25 / 50 bps |
|---|---:|---:|---:|---:|
| Market residual, common covered pool | 2,766 / 3,506 | −0.687 pp | −0.685 pp | −0.709 / −0.707 pp |
| Raw momentum standardized by stock volatility, common covered pool | 1,539 / 1,960 | +0.008 pp | +0.007 pp | −0.038 / −0.038 pp |
| Market residual, full pool with raw-percentile fallback | 2,600 / 3,272 | −0.418 pp | −0.417 pp | −0.421 / −0.420 pp |
| Volatility-standardized, full pool with raw-percentile fallback | 1,447 / 1,832 | +0.985 pp | +0.982 pp | +0.875 / +0.873 pp |

The fallback arm ranks the covered names on each alternative score and preserves raw percentiles for uncovered names before applying the original industry ranking and cap. Its volatility-standardized result merits interpretation as a mixed-coverage sensitivity. The common-pool control was flat and the fallback arm’s full-period 25 bps quarter-block interval was **−0.45 to +2.50 pp**. Only its sideways subset showed a positive interval (+0.43 to +4.08 pp), and no rule was selected from that subgroup.

| Prior-known regime, strict market-residual arm | Reviews with a comparable pair | 25 bps lift | 50 bps lift |
|---|---:|---:|---:|
| Rally | 229 | −1.015 pp | −1.012 pp |
| Sideways | 199 | −0.456 pp | −0.455 pp |
| Bear | 159 | −0.503 pp | −0.502 pp |

The 25 bps strict overall quarter-block interval spans **−1.55 to +0.21 pp**, implying substantial uncertainty. The review-level mean gives equal weight to each review after averaging its usable changed-name pairs. Partial 2026 is included in the full result and removed separately as declared.

## Dates and coverage

The frozen base is the standard 2,961-session window from 1 January 2015 through 14 December 2026, with 593 scheduled reviews, existing membership reconstruction and static industry limits. The official 2015–26 price file alone can warm 494 of those review dates (83.3%). The separately retained 745 earlier official closes and verified Bhavcopy archive dates supply all 492 sessions for the first review, from 3 January 2013 through 31 December 2014. This lifts the market-calendar capacity to 593/593. All 593 actual reviews remain in the denominator and each had covered names. The official historical source response labels follow the documented S&P CNX 500 to CNX 500 to Nifty 500 renamings. [2013 rename](https://www.niftyindices.com/Press_Release/ind_prs11022013.pdf) · [2015 rename](https://www.niftyindices.com/Press_Release/ind_prs22092015.pdf#page=3)

The stock history and score admission reduced coverage to **62,318 of 68,932 ranked name-reviews**. Among the original top ten, **5,200 of 5,930 slots** were covered (87.69%). The market factor excludes industry data. The unchanged rank and cap still use the existing industry map, whose historical classification limits remain in effect.

| Review year | Reviews | Covered ranked / all | Coverage |
|---|---:|---:|---:|
| 2015 | 50 | 2,479 / 2,807 | 88.31% |
| 2016 | 49 | 2,661 / 3,007 | 88.49% |
| 2017 | 50 | 4,833 / 5,334 | 90.61% |
| 2018 | 49 | 3,183 / 3,495 | 91.07% |
| 2019 | 49 | 2,451 / 2,742 | 89.39% |
| 2020 | 51 | 3,502 / 3,864 | 90.63% |
| 2021 | 49 | 8,670 / 9,508 | 91.19% |
| 2022 | 50 | 4,349 / 4,785 | 90.89% |
| 2023 | 49 | 7,173 / 7,850 | 91.38% |
| 2024 | 50 | 11,387 / 12,457 | 91.41% |
| 2025 | 50 | 5,785 / 6,408 | 90.28% |
| 2026 through 14 Dec | 47 | 5,845 / 6,675 | 87.57% |

## Timing, costs and missing observations

The regression uses stock and official market simple returns from the strictly prior 252 sessions to estimate each day’s intercept and market beta. It compounds residuals over the original 100- and 220-return spans, both ending 20 exchange sessions before the review. The controls use the original two price-return horizons and an optional 60-session stock volatility denominator ending on the same date. Gaps and unsupported non-dividend actions break the rolling price path. Coefficients reset after any gap. Same-ISIN prehistory is used only for score inputs and does not extend baseline membership.

For each review and candidate, unchanged positions in the two top lists cancel. Remaining alternatives are paired in rank order. Both require their own next-open limit and a continuous path to the identical 20th-session close, with one round-trip cost deduction on each leg. This is an opportunity-level screen without portfolio allocations or observed trade fills. In the strict residual comparison, 740 of 3,506 pairs lacked at least one usable outcome. There were 323 incoming and 374 outgoing action/exit exclusions, 32 and 33 above-limit opens, 27 right-censored on each side and eight outgoing ineligible opens. Counts can overlap between the two sides of a pair. Results remain retrospective and cannot establish deployable excess return.

```sh
PYTHONPATH=.:research/rotation_challenger .venv/bin/python research/rotation_challenger/portfolio_research.py \
  --nifty500-market-residual-diagnostic "$HOME/SwingTradingAIAssistantData"
```

The separately retained raw index receipt is `backfill/nifty500-index-price-2012-2014-verified.json` in the dedicated data root. The run verifies the archived price and Bhavcopy identities before scoring. Focused tests covered strictly prior coefficients, constant beta recovery, gap reset, ex-date units, exact return horizons and coverage, official response alias and hash validation, and the matched raw shortlist. The selected regression suite passed 561 tests.
