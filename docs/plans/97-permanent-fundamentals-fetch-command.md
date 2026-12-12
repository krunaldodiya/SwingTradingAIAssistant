# Plan 97: Permanent Fundamentals Fetch Command (Phase 1A Slice 1)

Status: **FROZEN for implementation 2026-12-12** (owner approved Plan 96
findings and directed the permanent command as the next slice). Tracking
Issue: [#537](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/537).
Base: `main` @ `ff78c32` (Plan 96 findings merged via PR #536).
Risk tier: **R3** (dual independent review; hosted CI).
Governing: long-term PRD §3/§9 Phase 1A; Plan 96 findings (endpoint
behaviour, cadence, gaps). Plan 95 swing/fundamentals decoupling remains
test-enforced — nothing here may be imported by swing modules.

## Plain summary for the owner (read this first)

The sample check used a throwaway tool. This slice builds the **permanent**
version: one proper command that fetches a company's official reports from
NSE and saves them safely. Run it any time, for any company, no new tool
needed. It saves raw reports only — reading numbers out of them (the big
storage) is the next task. Tests use fake exchange answers, never live
internet, so checks are fast and always give the same result.

## Outcome

A permanent, tested `fundamentals` CLI that, for a requested symbol:

1. fetches the Quarterly and/or Annual financial-results list payloads from
   the official NSE endpoint (`symbol=` parameter);
2. **fail-closed validates** that every returned record belongs to the
   requested symbol (the `sym=`-ignored lesson from Plan 96);
3. fetches the XBRL payload for the latest N distinct periods per kind
   (default 8) from allowlisted NSE archives hosts only;
4. stores raw bytes immutably (content-addressed list snapshots;
   `seqNumber`-named XBRL files) with a sha256 manifest, idempotent on
   re-run (same bytes = already present, different bytes under one seq =
   typed conflict, never silent overwrite);
5. reports per-item outcomes (stored / already-present / failed with code)
   as JSON on stdout; typed failures on stderr with fixed tokens.

## Scope

### In scope

- New package `swing_trading_ai_assistant.fundamentals`:
  - `fetch.py` — fetch service over the existing injectable
    `market_data.http.HttpTransport` protocol (no new HTTP stack);
  - `cli.py` — argparse adapter (`fetch` subcommand) with injectable
    transport for tests;
  - `entrypoints/fundamentals.py` — thin console bootstrap (sanitized
    `internal_error` boundary, matching existing entrypoints);
  - `pyproject.toml`: register `fundamentals` console script.
- Retention v1: explicit `--out-dir` raw evidence layout
  (`<SYMBOL>/lists/<Kind>-<sha12>.json`, `<SYMBOL>/xbrl/<seqNumber>.xml`,
  `<SYMBOL>/fetch-manifest.json`).
- Tests-first (`tests/fundamentals/`): fake transport with recorded-shape
  payloads — happy path, idempotent re-run, symbol-mismatch fail-closed,
  disallowed XBRL host recorded (not fetched), XBRL HTTP failure recorded
  per-item, invalid symbol rejected before any network call.
- One live smoke (manual evidence, not a test): single symbol, small
  `--max-periods`, output under the cache evidence area; command + counts
  recorded in the PR.

### Out of scope

- XBRL parsing, financial-statement models, PIT store schema (next slice).
- `StorageRootLease`/private-data-root integration: retention v1 uses the
  explicit out-dir behind the same service interface; lease integration is
  decided in the store slice. (Deliberate KISS/YAGNI cut, recorded here.)
- Corporate-actions fetch/build; Reg 31 / TRI (Phase 1B).
- Scheduled/automatic fetching (timer) — command is on-demand; scheduling
  is a later approved slice.
- Any swing-module change; any web-repo change.

## Design decisions (summary)

- **Reuse, don't duplicate (DRY):** transport, bounded bodies, redirect
  handling and User-Agent come from `market_data.http`. The fetch service
  depends on the `HttpTransport` protocol only.
- **Fail-closed identity:** returned-symbol mismatch aborts that symbol
  with a typed code before any XBRL fetch (Plan 96 lesson).
- **Allowlist by host:** XBRL URLs must be `https` on
  `nsearchives.nseindia.in` / `nsearchives.nseindia.com`; anything else is
  a recorded per-item failure, never fetched.
- **Immutable raw storage:** content/seq naming + sha256 manifest;
  conflicts are typed errors, never overwrites.
- **CLI contract:** success summary JSON on stdout (exit 0 only when zero
  item failures); typed fetch failures exit 3 with the code token on
  stderr; unexpected defects exit 2 `internal_error` (entrypoint boundary).

## Acceptance evidence

- RED→GREEN recorded for the test list above (zero live network in tests).
- Focused suites green (`tests/fundamentals/`, Plan 95 guardrail test);
  ruff + pyright clean on touched files; manifest-digest tests refreshed
  if the new entrypoint is bound (run and record).
- Live smoke evidence (one symbol) recorded in PR — output counts/files,
  no raw payloads committed.
- Independent dual review (R3) on exact head; hosted CI green; PR-only merge.

## Risks and truthful gaps

- NSE endpoint behaviour can drift (Plan 96 saw ignored parameters and a
  dead XBRL link) → strict response validation + per-item failure recording;
  drift surfaces as typed failures, never silent wrong data.
- Insurer results are not on this endpoint (Plan 96 gap) → this command
  will honestly return zero records for such symbols; the announcements/PDF
  path is a separate later decision. v1 does not fake insurer coverage.
- Explicit out-dir retention is not yet lease-integrated private storage →
  acceptable for fetch v1 (raw evidence only, no secrets); store slice
  migrates retention behind the same service interface.
