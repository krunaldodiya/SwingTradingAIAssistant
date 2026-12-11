# Resume handoff: NSE bhavcopy after Phase 1

> **Superseded 2026-12-10:** Phase 2 Slice 2A/2B/2C is implemented on this
> branch. See
> [`2026-12-10-nse-bhavcopy-phase-2-live-cutover.md`](2026-12-10-nse-bhavcopy-phase-2-live-cutover.md).
> This note remains as the Phase 1 handoff record.

Status: **Paused by owner 2026-12-10**
Governing Issue: [#504](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/504)
Branch: `feat/nse-bhavcopy-live-cutover`
Draft PR: [#507](https://github.com/krunaldodiya/SwingTradingAIAssistant/pull/507)

## What is complete

### Phase 1 — multi-year NSE bhavcopy path

- PR #505 merged: provider-neutral NSE bhavcopy adapter, corporate-action adjustment, identity graph, store wiring, evaluator provider, parity harness.
- PR #506 merged as `baccbdb9`: BE-series admission, whole-calendar-date sessions, identity refresh, per-instrument corporate actions, request pacing, backup-directory coverage fix, universe-filtered parity, rounding/reference-gap classification.
- Full Nifty 200 parity **PASS**:
  - 184,902 / 184,902 reference rows matched;
  - 0 missing;
  - 0 unexplained raw;
  - 0 unexplained adjusted;
  - 50 reference-scaled fields;
  - 559 reference missing adjustments (CONCOR/TECHM);
  - 1,142 candidate-only BE/special rows.
- Private reports:
  - `~/Desktop/swing-walkforward-comparison/nse-bhavcopy-parity-phase1.json`
  - `~/Desktop/swing-walkforward-comparison/nse-bhavcopy-parity-phase1.md`

### Refactor comparison — baseline vs hardened

Completed files in `~/Desktop/swing-walkforward-comparison/`:

- `comparison-summary.md`
- `comparison-monthly.md`
- `comparison-drawdowns.md`
- `comparison-losses.md`
- `comparison-decisions.md`
- `comparison-slice-attribution.md`
- `tool-performance-comparison.md`

The comparison is **baseline vs hardened refactoring only**. It does not compare BharatStock with NSE bhavcopy. Stage attribution covers:

- #491 Slice 1 — no monthly return/drawdown delta; correctness and auditability.
- #493/#497 Slice 2A — dominant effect; lower 2023/2024 returns, better 2026, lower average drawdowns.
- #496 Slice 2B — disabled; not evaluated.
- #494 — execution detail; no return effect.
- #498/#502/#503 Slice 3 — small/mixed PIT membership effect.
- #490 — parent; combined effect.

No baseline, legacy, or intermediate report was deleted.

## Current state

- Branch `feat/nse-bhavcopy-live-cutover` is at the Phase 2 plan commit.
- PR #507 is an open draft containing only the Phase 2 plan.
- No Phase 2 runtime code has been written.
- The unrelated future institutional-risk PRD remains untracked:
  `docs/prd/2026-12-09-institutional-swing-risk-and-execution-prd.md`.
  Do not start it.
- No background backfill or comparison process is running.

## Resume here tomorrow

### Phase 2 Slice 2A — NSE capture profile

1. Add an explicit NSE capture evidence profile:
   - `provider_source = nse-bhavcopy-cm@v1`
   - `price_basis = NSE_BHAVCOPY_SOURCE_REPORTED_OHLC`
   - `volume_basis = NSE_BHAVCOPY_SOURCE_REPORTED_VOLUME`
   - `source_profile = NSE_BHAVCOPY_CAPTURE_FORWARD_DAILY_V4`
   - `contract_version = bharatstock-capture@v4`
2. Keep historical V2/V3 BharatStock revisions readable.
3. Add a bounded NSE capture client over `NseBhavcopyProvider`.
4. Add `--provider nse-bhavcopy` to the capture entry point.
5. Fail closed on missing/extra sessions, mixed profiles, or unknown profiles.

### Phase 2 Slice 2B — readers

- `scan_decision_opportunity_grading.py`
- `current_stock_research.py` / `_v2.py`
- `stock_eligibility_v3.py`
- `agent_cohort_context.py`
- `swing_analysis.py`
- G09 series report
- `equity_data_downloader` provider selection

Rules: use revision labels, never infer provider from a path, never mix bases.

### Phase 2 Slice 2C — timer

Only after the live path is NSE-backed and verified:

- one research timer at 16:45 IST;
- research target 17:30 IST with capture-receipt readiness;
- remove/disable the pre-market timer;
- post-market becomes the primary view;
- update canonical 20:00 rule, systemd units, installer, desktop time gates, workflow docs, tests.

Then measure live NSE scan runtime and update `tool-performance-comparison.md`.

## Guardrails

- Do not relabel NSE data as BharatStock.
- Do not delete historical BharatStock/Yahoo evidence.
- Do not move the timer before the live path is NSE-backed.
- Do not mix raw and adjusted bases.
- Do not compare BharatStock vs NSE bhavcopy inside the refactor comparison; the provider migration has its own parity report.
- Do not fabricate missing sessions, membership, or corporate actions.

## Useful commands

```bash
git switch feat/nse-bhavcopy-live-cutover
git status --short --branch
gh pr view 507
pytest tests/market_data/test_nse_bhavcopy.py tests/test_compare_daily_providers.py -q --no-cov
```

Phase 1 parity re-check:

```bash
python scripts/compare_daily_providers.py \
  --storage-root /home/krunaldodiya/SwingTradingAIAssistantData \
  --reference bharatstock \
  --candidate nse-bhavcopy \
  --start 2023-01-01 --end 2026-12-09 \
  --universe-snapshot /home/krunaldodiya/SwingTradingAIAssistantData/universe_snapshots/nifty-universe-v3.json
```
