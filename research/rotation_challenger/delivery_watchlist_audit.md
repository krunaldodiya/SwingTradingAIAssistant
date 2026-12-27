# Independent comparison of the daily report files

18 December 2026 · [Offline check](delivery_watchlist_audit.py) · [Weekend and retry tests](test_delivery_watchlist_audit.py)

**25 December 2026 IST:** the scheduled watchlist projections were retired. This tool is retained for manual historical replay over retained `daily-scan/rank-first-*` files only; no scheduled writer produces them and a new session without retained files fails closed. New-session quantities come only from the owner-attested Rotation-4 readiness review.

The installed jobs run in watchlist mode historically. This separate read-only check compares their saved projections with the sealed ranking. A successful comparison gives no authority to trade. It neither initializes an account nor invokes the stock selector. No additional timer is required.

Run from the repository root after the relevant report files exist. Use the actual adjacent exchange session for the morning date. The following dates illustrate the Friday to Monday check.

```sh
PYTHONPATH=.:src .venv/bin/python -B research/rotation_challenger/delivery_watchlist_audit.py 2026-12-18
PYTHONPATH=.:src .venv/bin/python -B research/rotation_challenger/delivery_watchlist_audit.py 2026-12-18 --morning 2026-12-21
```

- EVENING_MATCH_ONLY verifies the evening report against the full saved ranking, the watchlist and receipt digests, Nifty 500 membership evidence, calendar and exchange archive. Morning verification remains open.
- WATCHLIST_PAIR_MATCH also requires the corresponding morning output to reproduce from the retained calendar and evening evidence, with the identical ranked pool and no purchases. The audit rechecks both files for a retry and rejects active custody.
- BLOCKED or any nonzero exit leaves the pair unverified. Preserve the original files. Treat an absent report during an unfinished scan separately from a completed empty ranking.

File modification times only restrict the retrospective check. They cannot independently establish when a report was delivered or whether evidence was available at the time. An operational acceptance record also needs observed timer completion before the exchange open. This diagnostic does not establish signal quality, corporate-action clearance, paper purchase eligibility or live execution.

Synthetic cases include a populated and an empty list, changed receipt, unexpected purchase instructions, a blocked retry during comparison, duplicate JSON fields, excessive size, symbolic links and a projection recorded exactly at the opening bell. The prospective pair is still outstanding.

## Intervening equity sessions · 18 December 2026

The [first scheduled evening comparison](delivery_daily_parity_2026-12-18.md) used 241 price dates. To cross-check, enumerate every calendar date from 30 December 2025 through 18 December 2026 inclusive. Read each retained session through the NSE Bhavcopy adapter's digest-validated cache reader. Match the archive date and compare its digest with the universe manifest wherever pinned. Count positive-volume EQ rows and compare each date to the manifest grid extended through the scheduled close. Classify dates using only verified schedules recorded by the evening receipt time.

All 241 dates had 2,370–2,808 positive-volume EQ rows each. No additional cached session appeared between grid dates. The first 145 dates through 31 July preceded the earliest retained schedule start on 1 August. That includes Sunday 1 February (2,411 rows). Of the remaining 96 dates, 95 were trading and Sunday 8 November (2,738 rows) was marked closed.

The offline pair audit now rejects a calendar jump over a cached positive-volume EQ session, even with an empty shortlist. This test can invalidate a historical comparison if additional evidence arrives later. Absence of a cached file cannot establish closure. Neither a price record nor this check authorizes a purchase. Keep prospective calendar verification independent. The scheduled jobs and original reports remain unchanged.
