# Multi-Year Adjusted OHLCV and Historical Nifty 200 Backfill

Status: **Proposed prerequisite workflow**

This procedure describes how to acquire and verify a multi-year (2023–2026)
adjusted daily OHLCV dataset and the point-in-time Nifty 200 membership needed
to validate discovery rules such as `vcp_tight_20d` and
`leadership_60d_ext15` across more than one market cycle. It is a data
prerequisite, not a new trading rule, and it changes no frozen contract.

The workflow uses only the repository's existing provider boundary and
retained-evidence readers. It never fabricates missing bars, corporate actions,
or historical index membership.

---

## 1. Preconditions

- An absolute private storage root, for example
  `~/SwingTradingAIAssistantData`.
- Authorised BharatStock credentials in the execution environment
  (`BHARATSTOCK_API_KEY`) and, where quotes or corporate actions are needed,
  `UPSTOX_ACCESS_TOKEN`.
- Retained exchange calendar records under
  `<storage_root>/calendar-schedules/sha256/`. The backfill derives its session
  set from these records and refuses to guess sessions without them.
- A retained official universe snapshot at
  `<storage_root>/universe_snapshots/nifty-universe-v3.json`, produced by the
  governed universe reader. It must expose the `nifty200` CSV with
  `Company Name, Industry, Symbol, Series, ISIN Code` columns.
- Point-in-time membership snapshots for each historical rebalance window you
  intend to evaluate. The current snapshot alone is survivorship-biased for a
  multi-year study; a missing historical snapshot blocks only the membership
  claim that depends on it.

---

## 2. Acquire adjusted daily bars

Run the bounded, resumable backfill one date range at a time. It fetches only
the requested range, writes provider sessions through the existing
`bharatstock-session-cache-v1` path, stops on rate limiting, and resumes from a
checkpoint.

```bash
# 1) Zero-request estimate of remaining work.
python scripts/backfill_bharatstock_gap.py \
  --storage-root "$SWING_STORAGE_ROOT" \
  --universe-snapshot "$SWING_STORAGE_ROOT/universe_snapshots/nifty-universe-v3.json" \
  --start 2023-01-01 \
  --end 2026-12-31 \
  --checkpoint "$SWING_STORAGE_ROOT/backfill/nifty200-2023-2026.json" \
  --dry-run

# 2) Bounded fetch used by ordinary operators.
python scripts/backfill_bharatstock_gap.py \
  --storage-root "$SWING_STORAGE_ROOT" \
  --universe-snapshot "$SWING_STORAGE_ROOT/universe_snapshots/nifty-universe-v3.json" \
  --start 2023-01-01 \
  --end 2026-12-31 \
  --checkpoint "$SWING_STORAGE_ROOT/backfill/nifty200-2023-2026.json" \
  --delay 2.5 \
  --limit 10
```

Repeat the bounded fetch while the checkpoint status is `RATE_LIMITED` or while
symbols remain pending. A completed symbol is recorded in the checkpoint and is
not fetched again. Investigate `failed` categories instead of retrying blindly.
Do not run the same range concurrently from two operators.

## 3. Build the adjusted-daily store

Provider sessions are the source; the evaluator reads
`<storage_root>/adjusted_daily/provider=bharatstock/**/*.parquet`. Inspect the
retained universe and per-cohort coverage first:

```bash
python scripts/capture_adjusted_cohorts.py identity \
  --storage-root "$SWING_STORAGE_ROOT"

python scripts/capture_adjusted_cohorts.py plan \
  --storage-root "$SWING_STORAGE_ROOT" \
  --stamp 2026-12-08 \
  --stage-start 2023-01-01 \
  --format tsv
```

Publish each verified cohort through the existing private capture surface
(`capture-forward-adjusted-ohlcv --request-file ... --storage-root ...
--schedule-root ... --output json`), which requires a signed capture-request
file for the exact cohort. Then verify the cohort against the retained store:

```bash
python scripts/capture_adjusted_cohorts.py verify \
  --storage-root "$SWING_STORAGE_ROOT" \
  --stamp 2026-12-08 \
  --cohort-index 0 \
  --format tsv
```

The capture preflight reads the retained universe snapshot, checks per-cohort
coverage, and fails closed when membership or evidence is inconsistent. The
store is keyed by exact request identity, so re-run after a partial capture and
never mix cohorts from different stamps.

## 4. Verify before evaluating

1. **Session continuity.** Confirm every retained calendar session in the
   requested range is present for a completed symbol; missing sessions fail
   that symbol only.
2. **Adjusted basis.** Confirm the adjusted store and the session cache both
   report the same provider, price basis, and volume basis. Never mix raw and
   adjusted closes.
3. **Corporate actions.** Confirm retained corporate-action evidence covers the
   range. An unexplained adjusted/unadjusted splice is a data defect, not a
   signal.
4. **Membership identity.** Record the exact universe snapshot used. A current
   Nifty 200 list is not a historical membership list; tag any evaluation that
   uses a current list as current-membership-only.
5. **Determinism.** Re-run the evaluator against the same store and confirm the
   same trade set, because the evaluator is zero-look-ahead and deterministic.

Example evaluation after verification:

```bash
python -m swing_trading_ai_assistant.historical_evaluation.walkforward_eval \
  --storage-root "$SWING_STORAGE_ROOT" \
  --split-date 2025-07-01 \
  --target-r 3.0 \
  --max-hold 40 \
  --max-slots 10 \
  --risk-per-trade 1.0 \
  --trailing-ema 20 \
  --output table
```

## 5. What this workflow does not establish

- It does not create historical index membership. Retain each official
  rebalance snapshot when it is published; a later reconstruction is not
  point-in-time evidence.
- It does not repair provider gaps, fabricate corporate actions, or promote a
  shorter sample into a longer-cycle claim.
- It does not promote `vcp_tight_20d` or `leadership_60d_ext15` into a strict
  policy. A full multi-year, multi-regime pass remains required before that
  promotion, and the existing 14-month single-cycle result stays explicitly
  labelled as such.
- It does not place orders, size live capital, or assert target prices.
