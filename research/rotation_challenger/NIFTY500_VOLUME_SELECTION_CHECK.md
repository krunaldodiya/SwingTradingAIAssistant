# December 16, 2026 · independent volume signal check

This offline check uses the existing sealed watchlist as a reference. No paper decision, holding, schedule or order changed.

1. Recomputed the saved ten names in order using the aligned 241-session panel, eligibility checks, industry rank and two-per-industry limit. 157 names passed the positive momentum screen.
2. Matched each eligible ticker and ISIN against the raw EQ records on every session from August 21 through November 17. The 60 sessions end 20 sessions before review. All 9,420 records were available from the local Bhavcopy cache without network requests.
3. Calculated each day's raw close times volume, signed by the direction of the adjusted close change. Divided the sum by total unsigned traded value. Independently compared all 157 balances with the research function, giving it only the 61 adjusted closes and the 60 raw records it needs. All differences were below 1e-12.
4. Combined 75% of the existing score percentile with 25% of the volume balance percentile using midranks for ties. Five names overlapped the original ten, with no more than two per industry.

This establishes that the signal can change selection. There are no subsequent outcomes in this check. No performance claim follows from overlap.
