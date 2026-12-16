# Corrected Nifty 500 chronology · 2021 warm-up extension

16 December 2026 IST · ₹10 lakh · 25 and 50 bps round trip

## Input and comparison

The prior corrected EQ chronology had 244 feature sessions before 2015 and required 252 to score 2021. This version uses eight existing Bhavcopies for 19, 20, 23, 24, 26, 27, 30 and 31 December 2013. The existing adapter verifies each raw archive's digest, session and contemporaneous ISINs. The branch pins these digests and requires each date to contribute positive-volume EQ bars matched to securities in the reconstructed feature cohort. It makes no network requests and retains no separate raw copies. [2021 extension freeze](nifty500_fixed_chronology_freeze_eq_scale_2021_ee6a72de272ba8b2.json) · [Previous corrected chronology](NIFTY500_FIXED_CHRONOLOGY_EQ_SCALE.md)

The eight sessions supply feature history before the January 2015 portfolio clock. The rules still require five complete development years, one validation year and 252 preceding feature sessions. Each score starts with a flat book on the first admitted date, then continues across years with the original absolute sleeve phases. The Rank-first profile, Swing Growth V3 and V4 controls, EQ-only feature and execution policy, verified BE valuation marks, VTL custody treatment, starting capital and costs are frozen. The earlier full-window and chronological results remain separate references. A flat January 2021 inception changes the positions carried into January 2022, so the earlier-start score and the old flat-start 2022 score answer different questions.

## Result

All eight sessions entered the matched feature panel with **212 positive-volume EQ constituents per date**. The reconstructed historical cohort supplies those identities and still has membership uncertainty. The added sessions brought the 2021 fold to exactly 252 warm-up sessions for 2015–2019 development and 2020 validation. The reference 2015–2026 account reproduced at both costs, including closing NAV, trades, win rate, drawdown, fees and turnover. Its net CAGR stayed at 14.1549% and 13.1183%, respectively.

The score now begins **1 January 2021** and runs for 1,475 sessions through **14 December 2026**. There are five complete years and 235 sessions in partial 2026. The 248 new 2021 scored sessions use the assumed monthly-roster publication lag. Across the score, 886 sessions still use unresolved-prefix roster fallback. Zero years were genuinely unseen. [Versioned result with annual, regime, and per-date input evidence](nifty500_fixed_chronology_eq_scale_2021_ee6a72de272ba8b2.json)

| Cost | Account | Net CAGR through 14 Dec 2026 | 2021–25 net CAGR | Closed-instrument win | Max drawdown | Peak recovery, sessions |
|---|---|---:|---:|---:|---:|---:|
| 25 bps | Rank-first | 18.12% | 17.42% | 51.21% | 25.0041% | 484 |
| 25 bps | V3, unranked | 13.78% | 14.32% | 39.00% | 26.40% | 551 |
| 25 bps | V4, unranked | 11.47% | 11.61% | 39.04% | 25.67% | 526 |
| 50 bps | Rank-first | 17.15% | 16.46% | 49.64% | 25.4759% | 495 |
| 50 bps | V3, unranked | 9.88% | 10.09% | 38.25% | 28.59% | 558 |
| 50 bps | V4, unranked | 9.57% | 9.87% | 38.79% | 27.65% | Open |

Rank-first earned 41.54% and 40.44% in the added 2021 year at 25 and 50 bps. Its 2022 returns with the carried book were −1.05% and −1.68%. The earlier 2022 flat-start account earned −6.80% and −7.81% that year. Both newer full-interval CAGRs enter the fallback return band. Both drawdowns breach the hard 25% cap, including the 25 bps result at unrounded precision. The required ten complete scored years and joint comparison gates remain unmet.

All six accounts reconciled and had zero held-unpriced sessions. Both V3 and V4 remain unranked because they held VBL through the 6 June 2022 bonus event at both costs. The retained sources still leave initial tradability and the fractional proceeds unverified. The control values in the table are diagnostic. [VBL evidence](NIFTY500_FIXED_CHRONOLOGY_EQ_SCALE.md#accounting-exceptions)

| Prior-close regime on the dated EQ panel | Sessions | Rank-first mean net bps/session at 25 / 50 bps |
|---|---:|---:|
| Rally | 609 | 9.42 / 9.00 |
| Sideways | 451 | 3.83 / 3.57 |
| Bear | 415 | 8.07 / 7.77 |

The 600 selected regression tests passed. The archived runner reproduced the versioned freeze on readback. Both earlier chronology artifacts and freezes matched their original bytes.

## How far the retained history supports earlier folds

| Candidate scored year | Missing full matched prerequisite years | Earlier history boundary |
|---|---|---|
| 2020 | 2014 | There are 244 retained 2014 quote sessions, used as warm-up under the existing comparison. Scoring 2020 requires admitting 2014 as matched development data and at least 252 prior feature sessions. The 250 observed 2013 archives alone are two short. |
| 2019 | 2013–2014 | There are 252 observed 2012 quote sessions. Admission still requires matched 2013–14 panels and 252 matched features before 2013. |
| 2018 | 2012–2014 | The 130 dated-ISIN 2011 archives are 122 short of 252 even before eligibility and feature checks. |
| 2015–2017 | 2009–2014, 2010–2014 and 2011–2014, respectively | The existing verified-ISIN cache begins 22 June 2011. Earlier raw prices lack contemporaneous instrument identity evidence. |

Historic quote archives establish observed sessions and prices. Establishing full matched years still needs coverage of the session calendar, dated identities and a usable membership history. The retained 2014 monthly series is missing February and lacks verified publication dates. A future 2014 reconstruction would need to distinguish approximate lagged rosters from known membership and prove quote and action coverage under the same admission rule. The 2021 extension leaves those earlier folds unsupported. [Earlier archive evidence](NIFTY500_HISTORICAL_INPUT_READINESS.md#training-inputs)

## Reproduce

```sh
PYTHONPATH=.:research/rotation_challenger .venv/bin/python research/rotation_challenger/portfolio_research.py \
  --nifty500-fixed-chronology-eq-scale-2021 "$HOME/SwingTradingAIAssistantData"
```

The freeze binds the runner and the earlier report inputs. To reproduce after a source change, restore the archived runner as `portfolio_research.py` in an isolated copy of the research evidence. Its base was `25c9a683c4c8e79c86d26393781165ef96ada66e` plus the 2021 extension. [Exact frozen runner, gzip](portfolio_research.fixed_chronology_eq_scale_2021_ee6a72de272ba8b2.py.gz)
