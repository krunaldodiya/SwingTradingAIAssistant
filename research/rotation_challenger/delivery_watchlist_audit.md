# Independent comparison of the daily report files

18 December 2026 · [Offline check](delivery_watchlist_audit.py) · [Weekend and retry tests](test_delivery_watchlist_audit.py)

The installed jobs run in watchlist mode. This separate read-only check compares their saved projections with the sealed ranking. A successful comparison gives no authority to trade. It neither initializes an account nor invokes the stock selector. No additional timer is required.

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
