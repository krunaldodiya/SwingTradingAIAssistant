# Nifty 500 industry-label coverage and sensitivity

Retrospective rank-first Buffered Breadth backtest · 1 January 2015 through 14 December 2026 · ₹10 lakh initial capital

## Fixed comparison

The frozen rank-first account uses an October 2026 industry map by ISIN. Recovered equities without a matching label carry the literal \`Unclassified\`. The old peer scorer excludes the separate literal \`Unknown\`, but treats \`Unclassified\` as a peer group when at least three candidates qualify. The two-per-group basket cap then applies to that same marker. This created an artificial peer group for unrelated companies.

Replay three policies with the same underlying momentum, dated membership overlay, account, action handling, breadth sizing, opening execution and costs. The frozen arm retains the old scorer exactly. The missing-absolute arm gives every missing-label name its absolute momentum percentile and enforces one common two-name missing-label cap on each sleeve shortlist. The strict arm removes missing labels before forming absolute and industry percentiles. This last comparison includes the effect of recomputing the absolute ranking on the smaller eligible pool. All costs are round-trip at 25, 35, 50 and 100 bps.

## Evidence and counting rules

The first audit records stock-at-review candidates, selected basket positions and individual buy and sell fills by effective trading ISIN and calendar year. The classification is independent of the displayed ticker. The same identity may appear repeatedly, and a label can be known to the frozen account before it is supported by a dated retained observation. Missing label exposure and marked P&L describe positions actually taken. The two-percent buffer and portfolio path can cause trade differences even when few missing-label names are ultimately held.

Separate the Nifty 50 official sector snapshot with a recorded publication time and effective period from time-stamped official constituents downloads. Require both publication and retrieval by the cutoff for the dated snapshot and corroborate its raw CSV digest and exact ISIN. Count downloads as proof a label had been observed by a given cutoff, with no claim of continued effectiveness. The single retained current-industry projection proves only its bound Reliance row at its recorded archive completion. No observation time comes from a filename, a declared historical window, or a more recent ticker-to-ISIN match. The cutoff is 15:30 IST for ranks and selections and 09:15 IST for opening fills. None of these evidence flags changes the labels in the matched performance arms.

Membership tags distinguish the exact official anchor session, positive bounded notices admitted to the overlay, eligibility that falls back to the October snapshot, and fills outside the current eligible set such as exits after removal. Bounded notices support only the recorded effective intervals and still do not establish full historical Nifty 500 membership. Missing classifications and membership gaps can covary with older listings, corporate actions and index changes. These comparisons isolate rule behavior on the retained panel and cannot quantify the full bias from an incomplete historical panel.

## Classification coverage in the frozen rank-first arm

| Stage | Observations | Distinct ISINs | Rows without a usable static label | Missing-label ISINs | Dated label at cutoff | Prior verified receipt |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Ranked | 60,086 | 523 | 396 (0.66%) | 60 | 117 (0.19%) | 1,072 (1.78%) |
| Selected | 5,916 | 320 | 156 (2.64%) | 25 | 0 | 72 (1.22%) |
| Buy fills, 25 bps | 2,833 | 310 | 80 (2.82%) | 23 | 0 | 52 (1.84%) |
| Sell fills, 25 bps | 2,663 | 308 | 73 (2.74%) | 23 | 0 | 27 (1.01%) |

Every missing label in the frozen rank, selection and fill audit was literal `Unclassified`. The separately dated labels all matched the retrospective industry on their covered rows. The receipt column also counts exact label matches on every admitted receipt row. Receipt evidence can overlap with the dated column and does not certify classification for a whole period.

| Year | Missing / ranked | Missing / selected | Missing / buy fills at 25 bps | Missing / sell fills at 25 bps |
| --- | ---: | ---: | ---: | ---: |
| 2015 | 22 / 2,001 | 0 / 500 | 0 / 232 | 0 / 184 |
| 2016 | 40 / 2,125 | 15 / 488 | 6 / 210 | 6 / 206 |
| 2017 | 26 / 3,620 | 13 / 500 | 6 / 232 | 2 / 197 |
| 2018 | 27 / 2,404 | 23 / 490 | 10 / 225 | 13 / 235 |
| 2019 | 23 / 2,177 | 9 / 490 | 4 / 243 | 1 / 222 |
| 2020 | 52 / 2,968 | 21 / 498 | 13 / 242 | 7 / 221 |
| 2021 | 32 / 7,600 | 28 / 500 | 12 / 226 | 16 / 239 |
| 2022 | 52 / 4,245 | 28 / 500 | 18 / 269 | 16 / 249 |
| 2023 | 38 / 7,785 | 14 / 490 | 9 / 249 | 6 / 249 |
| 2024 | 68 / 12,287 | 5 / 500 | 2 / 228 | 5 / 218 |
| 2025 | 8 / 6,204 | 0 / 490 | 0 / 247 | 1 / 242 |
| 2026 through 14 December | 8 / 6,670 | 0 / 470 | 0 / 230 | 0 / 201 |

The retained Nifty 50 sector release records publication at 23:30 IST on 11 August 2026, retrieval at 14:26 IST on 12 August, and expiry on 29 September. Its claimed effective interval starts 31 March, but decision coverage starts only when both timestamps have passed. A retained official response contains the same source SHA-256 and the 50 ISIN/sector pairs reconcile. Separately, 87 official response receipts and two frozen constituent files provide retrieval-time evidence, and a completed archive dated 27 August binds one Reliance row. None supplies dated industry coverage in 2015–2025. The 14 older derived constituent snapshots contain member labels only. The 38 retained NSE instrument masters have no industry or sector field. The replay uses the same frozen industry map in all arms except for its treatment of missing labels.

The October-snapshot fallback accounts for **97.84% of ranks, 92.75% of selections and 91.63% of 25 bps buys** in the frozen account. All 396 missing-label rank rows, 156 selections and 80 buys came through positive bounded membership intervals. Of 73 missing-label sell fills, 31 were already outside the current eligible overlay. Removing missing labels therefore also removes a subset of names recovered through the historical notices. The experiment cannot recover the other securities that a complete point-in-time Nifty 500 panel would have included.

## Matched risk and return

Each triplet lists frozen, missing-absolute and strict exclusion, in that order. The audit reproduced the saved frozen rank-first account's CAGR, drawdown, win rate, entries, closed episodes, turnover and fees at all four costs.

| Round-trip cost | Net CAGR | Closed-instrument win rate | Max closing drawdown |
| ---: | ---: | ---: | ---: |
| 25 bps | 17.78% / 17.67% / 17.76% | 52.98% / 53.18% / 53.38% | 24.86% / 24.86% / 24.88% |
| 35 bps | 17.50% / 17.35% / 17.37% | 52.59% / 53.17% / 52.67% | 24.80% / 24.80% / 24.79% |
| 50 bps | 16.93% / 16.71% / 16.69% | 51.86% / 52.19% / 52.11% | 24.86% / 24.86% / 24.92% |
| 100 bps | 14.81% / 14.70% / 14.85% | 49.01% / 49.41% / 49.86% | 25.01944% / 25.01944% / 24.61% |

At 25 bps the frozen account had 1.69% average gross marked exposure to missing-label names. Its 80 buys totaled ₹29.84 lakh in cumulative notional, 2.74% of buy notional. Their combined marked net contribution was +₹25,714 over the backtest, with 23 traded ISINs. The missing-absolute arm placed 162 missing-label targets and filled 86 such buys across 24 ISINs, with 1.72% mean gross exposure and −₹4,681 in combined marked net contribution. The strict arm filled no missing-label names. These cash and marked P&L measures include the actual portfolio path and cannot be compared as isolated stock returns.

At 25 bps the mean daily net figures for rally, sideways and bear were 10.66, 5.29 and 4.18 bps in the frozen account, 10.69, 5.20 and 4.09 under missing-absolute, and 10.81, 5.44 and 3.77 under strict exclusion. The descriptive regimes cover 1,193 rally, 944 sideways and 823 bear sessions. Recoveries from the maximum drawdown took 162, 167 and 160 sessions respectively.

All return, win-rate and drawdown differences between each sensitivity and the frozen arm were below one percentage point at every cost. The pooled missing-label group does not materially explain the 17.78% result on this retained panel. At 100 bps the strict control gets below the hard drawdown cap, but its CAGR remains below the 15% fallback. Preserve the original results with their explicit legacy label policy. Genuine point-in-time sector and membership data remain dependencies for a historical strategy claim. No daily rules changed.

[Per-year and per-ISIN stage counts](nifty500_industry_coverage_by_isin.csv) · [Return comparisons, regime results and source receipts](nifty500_industry_coverage_study.json)

## Reproduce

```sh
export PYTHONPATH=.:research/rotation_challenger
.venv/bin/python research/rotation_challenger/portfolio_research.py \
  --buffered-industry-coverage-study "$HOME/SwingTradingAIAssistantData"
```
