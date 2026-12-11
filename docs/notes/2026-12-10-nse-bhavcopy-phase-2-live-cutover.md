# Phase 2 live cutover: NSE bhavcopy capture, readers and timer

Status: **MERGED in #507 on 2026-12-11 — both exact-commit reviews PASS on
`909963e`; see
[`2026-12-10-nse-bhavcopy-phase-2-review-blockers.md`](2026-12-10-nse-bhavcopy-phase-2-review-blockers.md).
G09 #332 remains open.**
Date: 2026-12-10
Governing Issue: [#504](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/504)
Governing PRD: [`docs/prd/2026-12-09-provider-neutral-nse-bhavcopy-market-data-prd.md`](../prd/2026-12-09-provider-neutral-nse-bhavcopy-market-data-prd.md)
Branch: `feat/nse-bhavcopy-live-cutover`
Merged candidate: `909963e` (code `d30de70` + docs-only owner-boundary note)

> Historical BharatStock and Yahoo evidence keeps its original labels and
> identities. NSE data is never relabelled as BharatStock.

## What changed

### 2A — NSE capture evidence profile

- `CaptureProfile` names the provider evidence tuple explicitly.
- Admitted profiles:
  - `BHARATSTOCK_CAPTURE_PROFILE`
    (`bharatstock-api@v1` / `BHARATSTOCK_CAPTURE_FORWARD_DAILY_V3` /
    `BHARATSTOCK_SOURCE_REPORTED_OHLC` / `SOURCE_REPORTED`);
  - `NSE_CAPTURE_PROFILE`
    (`nse-bhavcopy-cm@v1` / `NSE_BHAVCOPY_CAPTURE_FORWARD_DAILY_V1` /
    `NSE_BHAVCOPY_SOURCE_REPORTED_OHLC` /
    `NSE_BHAVCOPY_SOURCE_REPORTED_VOLUME`).
- A revision with a mixed profile is rejected.
- Historical V2/V3 BharatStock revisions remain readable with their original
  labels.
- `NseCaptureClient` adapts `NseBhavcopyProvider` to the capture boundary:
  exact expected sessions, raw NSE OHLCV, computed adjusted close/factor,
  retained source digests, bounded error mapping, no BharatStock fallback.
- `NseBhavcopyProvider.warm_sessions()` writes only the immutable raw source
  cache and corporate-action evidence; it never writes adjusted bars.
- `NseBhavcopyProvider.last_source_digests` exposes the retained byte digests.

### 2B — live readers

- `research_current_stock_v2`, `research_previous_completed_stock_v2` and
  `confirm_latest_completed_stock_v2` accept `provider="nse-bhavcopy"`.
- `signal-decisions scan` accepts `--provider {bharatstock,nse-bhavcopy}` and
  passes it to research and to the adjusted-store reader.
- The scan reads `adjusted_daily/provider=<provider>` instead of a hardcoded
  BharatStock directory.
- `stock_eligibility` and `stock_eligibility_v3` admit the NSE volume basis;
  the price basis is taken from the revision, not inferred from a path.
- Retained research packet and observation-comparison boundaries admit
  `NSE_BHAVCOPY_SOURCE_REPORTED_OHLC`. Mixing bases stays non-comparable.
- `equity_data_download` accepts `--provider {bharatstock,nse-bhavcopy}` and
  writes `adjusted_daily/provider=nse-bhavcopy` with the NSE provider identity,
  price basis, volume basis and request identity.
- Post-scan analysis: `swing-analysis` accepts `--provider` and
  `--storage-root` for candidate history, `market-data research-run-current`
  accepts `--provider` and threads it through research, confirmation and
  prior-session fallback, `signal-decisions track` accepts `--provider`, and
  benchmark freshness reads `adjusted_daily/provider=<provider>`.
- `capture_adjusted_cohorts.py` accepts `--provider` and reads the matching
  `adjusted_daily` directory.
- `capture_bharatstock_current.py` accepts `--provider nse-bhavcopy`; the NSE
  branch warms the raw bhavcopy cache and emits the same receipt fields
  (`status`, `latest_session`, `sessions_written`, `requests_used`).

### 2C — single research timer

- `swing-daily-scan.timer` fires at **16:45 IST**.
- The same pass runs capture first, then the scan and post-scan research, with
  a **17:30 IST** research target.
- `swing-premarket.timer` is active at **08:30 IST** and generates the
  read-only projection of the latest completed after-close pass.
- `swing-data-capture.timer` remains installed for rollback and is disabled;
  capture is the first stage of the 16:45 pass.
- `--check` requires scan/sync/backup timers enabled and the retired timers
  disabled.
- `swing-daily-scan.service` sets `SWING_CAPTURE_PROVIDER=nse-bhavcopy` and
  `SWING_SCAN_PROVIDER=nse-bhavcopy`. Set both to `bharatstock` to roll back.
- The service deadline is 7500 s and `SWING_SCAN_TIMEOUT` is 3600 s. The
  2026-12-10 16:45 scheduled pass hit the old 2400 s scan timeout during the
  first cold NSE history build; the final 22:17 manual pass completed in
  about 32 minutes. The larger budget keeps the cold path inside the unit
  deadline while the warm path still targets 17:30.

## Final merged evidence (2026-12-11)

- Final page handle `bad025e6…`; runtime `cf6c6ec5…`; result `9cf37655…`.
- 200/200 evaluated, 10 candidates, 188 eligible, 4 ineligible, 8 unknown;
  benchmark +0.06%; closed 19-key schema with no `price_provider`.
- Eligibility history labels are NSE; observation limitations are neutral.
- Paper tracking is provider-scoped (`nse-bhavcopy`, 11/11).
- Ledger `2026-12-10-bad025e6-nifty200-scan.md` names official NSE bhavcopy.
- Corrected post-scan analysis: INSUFFICIENT 0, NOT_QUALIFIED 6, WATCH 4.
  The first 00:18 entry recorded all-INSUFFICIENT because the analysis window
  used the host-local date after midnight; it was regenerated from the scan
  UTC date with a transparent ledger correction.
- G09 on the final page is `PARTIAL`/`PENDING` (session 1/10 for the new NSE
  segment), 10 candidate rows, all `bar_source.provider_source =
  nse-bhavcopy-cm@v1`.
- The `3b48`, `b261` and `96c9` passes are archival; the raw cache is
  owner-private, and the structural bhavcopy validation is not a claim of
  cryptographic source authentication.

## Final correction set

The first exact-commit review returned two `BLOCKED` verdicts. The current
candidate closes the provenance-affecting findings:

- Eligibility history reason codes and explanations now name the active provider;
  NSE evidence is never described as BharatStock in a new ledger.
- New research results use the neutral
  `source_reported_daily_provider_ohlc` limitation.
- `nse_raw_session_published` requires a complete sidecar/zip whose CSV has the
  official bhavcopy header and at least one valid row. This is structural
  validation; the retained raw cache is owner-private, so a local writer with
  owner access is outside the trust boundary.
- Paper-tracking records are keyed by provider, reports are provider-scoped, and
  `signal-decisions track` requires an explicit `--provider`.
- The ledger writer requires `--provider` or a single provider named in a
  recorded `--command`; it never silently defaults to BharatStock.
- G09 grading, the series report and the CLI bind `--provider` and reject a
  mixed BharatStock/NSE revision.
- The G09 calendar reader budget is 128 MiB, above the retained live store's
  current 67.5 MiB total.
- The pre-schema-revert and pre-review-fixes pages are archival only and are not
  admitted decision evidence; a corrected ledger note records their provider
  truthfully. The final admitted page is the later pass from the same session.

## Verification

- `tests/market_data/test_nse_capture.py`
- `tests/market_data/test_nse_bhavcopy.py` (including raw warm)
- `tests/market_data/test_bharatstock_capture.py` (NSE profile round-trip and
  mixed-profile rejection)
- `tests/test_equity_data_downloader.py` (NSE identity, reuse, CLI selection)
- `tests/test_research_schedule_installer.py`
- Live single-symbol pass:
  `signal-decisions scan --symbol RELIANCE --refresh --provider nse-bhavcopy`
  returned exit 0 with an honest `CURRENT_UPSTOX_QUOTE_BINDING` safety result,
  and the NSE adjusted store produced a different 60-day benchmark than the
  BharatStock store, proving the provider-aware reader path.
- Live full-universe pass:
  `signal-decisions scan --nifty200 --refresh --provider nse-bhavcopy`
  evaluated 200/200 symbols in **1,465 s** and exited 0. All 200 results were
  honestly `UNKNOWN` with `CURRENT_UPSTOX_QUOTE_BINDING` because the live quote
  binding is not configured here; this measures the NSE data/capture path, not
  tradeability. Runtime is recorded in the provider-migration appendix of
  `tool-performance-comparison.md`, never in the refactor comparison.

## Deliberate deviations from the Phase 2 plan

- **Contract version stays `bharatstock-capture@v3`.** The profile tuple is the
  discriminator and is part of the revision identity; historical v3 BharatStock
  revisions stay readable. A new v4 contract would duplicate the same schema
  without adding provenance.
- **`NseCaptureClient` reuses `BharatStockHistory` / `BharatStockDailyPrice`
  value types.** They are the historical capture-boundary value types, not a
  provenance claim; the revision profile carries the NSE labels. This is an
  interim compatibility boundary and can be renamed after all readers move to a
  neutral type.
- **The 16:45 pass captures through the scan path.** NSE provider instances
  reuse the raw session cache, so the first symbol fetches the sessions and the
  remaining symbols read them. The standalone raw stage remains useful for a
  bounded pre-warm and rollback.

## Residual limitations

- Third-party point-in-time membership still lacks official NSE byte-level
  validation.
- Earnings blackout remains disabled without retained event history.
- The older agent-cohort V4 market-regime context still uses its explicitly
  BharatStock-labelled V4 contract. It is not relabelled and is not part of the
  daily V2 research pass; cutting it over needs a separate V4 contract change.
- The full 200-member NSE scan runtime is measured separately; do not mix it
  into the baseline-vs-hardened refactor comparison.
