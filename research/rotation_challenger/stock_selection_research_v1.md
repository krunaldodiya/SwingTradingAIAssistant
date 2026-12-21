# Stock-selection research · Phase 0 empty scans, Phase 1 scanner comparison and frozen next experiments

**Status: exploratory reconstructed research only; no promotion, default switch, paper/live/broker change, and no strategy logic change outside explicitly labelled experimental arms.** Primary panel: corrected Nifty 500 (2015-01-01–2026-12-14, 2,961 sessions; partial 2026 isolated).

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
- Retained Rank-First Daily and pooled/rotating controls are kept in the evidence JSON; V3/V4 references are retained in existing frozen evidence; V5 is excluded. Qualification-streak diagnostics are reused descriptively from the retained rotation diagnostics artifact and never feed selection.
- Evening detail (funnel, full raw ranking, final shortlist, next-10 alternatives, industry-displaced names, actual R4 holdings, review orders, executed fills and missed entries) is in `stock_selection_evening_records.csv` and the evidence JSON.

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
| Excluded by two-per-industry cap | 248,920 |
| Selected shortlist names | 29,588 |
| Raw ranks 1–10 records | 29,606 |
| Raw ranks 11–20 records | 29,465 |
| Raw ranks 21–50 records | 81,971 |

### Scanner funnel and cohort after-cost outcomes

Outcomes are next executable open (session i+1) to the open 5/10/20 sessions later (session i+1+H), using modeled 25/50 bps delivery costs, a 2.5% baseline-NAV slot, the 3% buy limit, 0.5% prior-value participation cap and event/lock censoring. Reported means are evening-weighted; partial fills count on filled quantity. Full statistics (median, winner/loser, worst 5%, during-hold downside, top-tail removal, overlap, year/regime, new versus addition, matched cells) are in `stock_selection_phase1_cohorts.csv` and JSON.

| Cohort | Cost | H | Obs | Mean net % | Median net % | Win % | Worst 5% mean % | Partial % | Missed/censored counts |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| final_shortlist | 25 | 5 | 28,837 | 0.0861 | -0.1486 | 48.73 | -13.821 | 0.00 | {'observed': 28837, 'missed': 564, 'censored': 177} |
| final_shortlist | 25 | 10 | 28,680 | 0.5313 | 0.0192 | 50.12 | -18.604 | 0.00 | {'observed': 28680, 'missed': 564, 'censored': 334} |
| final_shortlist | 25 | 20 | 28,386 | 1.3804 | 0.4816 | 51.92 | -25.161 | 0.00 | {'observed': 28386, 'missed': 564, 'censored': 628} |
| final_shortlist | 50 | 5 | 28,809 | -0.1823 | -0.4158 | 46.40 | -14.051 | 0.00 | {'observed': 28809, 'missed': 592, 'censored': 177} |
| final_shortlist | 50 | 10 | 28,652 | 0.2607 | -0.2502 | 48.49 | -18.826 | 0.00 | {'observed': 28652, 'missed': 592, 'censored': 334} |
| final_shortlist | 50 | 20 | 28,358 | 1.1102 | 0.2135 | 50.78 | -25.373 | 0.00 | {'observed': 28358, 'missed': 592, 'censored': 628} |
| next_10_eligible_alternatives | 25 | 5 | 28,076 | -0.0167 | -0.1505 | 48.61 | -12.673 | 0.00 | {'observed': 28076, 'missed': 333, 'censored': 62} |
| next_10_eligible_alternatives | 25 | 10 | 28,015 | 0.4141 | 0.1448 | 50.89 | -17.292 | 0.00 | {'observed': 28015, 'missed': 333, 'censored': 123} |
| next_10_eligible_alternatives | 25 | 20 | 27,866 | 1.2264 | 0.7392 | 53.39 | -23.475 | 0.00 | {'observed': 27866, 'missed': 333, 'censored': 272} |
| next_10_eligible_alternatives | 50 | 5 | 28,064 | -0.2835 | -0.4149 | 45.98 | -12.905 | 0.00 | {'observed': 28064, 'missed': 345, 'censored': 62} |
| next_10_eligible_alternatives | 50 | 10 | 28,003 | 0.1463 | -0.1218 | 49.18 | -17.514 | 0.00 | {'observed': 28003, 'missed': 345, 'censored': 123} |
| next_10_eligible_alternatives | 50 | 20 | 27,854 | 0.9555 | 0.4691 | 52.16 | -23.687 | 0.00 | {'observed': 27854, 'missed': 345, 'censored': 272} |
| raw_rank_1_10 | 25 | 5 | 28,889 | 0.0678 | -0.1762 | 48.51 | -14.095 | 0.00 | {'observed': 28889, 'missed': 529, 'censored': 178} |
| raw_rank_1_10 | 25 | 10 | 28,726 | 0.5178 | 0.0022 | 50.01 | -18.908 | 0.00 | {'observed': 28726, 'missed': 529, 'censored': 341} |
| raw_rank_1_10 | 25 | 20 | 28,420 | 1.4140 | 0.5121 | 52.00 | -25.702 | 0.00 | {'observed': 28420, 'missed': 529, 'censored': 647} |
| raw_rank_1_10 | 50 | 5 | 28,864 | -0.1997 | -0.4450 | 46.24 | -14.324 | 0.00 | {'observed': 28864, 'missed': 554, 'censored': 178} |
| raw_rank_1_10 | 50 | 10 | 28,701 | 0.2488 | -0.2712 | 48.44 | -19.130 | 0.00 | {'observed': 28701, 'missed': 554, 'censored': 341} |
| raw_rank_1_10 | 50 | 20 | 28,395 | 1.1444 | 0.2443 | 50.89 | -25.907 | 0.00 | {'observed': 28395, 'missed': 554, 'censored': 647} |
| raw_rank_11_20 | 25 | 5 | 28,914 | 0.0013 | -0.1409 | 48.74 | -13.394 | 0.00 | {'missed': 443, 'observed': 28914, 'censored': 98} |
| raw_rank_11_20 | 25 | 10 | 28,826 | 0.4095 | 0.1701 | 51.07 | -18.426 | 0.00 | {'missed': 443, 'observed': 28826, 'censored': 186} |
| raw_rank_11_20 | 25 | 20 | 28,654 | 1.1561 | 0.7756 | 53.22 | -25.222 | 0.00 | {'missed': 443, 'observed': 28654, 'censored': 358} |
| raw_rank_11_20 | 50 | 5 | 28,907 | -0.2663 | -0.4067 | 46.37 | -13.624 | 0.00 | {'missed': 450, 'observed': 28907, 'censored': 98} |
| raw_rank_11_20 | 50 | 10 | 28,819 | 0.1397 | -0.0975 | 49.35 | -18.650 | 0.00 | {'missed': 450, 'observed': 28819, 'censored': 186} |
| raw_rank_11_20 | 50 | 20 | 28,647 | 0.8845 | 0.5058 | 52.12 | -25.424 | 0.00 | {'missed': 450, 'observed': 28647, 'censored': 358} |
| raw_rank_21_50 | 25 | 5 | 80,583 | -0.0260 | -0.1622 | 48.43 | -12.163 | 0.00 | {'observed': 80583, 'missed': 1091, 'censored': 267} |
| raw_rank_21_50 | 25 | 10 | 80,327 | 0.2987 | 0.0969 | 50.68 | -16.761 | 0.00 | {'observed': 80327, 'missed': 1091, 'censored': 523} |
| raw_rank_21_50 | 25 | 20 | 79,802 | 0.9024 | 0.5482 | 52.50 | -23.084 | 0.00 | {'observed': 79802, 'missed': 1091, 'censored': 1048} |
| raw_rank_21_50 | 50 | 5 | 80,563 | -0.2931 | -0.4291 | 45.72 | -12.399 | 0.00 | {'observed': 80563, 'missed': 1111, 'censored': 267} |
| raw_rank_21_50 | 50 | 10 | 80,307 | 0.0309 | -0.1700 | 48.83 | -16.986 | 0.00 | {'observed': 80307, 'missed': 1111, 'censored': 523} |
| raw_rank_21_50 | 50 | 20 | 79,782 | 0.6326 | 0.2769 | 51.27 | -23.293 | 0.00 | {'observed': 79782, 'missed': 1111, 'censored': 1048} |
| raw_industry_displaced_top50 | 25 | 5 | 67,537 | -0.0754 | -0.1911 | 48.21 | -12.758 | 0.00 | {'observed': 67537, 'missed': 997, 'censored': 263} |
| raw_industry_displaced_top50 | 25 | 10 | 67,303 | 0.2195 | 0.0789 | 50.57 | -17.571 | 0.00 | {'observed': 67303, 'missed': 997, 'censored': 497} |
| raw_industry_displaced_top50 | 25 | 20 | 66,832 | 0.7959 | 0.5281 | 52.35 | -24.067 | 0.00 | {'observed': 66832, 'missed': 997, 'censored': 968} |
| raw_industry_displaced_top50 | 50 | 5 | 67,527 | -0.3426 | -0.4587 | 45.60 | -12.992 | 0.00 | {'observed': 67527, 'missed': 1007, 'censored': 263} |
| raw_industry_displaced_top50 | 50 | 10 | 67,293 | -0.0484 | -0.1882 | 48.74 | -17.794 | 0.00 | {'observed': 67293, 'missed': 1007, 'censored': 497} |
| raw_industry_displaced_top50 | 50 | 20 | 66,822 | 0.5262 | 0.2586 | 51.16 | -24.271 | 0.00 | {'observed': 66822, 'missed': 1007, 'censored': 968} |

Matched industry × liquidity quintile comparisons (final shortlist minus next-10 eligible alternatives, same cell/day):

| Cost | H | Matched cell-days | Mean final−next pp | Median pp | Cells final ahead | Final/Next unmatched obs |
|---:|---:|---:|---:|---:|---:|---|
| 25 | 5 | 78 | 0.602 | 0.581 | 48 | 26568 / 25807 |
| 25 | 10 | 78 | 0.563 | 0.011 | 41 | 26419 / 25754 |
| 25 | 20 | 78 | 1.054 | 0.228 | 45 | 26133 / 25613 |
| 50 | 5 | 78 | 0.601 | 0.579 | 48 | 26540 / 25795 |
| 50 | 10 | 78 | 0.561 | 0.012 | 41 | 26391 / 25742 |
| 50 | 20 | 78 | 1.051 | 0.226 | 45 | 26105 / 25601 |

Final shortlist outcomes split by relationship to actual R4 holdings (new entry vs addition), plus non-overlapping and tail-dependence statistics, are included in the cohort CSV/JSON.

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

| Filter arm | Discarded trips | Discarded profitable trips | Discarded losing trips | Discarded net P&L ₹ | Discarded profitable P&L ₹ |
|---|---:|---:|---:|---:|---:|
| E1_trend_gate_removed | 203 | 105 | 98 | -13,238 | 485,137 |
| E2_absolute_rank_only | 331 | 158 | 173 | 297,220 | 1,239,447 |
| E3_median_block_strength_rank | 831 | 385 | 446 | 1,691,598 | 5,567,170 |
| E4_volume_confirmation_gate | 636 | 302 | 334 | 2,369,759 | 4,797,353 |

## Next experiments — frozen single-change arms, sizing and four accounts

Exact arm definitions and predeclared screens are in the PRD. Scanner final-shortlist 20-session outcomes at 25 bps:

| Signal arm | Evenings | Mean net % | Baseline mean % | Mean gain pp | Win % | Win gain pp | Promising screen | Discarded profitable trips |
|---|---:|---:|---:|---:|---:|---:|---|---:|
| E1_trend_gate_removed | 2960 | 1.3702 | 1.3804 | -0.0102 | 51.91 | -0.0099 | False | 105 |
| E2_absolute_rank_only | 2952 | 1.2632 | 1.3804 | -0.1172 | 51.48 | -0.4411 | False | 158 |
| E3_median_block_strength_rank | 2952 | 1.2824 | 1.3804 | -0.0980 | 52.52 | 0.5962 | False | 385 |
| E4_volume_confirmation_gate | 2772 | 1.1792 | 1.3804 | -0.2012 | 52.62 | 0.6995 | False | 302 |

Four comparable whole-account accounts (original, sizing E5 only, signal only, both) — net CAGR % / win % / max DD % / ending ₹:

| Arm | Cost | Original | Sizing only | Signal only | Signal+sizing | Best material CAGR+win improvement | Any pass 25% DD & 15% CAGR? |
|---|---:|---|---|---|---|---|---|
| E1_trend_gate_removed | 25 | 14.8326 / 46.6914 / 26.1853 / ₹5,223,817 | 13.7717 / 48.0631 / 25.4437 / ₹4,675,215 | 13.8408 / 47.0312 / 30.7815 / ₹4,709,285 | 12.8609 / 47.7778 / 30.1600 / ₹4,246,933 | none | none |
| E1_trend_gate_removed | 50 | 12.4283 / 44.7094 / 28.7967 / ₹4,056,377 | 11.1909 / 45.6381 / 28.8799 / ₹3,553,754 | 11.3322 / 45.0980 / 34.1512 / ₹3,608,123 | 10.6380 / 46.1538 / 32.9419 / ₹3,348,188 | none | none |
| E2_absolute_rank_only | 25 | 14.8326 / 46.6914 / 26.1853 / ₹5,223,817 | 13.7717 / 48.0631 / 25.4437 / ₹4,675,215 | 13.8102 / 45.4400 / 34.5254 / ₹4,694,160 | 12.5513 / 46.2481 / 32.6571 / ₹4,109,744 | none | none |
| E2_absolute_rank_only | 50 | 12.4283 / 44.7094 / 28.7967 / ₹4,056,377 | 11.1909 / 45.6381 / 28.8799 / ₹3,553,754 | 11.5620 / 44.1506 / 37.3440 / ₹3,698,149 | 10.2172 / 44.0367 / 35.6826 / ₹3,199,081 | none | none |
| E3_median_block_strength_rank | 25 | 14.8326 / 46.6914 / 26.1853 / ₹5,223,817 | 13.7717 / 48.0631 / 25.4437 / ₹4,675,215 | BLOCKED: UnverifiedMark: 2017-09-01 UNVERIFIED_GAP_MARK | BLOCKED: UnverifiedMark: 2017-09-01 UNVERIFIED_GAP_MARK | none | none |
| E3_median_block_strength_rank | 50 | 12.4283 / 44.7094 / 28.7967 / ₹4,056,377 | 11.1909 / 45.6381 / 28.8799 / ₹3,553,754 | BLOCKED: UnverifiedMark: 2017-09-01 UNVERIFIED_GAP_MARK | BLOCKED: UnverifiedMark: 2017-09-01 UNVERIFIED_GAP_MARK | none | none |
| E4_volume_confirmation_gate | 25 | 14.8326 / 46.6914 / 26.1853 / ₹5,223,817 | 13.7717 / 48.0631 / 25.4437 / ₹4,675,215 | 3.1971 / 43.2733 / 41.3838 / ₹1,456,710 | BLOCKED: UnverifiedMark: 2021-05-12 UNVERIFIED_GAP_MARK | none | none |
| E4_volume_confirmation_gate | 50 | 12.4283 / 44.7094 / 28.7967 / ₹4,056,377 | 11.1909 / 45.6381 / 28.8799 / ₹3,553,754 | BLOCKED: UnverifiedMark: 2021-05-12 UNVERIFIED_GAP_MARK | BLOCKED: UnverifiedMark: 2021-05-12 UNVERIFIED_GAP_MARK | none | none |

A `BLOCKED` account means the unchanged engine refused to mark an unverified holding gap on that altered scanner path; it is not treated as zero return or silently skipped. Full whole-account metrics — expectancy, turnover, fees, company/sector concentration, exposure percentiles and time in the 95–100% band, drawdown/recovery episodes, annual returns, performance excluding 2021 and rolling windows — are in the JSON and account CSV. No experimental arm is promoted. All results are exploratory reconstructed history; repeated looks and multiple arms are disclosed. Any material improvement remains subject to separate pre-registration, out-of-sample validation and the strict 25% drawdown ceiling.

## Company and sector fundamentals evidence gap

The retained [filing coverage assessment](../../research/rotation_challenger/NIFTY500_FILING_COVERAGE.md) reports 948 verified annual profit/equity fact sets from 561 tickers, but zero of 123,930 eligible stock-at-rank observations had the three consecutive timely admissible annual statements required by the predeclared quality model. Reliable point-in-time sales/earnings growth, operating margin, cash conversion, leverage and valuation panels covering the universe are therefore unavailable; no modern fundamentals were backfilled and no fundamentals portfolio arm is claimed. Price-based work proceeds with the matched price-only baseline above. Exit/retention/trim/replacement-quality experiments beyond the independent E5 sizing arm remain explicitly unresolved and are listed for subsequent pre-registered work rather than fitted post hoc.

## Evidence files and limitations

- `stock_selection_research_v1.json` — complete machine-readable evidence and source/input fingerprints
- `stock_selection_research_v1.md` — this report
- `stock_selection_phase0_summary.csv`, `stock_selection_shortlist_sizes.csv`, `stock_selection_evening_records.csv`
- `stock_selection_phase1_cohorts.csv`, `stock_selection_experimental_arms.csv`, `stock_selection_experiment_accounts.csv`
- `stock_selection_monthly_attribution.csv`, `stock_selection_winner_loser_conditions.csv`, `stock_selection_filter_discard.csv`

Limitations: corrected Nifty 500 exploratory reconstructed membership, static October 2026 Industry proxy for the two-per-industry-per-sleeve rule and reported sector-proxy concentration diagnostics (this rotating experiment does not apply the pooled planner's portfolio-wide 25% sector cap), partial corporate-action evidence, no point-in-time validation or walk-forward holdout; all years inspected; no V5; no live/scheduled/broker changes. The global software-engineering handbook index was unavailable in the environment; the repository canonical adapter and local policies were applied.
