# NSE bhavcopy capture groundwork

Status: **Groundwork only — live cutover deferred**
Date: 2026-12-10
Governing Issue: [#504](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/504)
Governing PRD: [`docs/prd/2026-12-09-provider-neutral-nse-bhavcopy-market-data-prd.md`](../prd/2026-12-09-provider-neutral-nse-bhavcopy-market-data-prd.md)

> Historical BharatStock and Yahoo evidence keeps its original labels and
> identities. NSE data is never relabelled as BharatStock.

## What this slice contains

- Explicit `CaptureProfile` values for BharatStock and NSE evidence.
- Profile-bound `CaptureRequestV2` identities: an NSE request gets a distinct
  `capture_profile` key and NSE configuration identity, while the historical
  BharatStock canonical bytes and identities are unchanged.
- Active-client profile binding in `capture_bharatstock_v2` and
  `_prepare_capture`, so a BharatStock pointer cannot be reused by an NSE
  client or vice versa.
- `NseCaptureClient` over `NseBhavcopyProvider` with raw/adjusted evidence,
  source digests, bounded error mapping and no BharatStock fallback.
- `NseBhavcopyProvider.warm_sessions()` for the raw bhavcopy and
  corporate-action cache.
- Corporate-action 404s fail closed as `CORPORATE_ACTION_UNAVAILABLE`; 204
  remains “no events”.
- Retained research-packet and observation-comparison readers accept the NSE
  price basis when the NSE profile is present.
- `capture_bharatstock_current.py --provider nse-bhavcopy` warms the raw cache
  as an operator tool; the scheduled capture still defaults to BharatStock.

## What this slice deliberately does not do

- It does not change the live scan, research, eligibility or adjusted-store
  provider defaults.
- It does not move the timer. The 08:30 pre-market, 20:00 capture and 20:30
  research units remain as on `main`.
- It does not expose `--provider nse-bhavcopy` on the scan, downloader,
  post-scan analysis, paper tracking or G09 grading.
- It does not claim the six review blockers are closed.

The live 16:45/17:30 cutover remains on
`feat/nse-bhavcopy-live-cutover` / PR #507 and is blocked until the remaining
review findings are fixed:

- exact expected-session coverage in the adjusted store and readers;
- desktop Rust timings and provider forwarding;
- G09 grading provider/profile filtering.

The full review record is retained in
`docs/notes/2026-12-10-nse-bhavcopy-phase-2-review-blockers.md` on the
`feat/nse-bhavcopy-live-cutover` branch and in PR #507.

## Verification

- `tests/market_data/test_nse_capture.py`
- `tests/market_data/test_nse_bhavcopy.py`
- `tests/market_data/test_bharatstock_capture.py` (profile round-trip,
  cross-profile identity separation, mixed-profile rejection)
- `tests/market_data/test_current_cohort.py`
- `tests/test_session_capture_runner.py` (NSE raw warm)
- Synthetic demo/verifier identities refreshed for the capture-layer runtime
  manifest change.
