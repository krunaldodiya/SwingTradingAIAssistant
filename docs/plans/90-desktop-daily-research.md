# Plan 90: Desktop Daily Research Sessions and Watchlist — Phase 2

Status: **Implemented — awaiting exact-tree review and hosted CI**
Date: 2026-12-01
Owner: repository owner
Governing PRD: `docs/prd/2026-12-01-desktop-gpui-app-prd.md` (6.6, 6.8, Phase 2)
Predecessor: `docs/plans/89-desktop-research-browser.md` (merged PR #459)
Risk tier: **R3** (new subprocess execution surface, owner-private persistence, and
read-only projections of retained evidence; no provider call, broker effect,
ranking, advice, or target)

## Outcome

Extend the merged read-only desktop browser into a daily research workspace:

- one date-based workspace with **Pre-market**, **Main scan**, **Post-market**,
  and **Custom** views;
- explicit run state, source session, timestamps, exit code, and failure reason
  for every view;
- **Generate now** for each view using fixed, allowlisted commands;
- an app-owned watchlist (`desktop-watchlist@v1`) with add, remove and reorder;
- the new deterministic `market-data premarket-brief` projection
  (`premarket-brief@v1`);
- app-visible OS timer status for the pre-market and after-close units, with an
  explicit confirmation before running the repository installer.

The CLI and retained artifacts remain the source of truth. No research fact is
recomputed in the desktop app.

## Scope

### In scope

- Python: `market_data premarket-brief` subcommand and a new
  `premarket_brief.py` module with strict input, artifact and identity
  validation; atomic owner-only output at
  `daily-scan/desktop/premarket-<date>.json`.
- Python tests for generated, blocked, skipped, malformed, identity-mismatch,
  watchlist-direction, and path-safety outcomes.
- Rust `swing-core`: `desktop-watchlist@v1` store and `desktop-run-history@v1`
  store (with source identity); both atomic, owner-only, bounded and tested.
- Rust `swing-desktop`: Daily workspace screen, four tabs, date navigation,
  Generate Now, run states/history (including source identity), watchlist
  editor, timer status with last exit, and confirmed installer action.
- `scripts/systemd/swing-premarket.{service,timer}` plus installer support and
  status/verification integration.
- Hosted gates: existing Python quality/CI and Rust desktop workflow; focused
  Python tests pass under the repository coverage gate.
- Operator documentation updates in `docs/workflows/desktop-app.md`.

### Out of scope

- Live quotes, pre-open prices, provider calls, retries, or new indicators.
- Global markets, FII/DII, news sentiment, fundamentals (explicit unavailable
  panels only).
- Direct execution of arbitrary commands; only the fixed allowlist below.
- Broker orders, targets, rankings, position sizing, GTT mutation.
- Phase 3 comparison/download launchers, Phase 4 portfolio, Phase 5 paper/G09,
  Phase 6 governed analytics.
- Editing systemd unit text from the app; the app only runs the repository
  installer after explicit confirmation.

## Command allowlist

The desktop runner may execute only these exact commands, with paths resolved
from the app configuration and the repository root:

| View | Command |
|---|---|
| Pre-market | `market-data premarket-brief --storage-root ROOT --for-session YYYY-MM-DD [--watchlist-file FILE] --output json` |
| Main scan / Post-market | `scripts/daily_after_close_scan.sh` |
| Custom | `market-data research-run-current --symbol SYM --storage-root ROOT --contract-version v2 --output json` |
| Timer install | `scripts/install_research_schedule.sh` |

No shell is used. Arguments are passed as an argument vector. The environment
is reduced to `PATH`, `HOME`, `LANG`, `LC_ALL`, `TZ`, the storage root and the
explicitly required provider scope variables; no ambient secrets are copied
into logs. Output is bounded (1 MiB stdout, 256 KiB stderr, 65-minute timeout)
and never retried automatically.

## `premarket-brief@v1`

Output:

```json
{
  "schema": "premarket-brief@v1",
  "status": "GENERATED | BLOCKED | SKIPPED_NON_TRADING_DAY",
  "reason": null,
  "for_session": "YYYY-MM-DD",
  "as_of_session": "YYYY-MM-DD | null",
  "latest_completed_session": "YYYY-MM-DD | null",
  "prior_context": {
    "scan": {"availability": "...", "file": "...", "raw_file_sha256": "...", "schema": "...", "facts": {}},
    "analysis": {"availability": "...", "...": "..."},
    "report": {"availability": "...", "...": "..."},
    "breadth": {"availability": "...", "...": "..."},
    "lifecycle": {"availability": "...", "...": "..."},
    "benchmark": {"availability": "...", "...": "..."}
  },
  "watchlist": {
    "availability": "AVAILABLE | NOT_CONFIGURED | INVALID",
    "symbols": [{"symbol": "...", "direction": "UP | DOWN | UNCHANGED | UNAVAILABLE", "prior_session": "...", "previous_session": "...", "close": "...", "previous_close": "...", "source_file": "...", "source_sha256": "..."}]
  },
  "event_context": {
    "corporate_actions": {"availability": "...", "events": []},
    "notices": {"availability": "...", "notices": []}
  },
  "unavailable_families": [
    {"family": "GLOBAL_MARKETS", "status": "NOT_IMPLEMENTED", "reason": "..."},
    {"family": "FII_DII", "status": "NOT_IMPLEMENTED", "reason": "..."},
    {"family": "NEWS_SENTIMENT", "status": "NOT_IMPLEMENTED", "reason": "..."},
    {"family": "FUNDAMENTALS", "status": "NOT_IMPLEMENTED", "reason": "..."}
  ],
  "limitations": ["..."],
  "generated_at": "RFC3339",
  "runtime_code_identity_sha256": "..."
}
```

Rules:

1. `for_session` must be a real date. If the retained calendar says it is not
   a trading day, write `SKIPPED_NON_TRADING_DAY` and exit 4.
2. If calendar coverage is absent, or no prior completed session with a scan and
   analysis exists, write `BLOCKED` and exit 3. Never fall back to a different
   session.
3. Scan and analysis are required. Analysis `scan_result_identity_sha256` must
   equal the scan result identity; analysis `latest_session` must equal the
   selected prior session. Report, breadth, lifecycle and benchmark are
   optional but are identity-checked when present. Any required mismatch writes
   `BLOCKED` and exits 3.
4. Watchlist direction uses retained adjusted-daily bars only. It is the latest
   two completed sessions strictly before `for_session`; no live or pre-open
   price is read. Bar files are opened with `O_NOFOLLOW`, and a missing,
   symlinked or unreadable source produces `UNAVAILABLE`, not a fabricated value.
5. Corporate actions and event notices are projected only when already retained
   and admitted; otherwise the field records a typed absence.
6. Every JSON read is size-bounded, rejects duplicate keys and symlinks, and
   validates the exact schema. Output is written through a temporary file in an
   owner-only directory and renamed atomically.
7. `runtime_code_identity_sha256` hashes the module source files in the new
   runtime manifest.

## `desktop-watchlist@v1`

```json
{"schema": "desktop-watchlist@v1", "updated_at": "RFC3339", "symbols": ["A", "B"]}
```

- 0–50 unique uppercase NSE symbols; order is the user's order.
- Stored beside the app config, not inside `daily-scan`.
- Writes are atomic, owner-only, reject symlinks, and preserve the previous
  file on any validation failure.
- The app shows the explicit difference between "my watchlist" and the scan's
  `RESEARCH_WATCH` tier.

## `desktop-run-history@v1`

Bounded app state (200 most recent attempts) recording view, requested day,
state, started/finished times, exit code, executable basename, artifact path,
source identity and failure reason. The UI shows the finished time, source
identity and artifact path beneath each row. It is app state, not a research claim, and never substitutes for
the retained artifact.

## Run states

`NOT_GENERATED`, `QUEUED`, `RUNNING`, `GENERATED`, `GENERATED_STALE`, `FAILED`,
`BLOCKED`, `SKIPPED_NON_TRADING_DAY`.

- `GENERATED`: the view's artifact exists for the requested day and its source
  session matches.
- `GENERATED_STALE`: an older session is shown because the requested day has no
  exact artifact; the UI names the source session.
- `FAILED`: the command exited non-zero and stderr/stdout are bounded and shown.
- `BLOCKED`: a required prerequisite or identity failed.
- `SKIPPED_NON_TRADING_DAY`: the retained calendar says the day is closed.

## Timer contract

> **2026-12-11 update:** the 08:30 pre-market projection timer is active and
> generates each session's brief from the latest completed after-close pass.
> The primary research timer remains `swing-daily-scan.timer` at 16:45 IST;
> capture is its first stage and the research target is 17:30 IST. The 20:00
> capture head start remains retired and disabled for rollback.

- `swing-premarket.timer`: daily 08:30 IST pre-market projection of the
  latest completed after-close pass.
- `swing-daily-scan.timer`: daily 16:45 IST, `Persistent=true`, runs capture
  and the after-close research pass.
- `scripts/install_research_schedule.sh` installs/verifies the units, keeps the
  retired timers disabled, and never enables two competing research schedules.
- The app reads `systemctl --user` unit state, next/last trigger and the last
  exit (`ExecMainStatus`/`Result`); it never edits units. Installation requires
  a second explicit click.

## Acceptance evidence

- New Python tests cover generated, blocked, skipped, identity mismatch,
  malformed schema, duplicate keys, path traversal, oversized artifact, missing
  bars, watchlist invalid/max-50, and non-trading day.
- Rust tests cover watchlist CRUD/reorder/bounds/atomic failure, run-history
  bounds, command allowlist construction, and UI run-state rendering.
- `cargo fmt --check`, clippy `-D warnings`, core/desktop tests, Python focused
  tests, full coverage gate, and hosted CI pass on the exact candidate tree.
- One functional/domain and one security/privacy/provenance review approve the
  exact tree.
- WSLg visual check: four tabs, titlebar, scrolling, watchlist, generate/failure
  states and timer panel.

## Non-goals and truthful gaps

- Pre-market remains a projection of prior completed-session facts. The UI
  states that it is not a live quote or a pre-open prediction.
- Global markets, FII/DII, news sentiment and fundamentals stay explicit
  `NOT_IMPLEMENTED` panels.
- No ranking, target, advice, position size, order, or GTT action is added.

## Verification

Local evidence on the candidate tree:

- `pytest tests/market_data/test_premarket_brief.py` — 20 passed, including
  generated, blocked, skipped, duplicate-key, symlink, identity-mismatch,
  watchlist, bar-direction, event-context and path-safety cases.
- `pytest tests/test_premarket_runner.py` — the wrapper maps exit 4 to a
  successful closed-day decision and propagates exit 3.
- `pytest tests/test_research_schedule_installer.py` and
  `tests/test_scan_ledger_entry.py` — the pre-market units are installed,
  verified and tracked.
- `cargo test -p swing-core -p swing-desktop` — watchlist/store/history,
  command allowlist, bounded output, timeout, cancellation, daily workspace,
  custom-source and Generate-Now headless tests pass.
- `cargo fmt --all --check` and
  `cargo clippy -p swing-core -p swing-desktop --all-targets -- -D warnings`.
- WSLg manual check: Daily research opens first, four tabs render, pre-market
  artifact displays prior context, prior candidate/research-watch status,
  watchlist direction, event context and explicit gaps; the titlebar controls
  remain at the top right.
- Scroll correction: the custom up/down handlers now use GPUI's negative
  offset convention. The headless daily-workspace test asserts that down moves
  the viewport and up returns it to zero; WSLg shows the watchlist, timers and
  run history after scrolling.

## Review corrections

- Custom research now invokes the v2 contract, which carries the actual retained
  source session; the view shows it and marks a selected-day mismatch stale.
- Timer status includes the last exit (`ExecMainStatus`/`Result`).
- Run history records and displays the source identity.
- Corrupt or unsupported scan/analysis artifacts are `FAILED`, not `GENERATED`.
- Watchlist parquet reads are no-follow; the premarket brief rejects symlinked or
  unreadable bar sources.
- `market_data/runtime_identity_manifest.py` now includes
  `premarket_brief.py` and every current package source digest exactly.
