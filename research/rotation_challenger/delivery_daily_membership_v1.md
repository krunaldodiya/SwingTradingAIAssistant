# Rank-First Daily membership evidence at decision time

19 December 2026 IST · [Audit](delivery_daily_membership.py) · [Tests](test_delivery_daily_membership.py) · [Annual and capture counts](delivery_daily_membership_v1.json) · [Earlier 592-review analysis](NIFTY500_MEMBERSHIP_EVIDENCE_AUDIT.md)

## Finding

The price-supported replay and decision-time evidence have different horizons. The frozen [chronology](NIFTY500_DAILY_CHRONOLOGY_2021_V1.md) can score 2021–2025 plus partial 2026 retrospectively. **0 complete years** have direct daily membership coverage in this audit. There is no valid 10-year walk-forward claim. The original historical returns remain exploratory.

| Evidence over 1 January 2015 through 14 December 2026 | Top 20 pool | Native daily shortlist | Lower-drawdown peer trial |
|---|---:|---:|---:|
| Security appearances | 59,071 | 29,588 | 29,588 |
| Same-session capture matches before conflict handling | 47 | 23 | 21 |
| Notice boundary matches before conflict handling | 36 | 22 | 26 |
| Direct matches after excluding conflicted dates | 63 | 35 | 37 |
| Fully matched lists out of 2,961 | 1 | 1 | 1 |

The 14 archived captures include 3 on a replay session by 15:30 IST. The native shortlist matched 7 of 10 on 8 February 2024 and 10 of 10 on 27 February 2024. On 30 September 2026, the 02:15 IST capture matched 6 of 10. Another 4 shortlisted identities were among 24 previously announced, effective-date additions absent from that capture. The file may reflect an earlier state. Exclude the date from supported totals rather than merging inconsistent sources. The longest run of uncontested same-session captures is 1 session. Even a fully matched shortlist does not certify the entire candidate universe.

## Scope

Use the [verified private panel](delivery_peer_panel.py), original archive calendar plus the restored July 2020 session, and the existing exchange adapter. Resolve replay keys to ISIN with the same pinned symbol map as the simulation. This map identifies the security only. Its later snapshot cannot prove earlier membership. Use archived constituent files with validated digests, capture timestamps and matching session date. Rebuild the publication prefix strictly before each boundary so later cancellations cannot rewrite earlier evidence. Include an addition on its effective session or an outgoing member on the last session before removal, only with unambiguous same-day exchange identity and pinned source bytes. Never carry these isolated observations forward. Counts are before portfolio retention and fills.

The direct test excludes retrospective month-end matches and inferred intervals. Unsupported means unknown. It does not show a security was absent. It also does not prove the daily replay was free of survivor bias. No exclusions were retroactively applied to the simulated accounts.

## Next evidence work

Check effective additions and removals against saved same-session rosters at the paper workflow boundary. Preserve timestamp, raw digest and discrepancy counts. A capture made before the evening review can still be stale on an index change day. For historical admission require contemporaneous versioned rosters or a verified starting list and complete dated changes, with action and price coverage checked separately.
