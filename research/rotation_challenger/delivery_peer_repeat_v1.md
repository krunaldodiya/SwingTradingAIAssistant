# Repeated peer comparisons and chronological signal check

## Protocol · 19 December 2026 IST

Use the archived [same-industry study](delivery_peer_outcomes_v1.md) and first replicate its aggregate outputs at both costs. Record a comparison as fresh when the same unordered security pair did not appear in the previous 20 sessions. Count every past appearance, including unfilled or incomplete outcomes and reversed sides. Keep the first 20 sessions as warm-up. Count pairs before looking up any future result. Keep evenings with every changed slot measurable as primary, and allow all individually complete pairs as sensitivity. Compare fresh and repeated replacements to original picks on their own dates and on evenings containing both groups. Give each evening equal weight, including for the payoff split. Check 2016–2020 and 2021–2025, excluding 2021, and nonoverlapping 21-session offsets.

Separately check if knowing recent pair history is useful at decision time. At each calendar-year start freeze the mean net return difference for each group using only individually measured earlier outcomes whose exit predates January 1. Require at least 100 distinct evenings per group and a positive lead of at least 1 percentage point before preferring the replacement for that group. Default to the original otherwise. Contrast with the same rule pooled across groups. Test 2016–2025 only on complete decision evenings, retaining exact signal dates and full outcome horizon within the decade. This is a retrospective signal diagnostic, not a validated portfolio walk-forward. The underlying historical labels and candidate rule were already studied.

## Results · 19 December 2026 IST

[Runner](delivery_peer_repeat.py) · [Boundary tests](test_delivery_peer_repeat.py) · [Aggregate evidence](delivery_peer_repeat_v1.json)

The earlier comparison reproduced at both costs. Of 4,426 matched decade pairs, 3,665 (82.8%) appeared within the preceding 20 sessions. Whole-evening weights mean the 2 subgroup averages cannot simply be recombined by pair count.

| Standard costs, 2016–2025 | Evenings | Pairs | Original mean | Replacement mean | Original wins | Replacement wins |
|---|---:|---:|---:|---:|---:|---:|
| Fresh | 632 | 761 | 0.733% | 0.364% | 50.37% | 50.34% |
| Repeat | 1,811 | 3,665 | 0.806% | 0.605% | 48.94% | 50.03% |

On 511 evenings containing both groups, replacement gaps were −0.77 points for fresh and −0.85 for repeated pairs. Including individually measurable comparisons on incomplete dates left both negative. Fresh replacement performance changed from −1.61 points in 2016–2020 to +0.43 in 2021–2025. Repeat performance changed from −1.07 to +0.50. Each group led in only 9 of 21 offsets at both costs. Outcomes may still overlap across companies and dates.

In 10 annual decisions at each cost level, neither the pooled nor grouped threshold selected replacements in any year. Both therefore matched the native choices by construction. This demonstrates insufficient prior support for switching. It does not measure performance of a newly deployed portfolio or independent walk-forward validation.

**Decision.** End this peer replacement line. More frequent winning signals on repeat observations did not translate into higher returns. Return to the independent issue of historical universe coverage and identify the longest defensible chronological evaluation before further selection work.
