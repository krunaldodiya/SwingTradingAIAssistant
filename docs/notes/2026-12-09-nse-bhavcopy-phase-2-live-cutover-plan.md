# Phase 2 plan: NSE bhavcopy live cutover

Status: **Implemented — see [`2026-12-10-nse-bhavcopy-phase-2-live-cutover.md`](2026-12-10-nse-bhavcopy-phase-2-live-cutover.md)**
Date: 2026-12-09
Governing Issue: [#504](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/504)
Governing PRD: [`docs/prd/2026-12-09-provider-neutral-nse-bhavcopy-market-data-prd.md`](../prd/2026-12-09-provider-neutral-nse-bhavcopy-market-data-prd.md)
Branch: `feat/nse-bhavcopy-live-cutover`

> This plan does not relabel NSE data as BharatStock. Historical BharatStock and
> Yahoo evidence keeps its original labels and identities.

## 1. Why the live path needs a new capture profile

The multi-year Parquet path is cut over and parity-passed. The live scan and
research path reads a separate immutable capture revision from
`bharatstock-session-cache-v1`. That revision currently validates:

- `provider_source == BharatStock`
- `price_basis == BHARATSTOCK_SOURCE_REPORTED_OHLC`
- `volume_basis == SOURCE_REPORTED`
- `source_profile == BHARATSTOCK_CAPTURE_FORWARD_DAILY_V3`

Writing NSE bars into that revision would mislabel provenance. Phase 2 adds an
explicit NSE evidence profile instead.

## 2. Slice 2A — NSE capture profile

### Profile constants

```text
provider_source = nse-bhavcopy-cm@v1
price_basis     = NSE_BHAVCOPY_SOURCE_REPORTED_OHLC
volume_basis    = NSE_BHAVCOPY_SOURCE_REPORTED_VOLUME
source_profile  = NSE_BHAVCOPY_CAPTURE_FORWARD_DAILY_V4
contract_version = bharatstock-capture@v4
```

The `bharatstock-capture` name is historical; v4 is the provider-profile
contract. A later rename may follow without changing evidence identities.

### Revision acceptance

- Historical V2/V3 BharatStock revisions remain readable with their original
  labels.
- New v4 revisions accept either the BharatStock profile or the NSE profile.
- A mixed profile inside one revision is invalid.
- The profile is part of the revision identity and serialized evidence.

### NSE capture client

Add a bounded client that adapts `NseBhavcopyProvider` to the capture boundary:

- exact expected sessions only;
- raw NSE OHLCV and computed `adjusted_close`/`adjustment_factor`;
- source digests from retained session bytes and corporate-action evidence;
- no synthetic sessions;
- no fallback to BharatStock.

### Capture entry point

- `scripts/capture_bharatstock_current.py` gains `--provider nse-bhavcopy`.
- The default remains BharatStock until Phase 2 acceptance.
- The receipt, checkpoint, and session-cache schema record the profile.
- Existing BharatStock cache files are never overwritten by an NSE revision.

## 3. Slice 2B — live readers

Update the live readers to accept both historical BharatStock revisions and new
NSE v4 revisions:

- `scan_decision_opportunity_grading.py` (adjusted basis selection);
- `current_stock_research.py` / `_v2.py`;
- `stock_eligibility_v3.py`;
- `agent_cohort_context.py`;
- `swing_analysis.py`;
- the G09 series report.

Rules:

- use the revision's labels, never infer the provider from the cache path;
- fail closed on an unknown profile;
- never mix bases inside one calculation;
- keep BharatStock-only evidence readable after cutover.

Also add provider selection to the daily adjusted downloader:

- `equity_data_downloader` accepts `nse-bhavcopy`;
- the request identity records the provider and basis;
- existing `provider=bharatstock` datasets remain unchanged.

## 4. Slice 2C — single research timer

Ships only after the live path is NSE-backed and verified:

- capture at **16:45 IST**;
- research starts when the capture receipt is complete, target **17:30 IST**;
- bounded retries, then explicit `CAPTURE_INCOMPLETE`;
- remove or disable the separate pre-market timer;
- post-market is the primary view of the same after-close run;
- update the canonical 20:00 rule, systemd units, installer, desktop time gates,
  workflow docs, and tests;
- keep backup and ledger-sync timers unchanged.

## 5. Verification

- Capture-profile unit tests: NSE and BharatStock revisions, mixed profile
  rejection, historical read compatibility.
- Exact-session tests: missing/extra sessions fail closed.
- Reader tests: NSE profile accepted; unknown profile rejected; no mixed basis.
- Timer tests: 16:45/17:30, readiness receipt, no stale substitution.
- End-to-end: NSE capture → scan → research → report → ledger on a completed
  session.
- Full repository gates, hosted CI, and independent review.

## 6. Rollback

- The default capture provider remains BharatStock until the NSE path is
  verified.
- After the switch, rollback is a configuration change back to BharatStock.
- Existing NSE and BharatStock evidence is retained; no destructive migration.
- BharatStock is not removed until the live path, reports, and rollback are
  verified.
