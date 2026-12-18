# Can the daily rank prioritize Nifty 200 members?

18 December 2026 · [Current daily ranking evidence](delivery_daily_parity_2026-12-18.md) · [Older universe sensitivity](MEMBERSHIP_SENSITIVITY.md)

**Do not backfill a membership premium from a modern list.** On the restored 2,961-session grid, 1,546 sessions lack a dated Nifty 200 list and 1,415 have one third-party derived list. Of the 2,478 sessions in 2016–25, 1,298 lack coverage and 1,180 have derived coverage. This cannot supply a decade of verified point-in-time labels. The separate legacy overlay used notice-based intervals and frozen fallback names. Those are not complete dated lists.

The fourteen 200-name snapshots cover dates starting 31 March 2021 and were retrieved on 9 December 2026. At a fixed 15:30 IST cutoff only 10, 11 and 14 December 2026 had a covering list already retrieved in this store. The 1,412 later-retrieved observations cannot by themselves prove prior publication. A later fetch does not establish that the original information was unavailable. Independently dated release notices and effective membership changes could provide such evidence.

## Friday cross-check

The retained NSE Nifty 200 file retrieved 19 October 2026 contains 200 unique tickers and 200 unique ISINs. Its symbols match the derived snapshot covering that date. With both symbol and ISIN required, this October file matched 86 of 164 ranked stocks on 18 December, six of the first twenty and two of ten shortlisted names (Laurus Labs and Kalyan Jewellers). Symbol-only and ISIN-only counts agreed for each group. This is a historical overlap check. It establishes neither official December membership nor buy authorization.

## Reproduction

1. Read the archive dates in universe_sources.json and include 13 July 2020 only through the existing calendar_restoration_receipt verification. Keep 1 January 2015 through 14 December 2026 and require 2,961 unique sessions.
2. Use load_membership_evidence on the dedicated data root. For every date count all covering snapshots, rejecting overlaps and sizes other than 200. Separate absent, retrieved by close, and later-retrieved records using the original timestamps.
3. Decode the Nifty 200 CSV in the retained v3 universe snapshot and check the embedded SHA-256 against the bytes and the audited digest `27851fa65cabfc2b9cdbeaf92fdefc34ab841e8a60b3974defcc14aed7be2dd4`. Match the December evening receipt to the parity record before intersecting its ranked pool with the October symbol and ISIN pairs.
4. A future comparison needs dated security identifiers and a matched control on identical dates. For earlier years, test observed trading liquidity separately as a selection signal. It is not proof of index membership, popularity or safety.
