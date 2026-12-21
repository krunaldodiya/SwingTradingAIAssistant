# Stock-selection research · Phase 0 empty scans, Phase 1 scanner comparison and frozen next experiments

**Status: exploratory reconstructed research only (21 December 2026 IST); no promotion, default switch, paper/live/broker change, and no strategy logic change outside explicitly labelled experimental arms.** Primary panel: corrected Nifty 500 (2015-01-01–2026-12-14, 2,961 sessions; partial 2026 isolated and flagged in year/month tables).

## Phase 0 — how often does a full shortlist precede 3 empty sessions?

Definitions are frozen in the long-horizon PRD. A valid scan is the unchanged Rank-First/Selective scanner's up-to-ten `breadth` shortlist before account filters; missing, stale, failed, incomplete or end-of-sample scans are unknown/censored and never counted as zero.

- Scans: 2,961 valid / 0 unknown of 2,961 sessions.
- Valid full-shortlist starts (size 10): **2,952**; complete three-scan windows: **2,949**; censored end-of-sample 3, unknown scan 0.
- **Exact 10→0→0→0 sequence:** numerator **0**, eligible starting dates 2,949, percentage of complete valid starts **0.0000%**. Matches: []; yearly breakdown: {}.
- All-cash replay and first-basket matched comparison: **NOT_RUN_ZERO_EXACT_STARTS** with 0 observations. Closely matched conditions and evidence are not estimated from an empty sample.

Shortlist size frequency across all valid scans:

| Shortlist size | 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Valid scans | 0 | 0 | 0 | 0 | 0 | 1 | 0 | 3 | 3 | 2 | 2,952 |

Broader windows (all denominators are complete valid three-scan windows; broader cases are distinct from the exact event):

| Broader case | Count | % complete starts |
|---|---:|---:|
| consecutive_empty_after_full k=1 | 0 | 0.000 |
| consecutive_empty_after_full k=2 | 0 | 0.000 |
| consecutive_empty_after_full k=3 | 0 | 0.000 |
| no_new_vs_first_shortlist k=1 | 732 | 24.822 |
| no_new_vs_first_shortlist k=2 | 267 | 9.054 |
| no_new_vs_first_shortlist k=3 | 122 | 4.137 |
| no_new_vs_baseline_holdings cost=25 k=1 | 453 | 15.361 |
| no_new_vs_baseline_holdings cost=25 k=2 | 227 | 7.698 |
| no_new_vs_baseline_holdings cost=25 k=3 | 127 | 4.307 |
| no_new_vs_baseline_holdings cost=50 k=1 | 457 | 15.497 |
| no_new_vs_baseline_holdings cost=50 k=2 | 234 | 7.935 |
| no_new_vs_baseline_holdings cost=50 k=3 | 130 | 4.408 |
| no_funded_buys cost=25 | 95 | 3.221 |
| no_funded_buys cost=50 | 96 | 3.255 |
| no_actual_fills cost=25 | 74 | 2.509 |
| no_actual_fills cost=50 | 78 | 2.645 |

**Conclusion:** the exact 10→0→0→0 pattern occurs in 0 of 2,949 eligible complete windows (0.0000%); when the numerator is zero, no all-cash replay or first-basket comparison is estimated from an empty sample and priority proceeds directly to stock-selection improvements. Broader empty/no-new/no-fill frequencies remain recorded separately. Shortlist size 0 is a valid complete scan only when the scanner actually returned no names.

## Phase 1 — does the current scanner select the better stocks?

- Corrected Nifty 500 Rotation-4 baseline parity: **PASS** at both costs; baseline standard 14.8326% net CAGR, 46.6914% win, 26.1853% max DD, ending ₹5,223,817.06; stress 12.4283%, 44.7094%, 28.7967%, ending ₹4,056,376.85.
- Retained Rank-First Daily and pooled/rotating controls are kept in the evidence JSON; V3/V4 reference files are SHA-256 pinned in the evidence; V5 is excluded. Qualification-streak buckets are reused descriptively from the retained rotation experiment JSON (`selective_rotation_allocations_v1.json`, `panels.*.qualification_streaks`) and never feed selection.
- Evening detail (funnel, full raw ranking, final shortlist, next-10 alternatives, industry-displaced names, actual R4 holdings, review orders, same-session fills from the prior review, next-open fills for that decision evening, missed entries and end-of-sample censored orders) is in `stock_selection_evening_records.csv` and the evidence JSON.

Aggregate scanner funnel counts summed across all decision evenings:

| Stage | Count across evenings |
|---|---:|
| Dated cohort | 1,403,217 |
| Missing series | 0 |
| Missing session | 0 |
| Insufficient history | 63,564 |
| History calendar mismatch | 22,957 |
| Safety rule failed | 693,995 |
| Raw price below ₹50 | 186 |
| Below 200-session trend | 234,548 |
| Zero volatility | 0 |
| Non-positive slow momentum | 49,143 |
| Eligible pool | 338,824 |
| Missing Industry classification | 0 |
| Excluded by two-per-industry cap (whole ranked pool) | 248,920 |
| Eligible names beyond ten-name shortlist | 60,316 |
| Selected shortlist names | 29,588 |
| Raw ranks 1–10 records | 29,606 |
| Raw ranks 11–20 records | 29,465 |
| Raw ranks 21–50 records | 81,971 |

### Scanner funnel and cohort after-cost outcomes

Outcomes are next executable open (session i+1) to the open 5/10/20 sessions later (session i+1+H), using modeled 25/50 bps delivery costs, a 2.5% baseline-NAV slot, the 3% buy limit, 0.5% prior-value participation cap and event/lock censoring. Each evening is weighted equally: per-evening mean/win rate/average winner-loser/worst-5%-tail/top-trimmed means are computed first and then averaged across evenings (median and p05 are over evening means); sample size shows symbol observations and evenings. Partial fill means filled quantity below reserved quantity across all filled entries regardless of later horizon censoring; reservation below the naive close-price target from fee/limit buffers is reported separately and is not a partial fill. Headline cohort rows are in the cohort CSV; year/regime, new-versus-addition, tail and matched-cell detail are in the JSON, and matched cells have their own Markdown table below.

| Cohort | Cost | H | Obs | Evenings | Mean net % | Median net % | Win % | Worst 5% mean % | Partial % | Reserved < close % | Missed/censored counts |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| final_shortlist | 25 | 5 | 28,837 | 2,954 | 0.0951 | 0.2720 | 48.80 | -7.611 | 0.00 | 86.53 | {'observed': 28837, 'missed': 564, 'censored': 187} |
| final_shortlist | 25 | 10 | 28,680 | 2,949 | 0.5495 | 0.7145 | 50.18 | -10.182 | 0.00 | 86.53 | {'observed': 28680, 'missed': 564, 'censored': 344} |
| final_shortlist | 25 | 20 | 28,386 | 2,939 | 1.4287 | 1.5462 | 52.06 | -13.981 | 0.00 | 86.53 | {'observed': 28386, 'missed': 564, 'censored': 638} |
| final_shortlist | 50 | 5 | 28,809 | 2,954 | -0.1745 | -0.0008 | 46.44 | -7.857 | 0.00 | 85.48 | {'observed': 28809, 'missed': 592, 'censored': 187} |
| final_shortlist | 50 | 10 | 28,652 | 2,949 | 0.2767 | 0.4426 | 48.55 | -10.420 | 0.00 | 85.48 | {'observed': 28652, 'missed': 592, 'censored': 344} |
| final_shortlist | 50 | 20 | 28,358 | 2,939 | 1.1552 | 1.2747 | 50.91 | -14.212 | 0.00 | 85.48 | {'observed': 28358, 'missed': 592, 'censored': 638} |
| next_10_eligible_alternatives | 25 | 5 | 28,076 | 2,935 | -0.0000 | 0.1846 | 48.76 | -6.808 | 0.00 | 87.21 | {'observed': 28076, 'missed': 333, 'censored': 72} |
| next_10_eligible_alternatives | 25 | 10 | 28,015 | 2,930 | 0.4547 | 0.6330 | 51.13 | -9.210 | 0.00 | 87.21 | {'observed': 28015, 'missed': 333, 'censored': 133} |
| next_10_eligible_alternatives | 25 | 20 | 27,866 | 2,920 | 1.2956 | 1.6374 | 53.73 | -12.487 | 0.00 | 87.21 | {'observed': 27866, 'missed': 333, 'censored': 282} |
| next_10_eligible_alternatives | 50 | 5 | 28,064 | 2,935 | -0.2668 | -0.0826 | 46.12 | -7.056 | 0.00 | 86.18 | {'observed': 28064, 'missed': 345, 'censored': 72} |
| next_10_eligible_alternatives | 50 | 10 | 28,003 | 2,930 | 0.1870 | 0.3635 | 49.40 | -9.452 | 0.00 | 86.18 | {'observed': 28003, 'missed': 345, 'censored': 133} |
| next_10_eligible_alternatives | 50 | 20 | 27,854 | 2,920 | 1.0253 | 1.3763 | 52.50 | -12.721 | 0.00 | 86.18 | {'observed': 27854, 'missed': 345, 'censored': 282} |
| raw_rank_1_10 | 25 | 5 | 28,889 | 2,954 | 0.0779 | 0.2546 | 48.59 | -7.754 | 0.00 | 85.44 | {'observed': 28889, 'missed': 529, 'censored': 188} |
| raw_rank_1_10 | 25 | 10 | 28,726 | 2,949 | 0.5340 | 0.7421 | 50.05 | -10.295 | 0.00 | 85.44 | {'observed': 28726, 'missed': 529, 'censored': 351} |
| raw_rank_1_10 | 25 | 20 | 28,420 | 2,939 | 1.4549 | 1.6330 | 52.09 | -14.066 | 0.00 | 85.44 | {'observed': 28420, 'missed': 529, 'censored': 657} |
| raw_rank_1_10 | 50 | 5 | 28,864 | 2,954 | -0.1909 | -0.0241 | 46.30 | -8.000 | 0.00 | 84.50 | {'observed': 28864, 'missed': 554, 'censored': 188} |
| raw_rank_1_10 | 50 | 10 | 28,701 | 2,949 | 0.2627 | 0.4711 | 48.47 | -10.533 | 0.00 | 84.50 | {'observed': 28701, 'missed': 554, 'censored': 351} |
| raw_rank_1_10 | 50 | 20 | 28,395 | 2,939 | 1.1823 | 1.3679 | 50.97 | -14.296 | 0.00 | 84.50 | {'observed': 28395, 'missed': 554, 'censored': 657} |
| raw_rank_11_20 | 25 | 5 | 28,914 | 2,953 | 0.0244 | 0.2668 | 48.88 | -7.212 | 0.00 | 85.41 | {'missed': 443, 'observed': 28914, 'censored': 108} |
| raw_rank_11_20 | 25 | 10 | 28,826 | 2,948 | 0.4555 | 0.7434 | 51.26 | -9.857 | 0.00 | 85.41 | {'missed': 443, 'observed': 28826, 'censored': 196} |
| raw_rank_11_20 | 25 | 20 | 28,654 | 2,938 | 1.2129 | 1.6567 | 53.36 | -13.448 | 0.00 | 85.41 | {'missed': 443, 'observed': 28654, 'censored': 368} |
| raw_rank_11_20 | 50 | 5 | 28,907 | 2,953 | -0.2433 | -0.0029 | 46.53 | -7.458 | 0.00 | 84.26 | {'missed': 450, 'observed': 28907, 'censored': 108} |
| raw_rank_11_20 | 50 | 10 | 28,819 | 2,948 | 0.1864 | 0.4741 | 49.55 | -10.096 | 0.00 | 84.26 | {'missed': 450, 'observed': 28819, 'censored': 196} |
| raw_rank_11_20 | 50 | 20 | 28,647 | 2,938 | 0.9410 | 1.3845 | 52.26 | -13.679 | 0.00 | 84.26 | {'missed': 450, 'observed': 28647, 'censored': 368} |
| raw_rank_21_50 | 25 | 5 | 80,583 | 2,915 | -0.0186 | 0.1836 | 48.62 | -7.972 | 0.00 | 86.20 | {'observed': 80583, 'missed': 1091, 'censored': 297} |
| raw_rank_21_50 | 25 | 10 | 80,327 | 2,910 | 0.3246 | 0.6498 | 51.00 | -10.852 | 0.00 | 86.20 | {'observed': 80327, 'missed': 1091, 'censored': 553} |
| raw_rank_21_50 | 25 | 20 | 79,802 | 2,900 | 0.9749 | 1.5091 | 53.02 | -14.834 | 0.00 | 86.20 | {'observed': 79802, 'missed': 1091, 'censored': 1078} |
| raw_rank_21_50 | 50 | 5 | 80,563 | 2,915 | -0.2856 | -0.0815 | 45.87 | -8.218 | 0.00 | 85.16 | {'observed': 80563, 'missed': 1111, 'censored': 297} |
| raw_rank_21_50 | 50 | 10 | 80,307 | 2,910 | 0.0568 | 0.3834 | 49.10 | -11.091 | 0.00 | 85.16 | {'observed': 80307, 'missed': 1111, 'censored': 553} |
| raw_rank_21_50 | 50 | 20 | 79,782 | 2,900 | 0.7056 | 1.2375 | 51.77 | -15.063 | 0.00 | 85.16 | {'observed': 79782, 'missed': 1111, 'censored': 1078} |
| raw_industry_displaced_top50 | 25 | 5 | 67,537 | 2,954 | -0.0189 | 0.1965 | 48.64 | -7.915 | 0.00 | 84.61 | {'observed': 67537, 'missed': 997, 'censored': 288} |
| raw_industry_displaced_top50 | 25 | 10 | 67,303 | 2,949 | 0.3372 | 0.6595 | 51.04 | -10.713 | 0.00 | 84.61 | {'observed': 67303, 'missed': 997, 'censored': 522} |
| raw_industry_displaced_top50 | 25 | 20 | 66,832 | 2,939 | 0.9949 | 1.5895 | 52.99 | -14.660 | 0.00 | 84.61 | {'observed': 66832, 'missed': 997, 'censored': 993} |
| raw_industry_displaced_top50 | 50 | 5 | 67,527 | 2,954 | -0.2859 | -0.0752 | 46.08 | -8.161 | 0.00 | 83.55 | {'observed': 67527, 'missed': 1007, 'censored': 288} |
| raw_industry_displaced_top50 | 50 | 10 | 67,293 | 2,949 | 0.0693 | 0.3907 | 49.23 | -10.953 | 0.00 | 83.55 | {'observed': 67293, 'missed': 1007, 'censored': 522} |
| raw_industry_displaced_top50 | 50 | 20 | 66,822 | 2,939 | 0.7254 | 1.3240 | 51.84 | -14.890 | 0.00 | 83.55 | {'observed': 66822, 'missed': 1007, 'censored': 993} |

Matched industry × liquidity quintile comparisons (final shortlist minus next-10 eligible alternatives, same evening and cell). Headline mean is the equal-evening mean of each evening's mean matched cell gap; the cell-equal mean weights distinct cells equally, so both are shown with distinct cells, matched cell-days and matched evenings:

The final decision evening's shortlist rows are included in each cohort as censored/end_of_sample outcomes so status counts reconcile to funnel selected_shortlist; tail-trimmed means use per-evening max(1, ceil(n×5%)) and max(1, ceil(n×1%)); decision-evening appearances are aligned with next-open fills in evening records, with no separate intraday first-appearance latency claim.

| Cost | H | Distinct cells | Cell-days | Evenings | Mean final−next pp (evening-weighted) | Median pp (evening) | Cell-equal mean pp | Cells ahead | Cell-days ahead | Final/Next unmatched obs |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| 25 | 5 | 78 | 2,269 | 1656 | 0.594 | 0.276 | 0.602 | 48 | 1182 | 26568 / 25807 |
| 25 | 10 | 78 | 2,261 | 1653 | 0.469 | 0.125 | 0.563 | 41 | 1140 | 26419 / 25754 |
| 25 | 20 | 78 | 2,253 | 1649 | -0.479 | -1.206 | 1.054 | 45 | 1018 | 26133 / 25613 |
| 50 | 5 | 78 | 2,269 | 1656 | 0.593 | 0.272 | 0.601 | 48 | 1183 | 26540 / 25795 |
| 50 | 10 | 78 | 2,261 | 1653 | 0.468 | 0.125 | 0.561 | 41 | 1140 | 26391 / 25742 |
| 50 | 20 | 78 | 2,253 | 1649 | -0.477 | -1.199 | 1.051 | 45 | 1017 | 26105 / 25601 |

Final shortlist new-entry versus addition, non-overlapping and tail-dependence statistics are in the JSON; headline cohort rows (including non-overlapping status counts) are in the cohort CSV.

### Losing months, winner/loser conditions and filter discard

Monthly FIFO attribution reconciles every month exactly to NAV change: existing-holding component + new-purchase component − fees = monthly NAV change (residual tolerance ₹0.05). Losing-month summary:

- Cost 25 bps: 65 losing months / 144; existing-holding component ₹-2,782,360.94 (realized ₹322,763.30), new-purchase component ₹-1,770,956.00 (realized ₹-895,387.99), fees positive cost ₹381,750.49; max residual ₹0.000000.
- Cost 50 bps: 67 losing months / 144; existing-holding component ₹-2,332,607.09 (realized ₹310,589.42), new-purchase component ₹-1,516,098.86 (realized ₹-774,637.54), fees positive cost ₹572,093.53; max residual ₹0.000000.
- Full monthly rows including missed-order counts are in `stock_selection_monthly_attribution.csv`.
- Winner/loser pre-entry/pre-exit conditions and proposed-filter discard audit:

| Cost | Group | Trips | Net P&L ₹ | Entry regime counts | Entry vol counts | Entry raw rank median | Entry streak median | Exit above SMA200 % | Exit 20d return median % |
|---:|---|---:|---:|---|---|---:|---:|---:|---:|
| 25 | all | 1345 | 3,679,374 | {'bear': 277, 'sideways': 267, 'rally': 801} | {'warmup': 91, 'calm': 815, 'elevated': 439} | 8.0 | 1.0 | 89.0 | 2.07 |
| 25 | winners | 628 | 9,525,599 | {'bear': 148, 'sideways': 115, 'rally': 365} | {'warmup': 44, 'elevated': 215, 'calm': 369} | 8.0 | 1.0 | 97.0 | 7.00 |
| 25 | losers | 717 | -5,846,225 | {'rally': 436, 'sideways': 152, 'bear': 129} | {'warmup': 47, 'calm': 446, 'elevated': 224} | 8.0 | 1.0 | 82.2 | -1.86 |
| 50 | all | 1342 | 2,631,068 | {'bear': 275, 'sideways': 273, 'rally': 794} | {'warmup': 90, 'calm': 812, 'elevated': 440} | 8.0 | 1.0 | 89.1 | 2.10 |
| 50 | winners | 600 | 7,813,570 | {'bear': 143, 'sideways': 110, 'rally': 347} | {'warmup': 41, 'elevated': 208, 'calm': 351} | 8.0 | 1.0 | 97.1 | 7.39 |
| 50 | losers | 742 | -5,182,503 | {'rally': 447, 'sideways': 163, 'bear': 132} | {'warmup': 49, 'calm': 461, 'elevated': 232} | 8.0 | 1.0 | 82.8 | -1.52 |

Filter-discard audit computed against the 25 bps baseline closed-trip replay:

| Filter arm | Cost bps | Discarded trips | Discarded profitable trips | Discarded losing trips | Discarded net P&L ₹ | Discarded profitable P&L ₹ |
|---|---:|---:|---:|---:|---:|---:|
| E1_trend_gate_removed | 25 | 203 | 105 | 98 | -13,238 | 485,137 |
| E2_absolute_rank_only | 25 | 331 | 158 | 173 | 297,220 | 1,239,447 |
| E3_median_block_strength_rank | 25 | 831 | 385 | 446 | 1,691,598 | 5,567,170 |
| E4_volume_confirmation_gate | 25 | 636 | 302 | 334 | 2,369,759 | 4,797,353 |

## Next experiments — frozen single-change arms, sizing and four accounts

Exact arm definitions and predeclared screens are in the PRD. Scanner final-shortlist 20-session outcomes at 25 bps:

| Signal arm | Evenings | Mean net % | Baseline mean % | Mean gain pp | Win % | Win gain pp | Promising screen | Discarded profitable trips |
|---|---:|---:|---:|---:|---:|---:|---|---:|
| E1_trend_gate_removed | 2960 | 1.4111 | 1.4287 | -0.0175 | 52.03 | -0.0275 | False | 105 |
| E2_absolute_rank_only | 2952 | 1.3073 | 1.4287 | -0.1213 | 51.61 | -0.4449 | False | 158 |
| E3_median_block_strength_rank | 2952 | 1.3053 | 1.4287 | -0.1234 | 52.56 | 0.5045 | False | 385 |
| E4_volume_confirmation_gate | 2772 | 1.2266 | 1.4287 | -0.2020 | 52.84 | 0.7820 | False | 302 |

Four comparable whole-account accounts (original, sizing E5 only, signal only, both) — net CAGR % / win % / max DD % / ending ₹:

| Arm | Cost | Original | Sizing only | Signal only | Signal+sizing | Material ≥1 pp improvement(s) | Material ≥1 pp regression(s) | Any pass 25% DD & 15% CAGR? |
|---|---:|---|---|---|---|---|---|---|
| E1_trend_gate_removed | 25 | 14.8326 / 46.6914 / 26.1853 / ₹5,223,817 | 13.7717 / 48.0631 / 25.4437 / ₹4,675,215 | 13.8408 / 47.0312 / 30.7815 / ₹4,709,285 | 12.8609 / 47.7778 / 30.1600 / ₹4,246,933 | sizing_only_E5, signal_plus_sizing | sizing_only_E5, signal_plus_sizing | none |
| E1_trend_gate_removed | 50 | 12.4283 / 44.7094 / 28.7967 / ₹4,056,377 | 11.1909 / 45.6381 / 28.8799 / ₹3,553,754 | 11.3322 / 45.0980 / 34.1512 / ₹3,608,123 | 10.6380 / 46.1538 / 32.9419 / ₹3,348,188 | signal_plus_sizing | sizing_only_E5, signal_only, signal_plus_sizing | none |
| E2_absolute_rank_only | 25 | 14.8326 / 46.6914 / 26.1853 / ₹5,223,817 | 13.7717 / 48.0631 / 25.4437 / ₹4,675,215 | 13.8102 / 45.4400 / 34.5254 / ₹4,694,160 | 12.5513 / 46.2481 / 32.6571 / ₹4,109,744 | sizing_only_E5 | sizing_only_E5, signal_only, signal_plus_sizing | none |
| E2_absolute_rank_only | 50 | 12.4283 / 44.7094 / 28.7967 / ₹4,056,377 | 11.1909 / 45.6381 / 28.8799 / ₹3,553,754 | 11.5620 / 44.1506 / 37.3440 / ₹3,698,149 | 10.2172 / 44.0367 / 35.6826 / ₹3,199,081 | none | sizing_only_E5, signal_plus_sizing | none |
| E3_median_block_strength_rank | 25 | 14.8326 / 46.6914 / 26.1853 / ₹5,223,817 | 13.7717 / 48.0631 / 25.4437 / ₹4,675,215 | BLOCKED: UnverifiedMark: 2017-09-01 UNVERIFIED_GAP_MARK | BLOCKED: UnverifiedMark: 2017-09-01 UNVERIFIED_GAP_MARK | sizing_only_E5 | sizing_only_E5 | none |
| E3_median_block_strength_rank | 50 | 12.4283 / 44.7094 / 28.7967 / ₹4,056,377 | 11.1909 / 45.6381 / 28.8799 / ₹3,553,754 | BLOCKED: UnverifiedMark: 2017-09-01 UNVERIFIED_GAP_MARK | BLOCKED: UnverifiedMark: 2017-09-01 UNVERIFIED_GAP_MARK | none | sizing_only_E5 | none |
| E4_volume_confirmation_gate | 25 | 14.8326 / 46.6914 / 26.1853 / ₹5,223,817 | 13.7717 / 48.0631 / 25.4437 / ₹4,675,215 | 3.1971 / 43.2733 / 41.3838 / ₹1,456,710 | BLOCKED: UnverifiedMark: 2021-05-12 UNVERIFIED_GAP_MARK | sizing_only_E5 | sizing_only_E5, signal_only | none |
| E4_volume_confirmation_gate | 50 | 12.4283 / 44.7094 / 28.7967 / ₹4,056,377 | 11.1909 / 45.6381 / 28.8799 / ₹3,553,754 | BLOCKED: UnverifiedMark: 2021-05-12 UNVERIFIED_GAP_MARK | BLOCKED: UnverifiedMark: 2021-05-12 UNVERIFIED_GAP_MARK | none | sizing_only_E5 | none |

A `BLOCKED` account means the unchanged engine refused to mark an unverified holding gap on that altered scanner path; it is not treated as zero return or silently skipped. Full whole-account metrics — expectancy, turnover, fees, company/sector concentration, exposure percentiles and time in the 95–100% band, drawdown/recovery episodes, annual returns, performance excluding 2021 and rolling windows — are in the JSON and account CSV. No experimental arm is promoted. All results are exploratory reconstructed history; repeated looks and multiple arms are disclosed. Any material improvement remains subject to separate pre-registration, out-of-sample validation and the strict 25% drawdown ceiling.

## Company and sector fundamentals evidence gap

The retained [filing coverage assessment](../../research/rotation_challenger/NIFTY500_FILING_COVERAGE.md) and its [recovery follow-up](../../research/rotation_challenger/NIFTY500_FILING_RECOVERY_STUDY.md) show the current evidence gap: the initial inventory admitted 948 legacy annual sets across 561 tickers, but a consistency check quarantined 121 allocations and reduced the admitted legacy structured sample to 827 sets. The page-reviewed PDF bridge added 20 fact sets across six issuers (847 sets across 490 tickers) and recovered 302 of 123,930 three-year observations (0.24%, up from zero), while all 1,184 nonempty ranks still failed the predeclared 80% and 10-name per-rank gate; the later recovery study evaluated 88 reviewed PDF fact sets from 32 issuers and 1,037 verified three-year observations but still fails the per-rank gate everywhere, and its single-year overlay passed coverage in only 2015/2023/2024/2025 while all eight overlay accounts trailed matched momentum by 0.11–0.83 pp. Reliable point-in-time sales/earnings growth, operating margin, cash conversion, leverage and valuation panels covering the universe are therefore unavailable; no modern fundamentals were backfilled and no fundamentals portfolio arm is claimed. Price-based work proceeds with the matched price-only baseline above. Exit/retention/trim/replacement-quality experiments beyond the independent E5 sizing arm remain explicitly unresolved and are listed for subsequent pre-registered work rather than fitted post hoc.

## Evidence files and limitations

- `stock_selection_research_v1.json` — complete machine-readable evidence and source/input fingerprints
- `stock_selection_research_v1.md` — this report
- `stock_selection_phase0_summary.csv`, `stock_selection_shortlist_sizes.csv`, `stock_selection_evening_records.csv`
- `stock_selection_phase1_cohorts.csv`, `stock_selection_experimental_arms.csv`, `stock_selection_experiment_accounts.csv`
- `stock_selection_monthly_attribution.csv`, `stock_selection_winner_loser_conditions.csv`, `stock_selection_filter_discard.csv`

Limitations: corrected Nifty 500 exploratory reconstructed membership, static October 2026 Industry proxy for the two-per-industry-per-sleeve rule and reported sector-proxy concentration diagnostics (this rotating experiment does not apply the pooled planner's portfolio-wide 25% sector cap), partial corporate-action evidence, no point-in-time validation or walk-forward holdout; all years inspected; no V5; no live/scheduled/broker changes. The global software-engineering handbook index was unavailable in the environment; the repository canonical adapter and local policies were applied.
