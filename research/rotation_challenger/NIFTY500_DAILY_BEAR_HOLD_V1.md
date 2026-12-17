# Keeping strong positions during declines

17 December 2026 IST · Nifty 500 Rank-First Daily · Historical simulation

**Keep this variant for research only.** Both return and win rate improved by over one percentage point at each cost level. The full-history 15% minimum and 25% drawdown ceiling still fail in both scenarios. No change to the scheduled scanner or paper permissions.

## Decision and evidence

The [prior-close diagnostic](delivery_regime_summary_v1.json) groups next-session portfolio changes and fees using the preceding close. Over 2016–25, 585 sessions followed a weak close. Their mean net log return was −1.39 basis points and their fee drag averaged 1.84 basis points. Net outcomes averaged −6.27 basis points in 2016–20 and +3.79 in 2021–25. The sign change argues against abandoning weak markets. These are whole-account changes including overnight movements, so they cannot isolate the payoff of buying a particular stock.

The [predeclared rule](../../docs/prd/2026-12-15-long-horizon-swing-research-prd.md) uses the existing top-20 holding preference when the median eligible stock falls strictly more than 2% over 20 sessions. At most the original number of targets is retained, preserving the reduced target weights, daily allocation cycle, rank priority, industry constraints and existing exit vetoes. A new eligible stock may still enter. This changes holdings and therefore subsequent trades even after conditions improve.

## January 2015 through 14 December 2026

₹10 lakh initial capital. The final December is partial. Standard costs use the Angel One delivery model. Stress adds 25 basis points per round trip.

| Account | Net CAGR | Closed wins | Max drawdown | Orders | Fees | Ending value |
|---|---:|---:|---:|---:|---:|---:|
| Standard control | 12.13% | 45.58% | 26.91% | 14,875 | ₹8,86,485 | ₹39,31,556 |
| Standard retention | 13.29% | 47.28% | 27.48% | 13,347 | ₹8,49,886 | ₹44,41,730 |
| Stress control | 9.57% | 43.89% | 30.51% | 14,845 | ₹12,20,103 | ₹29,80,794 |
| Stress retention | 10.91% | 45.40% | 29.08% | 13,315 | ₹12,06,356 | ₹34,49,287 |

Standard fees fell by about ₹36,598. The ₹5.10 lakh ending advantage also reflects changed holdings, position sizes and compounding. Closed episodes fell from 1,571 to 1,358. The annual return improved in eight of eleven complete years, losing ground in 2020, 2022 and 2025. Through December 2025, CAGR improved from 11.32% to 12.46% at standard costs and from 8.71% to 10.13% under stress.

Standard peak-to-recovery time fell from 651 to 497 sessions, largely because the peak moved from January to September 2018. The same March 2020 trough took 120 sessions to recover versus 119 originally. Under stress the peak-to-recovery comparison was 705 versus 545, and trough-to-recovery was 173 versus 168. The 1.43-point stressed drawdown reduction is meaningful but insufficient.

## Comparison and limits

Compounding the carried annual balances over 2016–25 gives 13.48% versus 12.42% originally, below the [published Nifty 500 TRI and Parag Parikh Flexi Cap Direct](https://amc.ppfas.com/downloads/digital-factsheet/2025/december-2025/) at 14.76% and 18.25%. During 2021–25 the variant returned 20.26%, within one point of the fund's 20.75%. These are overlapping retrospective periods with different investment mandates. A full walk-forward result remains outstanding.

[Reconciled accounts](delivery_bear_hold_v1.json) · [Replay](delivery_bear_hold.py) · [Regime calculations](delivery_regime_summary.py)

Run both Python scripts from the project root with the repository interpreter and the project, src and research/rotation_challenger directories on PYTHONPATH. The replay uses the established private data root. Both control fill and value hashes matched. Paid fees, annual compounding and minimum cash reconciled. This comparison does not enforce the volume participation budget. Recheck delayed exits before interpreting the advantage as executable. No performance forecast follows from this test.
