# Does recent rank direction add information?

## Protocol · 19 December 2026 IST

Before computing outcomes, compare the current position in the top 20 with the same symbol's position 5 trading sessions earlier. Exclude unchanged positions and unobserved ranks at either endpoint. Use today's native shortlist as primary and the broader top 20 as a separate sensitivity. Within each evening compare improving and deteriorating stocks in the same current rank band (1–5, 6–10, 11–15, 16–20). Average each side within a band, then weight matched bands equally and each evening equally. Keep the same bands and stocks at both costs. Exclude an evening if any stock in a matched band comparison lacks a measurable outcome. Count exclusions.

Measure the return from next open to the open 20 sessions later. Report wins, mean returns, 2016–2020 vs 2021–2025, 2023–2025, without 2021, and 21 non-overlapping starting offsets. Require a 1 percentage point improvement in both payoff and win rate at both costs with positive effects in both halves before advancing a direction to portfolio testing. Check exact current rank separately by pooling dates within each calendar year and rank and averaging matched cells within years. This controls rank more tightly but loses same-evening matching. This is retrospective signal research only.

## Follow-up protocol

The broader pool showed a falling-rank advantage. Before checking exchangeable slots, define the only proposed substitution as a falling-rank outsider for an improving native pick within the same known industry in the current top 20. Preserve every other slot. Assign the highest-ranked available outsider to the lowest-ranked qualifying incumbent first. Use the original 20-session paired outcome estimator, measure repeat pairs separately, and require both cost settings and both halves to support the change. This follow-up uses the same history and is exploratory.

## Results · 19 December 2026 IST

[Runner](delivery_rank_direction.py) · [Tests](test_delivery_rank_direction.py) · [Aggregates](delivery_rank_direction_v1.json) · [Underlying observations](delivery_peer_outcomes_v1.md)

Across 2,961 reviews, 5 dates provided initial history and 21 lacked a complete horizon. The native comparison had 2,168 matched evenings, 361 without a matched band and 406 with incomplete outcomes. The 2016–2025 comparison includes 17 evenings spanning the 2020–2021 boundary that neither half includes. Windows require both endpoints inside the period. Percentages are mean signal outcomes and positive-return frequencies after modeled costs.

| Native shortlist | Matched dates | Rising return | Falling return | Rising wins | Falling wins |
|---|---:|---:|---:|---:|---:|
| 2016–2025 | 1,813 | 1.22% | 1.06% | 51.12% | 51.42% |
| 2016–2020 | 906 | 0.77% | 0.44% | 51.58% | 52.23% |
| 2021–2025 | 890 | 1.46% | 1.56% | 50.22% | 50.05% |
| 2023–2025 | 570 | 0.59% | 1.49% | 48.62% | 49.50% |
| Excluding 2021 from decade | 1,655 | 0.66% | 0.50% | 49.87% | 50.06% |
| Decade with 25 extra bps | 1,813 | 0.97% | 0.81% | 50.32% | 50.43% |

Rising names led returns in 10 of 21 offsets and win rate in 9 of 21 at standard costs. The exact-rank comparison gave rising names just 0.04 points more return and 0.08 points more wins. Only measured observations enter the exact-rank check. Offsets share data and repeated stocks are dependent. Neither direction passed.

Across the top 20 on 1,898 matched decade evenings, falling names led by 0.46 points in returns and 1.26 points in wins at standard costs. Holding rank constant across dates reduced the win gap to 0.67 points. These comparisons include different stocks and dates from the shortlist.

### Can those outsiders replace selected peers?

2,180 candidate replacements affected 1,598 evenings. Excluding 13 terminal and 127 incomplete evenings left 1,458 matched dates over the full sample. The falling outsiders earned 1.36% against 1.68% for the original picks over this span.

| Standard costs | Dates | Original return | Replacement return | Original wins | Replacement wins |
|---|---:|---:|---:|---:|---:|
| 2016–2025 | 1,234 | 1.62% | 1.77% | 51.48% | 53.29% |
| 2016–2020 | 529 | 0.32% | 0.92% | 50.65% | 54.68% |
| 2021–2025 | 698 | 2.43% | 2.23% | 51.91% | 51.77% |
| 2023–2025 | 498 | 1.69% | 0.93% | 49.30% | 46.79% |

At higher costs, the decade return gap remained 0.15 points and the later half still favored the original names. Using [20-session repeat tags](delivery_peer_repeat_v1.md), fresh pairs lost 0.36 points while repeats gained 0.43 points at standard costs. Both subsets can occur on the same date. Reject this substitution. No portfolio returns, utilization or drawdown can be inferred from these isolated signals. Historical membership and industry evidence remain incomplete.

Reproduce by running the analysis script with the project interpreter and the retained peer panel in the dedicated data root, redirecting the module's OUTPUT path to a new file before invoking main. The analysis checks the private panel digest and reproduces both prior reference runs. Two executions produced identical aggregate bytes.
