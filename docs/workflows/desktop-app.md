# Desktop research browser

Status: **Phase 3A coverage and query action launcher**. The app browses retained facts,
runs a fixed allowlist of repository commands after an explicit click, and never
recomputes research, contacts a provider directly, or places orders.

Governing PRD: `docs/prd/2026-12-01-desktop-gpui-app-prd.md`
Governing plans: `docs/plans/89-desktop-research-browser.md`,
`docs/plans/90-desktop-daily-research.md`

## What it is

A native Rust + GPUI window over the retained session artifacts in
`~/SwingTradingAIAssistantData/daily-scan/`. It lists past sessions, renders the
pass-report facts, opens a per-stock dossier, exports the displayed facts, and
adds a date-based **Daily research** workspace with Pre-market, Main scan,
Post-market and Custom views.

Phase 2 adds:

- explicit run state, source session, timestamps and exit code per view;
- **Generate now** for the fixed commands below;
- app-owned `desktop-watchlist@v1` with add, remove and reorder;
- `premarket-brief@v1` at `daily-scan/desktop/premarket-<date>.json`;
- read-only systemd timer status and a confirmed repository installer action;
- bounded `desktop-run-history@v1` app state.

The app still makes no target, ranking, advice, position-size, order or GTT
claim.

## Home

The app opens on a presentation-only **Home** overview. It shows the latest
completed-session stats, candidates and the app watchlist, data health, a
**Reports** section, Daily research/timer links, and explicit
`NOT_IMPLEMENTED`/`UNAVAILABLE` panels for global macro, news/events, FII/DII
and fundamentals. Every market fact is copied from a retained CLI artifact;
Home does not calculate, infer or invent a value. Reports is a section and
navigation target, not the default surface. The session dashboard, Daily
research, dossier and report views remain available.

It reads:

- `scan-<date>.json`
- `analysis-<date>.json`
- `research-<date>.json`
- `breadth-<date>.json`
- `lifecycle-<date>.json`
- `benchmark-freshness-<date>.json`
- `report-<date>.md`

The reader pins `gpui-kit = "=0.12.0"` and keeps all GPUI code in
`desktop/crates/swing-desktop`; `swing-core` has no display dependency.

## Build and run

Linux packages (Ubuntu 24.04 / WSL2):

```bash
sudo apt-get update
sudo apt-get install -y \
  libxkbcommon-dev libxkbcommon-x11-dev \
  libwayland-dev libx11-dev libx11-xcb-dev \
  libfontconfig1-dev libfreetype6-dev
```

Build:

```bash
cd desktop
cargo build -p swing-desktop
```

Run on a real desktop session or WSLg:

```bash
DISPLAY=:0 cargo run -p swing-desktop
# or, under WSLg:
desktop/run-wslg.sh
```

Open one stock dossier at startup:

```bash
cargo run -p swing-desktop -- --symbol INDUSINDBK
```

On WSL2 without WSLg, the app cannot open a window. Build and tests still work
headlessly; visual verification requires a display server.

## Configuration

Environment variables:

| Variable | Default |
|---|---|
| `SWING_DESKTOP_STORAGE_ROOT` | `~/SwingTradingAIAssistantData` |
| `SWING_DESKTOP_EXPORT_DIR` | `~/Documents/SwingResearchExports` |
| `SWING_DESKTOP_CONFIG_DIR` | `${XDG_CONFIG_HOME:-~/.config}/swing-research` |
| `SWING_MARKET_DATA_BIN` | `<repo>/.venv/bin/market-data` |
| `SWING_DESKTOP_REPO` | repository root inferred from the build tree |
| `SWING_DESKTOP_WATCHLIST_FILE` | `<config>/watchlist.json` |

App state lives outside the research store:

- `watchlist.json` — `desktop-watchlist@v1`, 0–50 unique symbols, user order;
- `run-history.json` — `desktop-run-history@v1`, newest 200 attempts.

Both files are owner-only (`0600`) and their directory is `0700`. Writes use a
same-directory temporary file and rename; symlinked targets are refused.

The storage root must be absolute and owner-owned. On Unix, the root owner UID
must match the current effective UID; a foreign-owned root is refused. A root
with group/world permission bits is shown as a warning and blocks exports into
that root. Exported files are created with mode `0600` through a same-directory
temporary file and rename; symlinked export files or CSV bundle directories are
refused.

The runner does not copy ambient credentials into logs. It passes a reduced
environment (`PATH`, `HOME`, `LANG`, `LC_ALL`, `TZ`, the storage root and the
explicit Doppler scope names); the after-close script obtains provider
credentials through its own `doppler run` step. No shell is used and no
arbitrary command is accepted.

## Daily research commands

Daily research uses only these commands:

| View | Command |
|---|---|
| Pre-market | `market-data premarket-brief --storage-root ROOT --for-session YYYY-MM-DD [--watchlist-file FILE] --output json` |
| Main scan / Post-market | `scripts/daily_after_close_scan.sh` |
| Custom | `market-data research-run-current --symbol SYM --storage-root ROOT --output json` |
| Timer install | `scripts/install_research_schedule.sh` |

Main scan and Post-market are two views of the same after-close run. Manual
generation follows the same-day windows:

- **Pre-market:** current IST day, at or after **06:00 IST**. The 08:30 timer
  generates it automatically from the latest retained completed-session pass;
  manual generation is also supported.
- **Main scan:** current IST day, at or after **16:45 IST**. Capture is the
  first stage of the same pass and research targets **17:30 IST**.
- **Post-market:** view available at or after **17:30 IST**, but generation
  requires today's completed scan; otherwise it reports that the regular scan
  runs at 16:45.
- **Custom:** not date- or time-gated.
- **Past dates:** Pre-market and Post-market are blocked; a missed regular
  session is the Phase 3 gap-fill path and is shown as unavailable until that
  path exists. Future dates are blocked.

The sidebar always includes today, even before its first scan, and selects it
by default while the Daily workspace is open. Selecting any sidebar session
also sets the Daily workspace date. Each run has a 65-minute timeout, 1 MiB
stdout and 256 KiB stderr caps, explicit cancellation, and no automatic retry.

Pre-market is a projection of the latest completed session strictly before the
selected day. It uses retained scan, analysis, report, breadth, lifecycle and
benchmark facts, and the watchlist close direction from the latest two retained
adjusted-daily bars. It never reads a live or pre-open price. Global markets,
FII/DII, news sentiment and fundamentals remain explicit `NOT_IMPLEMENTED`
families.

## Actions (Phase 3)

Phase 3A adds the Coverage and Query tabs. Each builds exactly one fixed
argument vector and uses no shell:

```text
market-data coverage --segment NSE_EQ --from YYYY-MM-DD --to YYYY-MM-DD --storage-root ROOT --output json (--symbols LIST | --universe nifty50-current)
market-data query --segment NSE_EQ --from YYYY-MM-DD --to YYYY-MM-DD --storage-root ROOT --output json (--symbols LIST | --universe nifty50-current) --timeframe TF --fields FIELDS --max-rows N
```

Both commands read retained data only; the CLI reports
`provider_attempt_count: 0`. The desktop accepts the public `NSE_EQ` segment, a
date range from **2022-01-01** with at most **12 months**, and either **1–50**
symbols or the retained `nifty50-current` universe. Query also accepts a
documented timeframe (`1m`, `3m`, `5m`, `15m`, `30m`, `1h`, `1d`), a non-empty
subset of `ts,open,high,low,close,volume` in canonical order, and a row bound
that respects the CLI's **10,000** public cap, **366** daily-row cap and
**5,000** rows across the batch. Invalid input fails before spawn.

At run start the app records and displays the resolved executable, the exact
argument vector with the storage root redacted as `<storage-root>` and the home
directory as `~`, the start time, and the command label. The result keeps the
same command identity and shows the failure reason, exit code, elapsed time and
bounded stdout/stderr. Every command uses the same bounded runner as the Daily
workspace: 65-minute timeout, 1 MiB stdout and 256 KiB stderr caps, and explicit
cancellation. The desktop does not parse or recompute the CLI result, contact a
provider directly or change the scan/watchlist. `UNAVAILABLE`, `request_invalid`
and other CLI outcomes are displayed as returned.

The watchlist-screen launcher is deferred to the explicit scan/research slice:
`watchlist-screen-current` may contact the official calendar/mapping and
BharatStock price sources and retain evidence even without a refresh flag, so it
is not read-only under the 3A boundary. It will need its provider effects shown
and confirmed before it can run from the desktop.

## Reports

Published reports are rendered with the UI kit Markdown view (headings,
paragraphs, lists, emphasis and tables). Rendering is display-only; no research
fact is recomputed. The left session list selects the report date: while the
Reports screen is open, selecting a date updates the report and stays on
Reports. A missing report for the selected date remains an explicit
availability notice.

## Timers

The repository installer owns the units; the app only shows status and runs the
installer after a second confirmation click.

| Unit | Schedule |
|---|---|
| `swing-daily-scan.timer` | daily 16:45 IST, with in-script weekend/holiday checks; capture first, research target 17:30 IST |
| `swing-premarket.timer` | daily 08:30 IST projection of the latest completed after-close pass |
| `swing-data-capture.timer` | separate 20:00 head start only; retained for rollback, disabled. Capture still runs inside the 16:45 pass. |

Install or verify:

```bash
scripts/install_research_schedule.sh
scripts/install_research_schedule.sh --check
scripts/install_research_schedule.sh --status
```

A closed day exits `4` from the CLI and is recorded as
`SKIPPED_NON_TRADING_DAY`; the pre-market wrapper treats that as a successful
decision, not a unit failure.

Both timer wrappers run `scripts/ensure_local_environment.sh` before their CLI.
Besides rebuilding a moved `.venv`, that preflight removes group/other write
bits from runtime source files created by a `umask 002` checkout and logs the
repair. It never changes source content or runtime-identity manifests, and it
stops on a symlinked, hard-linked, or foreign-owned source path. A missing
preflight blocks the run instead of being silently skipped.

## Export

- **JSON** — one `swing-research-<session>.json` file with the full view model,
  artifact basenames, raw-file SHA-256 receipts, and the boundary text.
- **Markdown** — one `swing-research-<session>.md` file with the session summary,
  candidates, 8-gate matrix, research watchlist, progress, breadth, data quality,
  evidence, unavailable capabilities, and boundary.
- **CSV** — a mode `0700` `swing-research-<session>-csv/` directory with
  `candidates.csv`, `gates.csv`, `progress.csv`, `evidence.csv`, and
  `availability.csv`; files are mode `0600`. The availability table states each
  optional artifact's status and reason, so header-only tables are not mistaken
  for zero results.

The first click on an existing target reports the conflict; the second click
confirms overwrite. Exports contain basenames only, never absolute private paths
or environment values.

## Presentation rules

- PASS/FAIL/PEND/UNAV are copied from `swing-analysis-policy@v1`. No gate is
  inferred.
- Numbers are displayed as the artifact's exact strings.
- `UNKNOWN` is not neutral.
- The research tier is provisional; it is not a strict finalist or a
  recommendation.
- `market_regime` and breadth are scanned-member cohort facts, not an index or
  global macro.
- Fundamentals, FII/DII, global macro, and news sentiment are shown as
  `NOT_IMPLEMENTED` / `DEFERRED`, never as zeroes or neutral values.
- The app makes no target, ranking, return, or advice claim.

## Tests

```bash
cd desktop
cargo fmt --all --check
cargo clippy -p swing-core -p swing-desktop --all-targets -- -D warnings
cargo test -p swing-core
cargo test -p swing-desktop
```

Python tests cover `premarket-brief` generation, blocked and skipped states,
identity mismatch, duplicate keys, symlinks, watchlist bounds, non-trading days,
retained bar direction and event context:

```bash
.venv/bin/pytest tests/market_data/test_premarket_brief.py
```

`swing-core` tests use synthetic JSON only. No retained market data or account
data is committed. The `swing-desktop` tests use GPUI's headless harness: they
render the dashboard and daily workspace, click a candidate, switch views, and
write a JSON export without opening a desktop window.

## Troubleshooting

| Symptom | Cause | Action |
|---|---|---|
| `Could not open the storage root` | Path missing, not absolute, or not a directory | Set `SWING_DESKTOP_STORAGE_ROOT` to the owner-private root |
| `storage root permissions are 0755` | Root is group/world-readable | `chmod 0700 <root>` |
| `storage root is owned by uid ...` | Root belongs to another user | Point the app at the owner-owned root |
| Export directory has mode `0755` | Shared/legacy export directory | `chmod 0700 <export dir>` or choose a new directory |
| `analysis identity mismatch` | The analysis file belongs to a different scan | Regenerate the pair; the app will not display the mismatched values |
| `unsupported schema` | A newer artifact contract | Update the app and its explicit schema allowlist |
| `libxkbcommon-x11` link error | Missing Linux package | Install `libxkbcommon-x11-dev` |
| App exits without a window | No `DISPLAY` / `WAYLAND_DISPLAY` | Run under WSLg or a desktop session |
| `Command was not started: required executable is missing` | `.venv` absent or moved | Run `scripts/ensure_local_environment.sh`, or set `SWING_MARKET_DATA_BIN` |
| Pre-market shows `BLOCKED` | No prior scan/analysis or identity mismatch | Run the after-close pass; the app never falls back to another session |
| Pre-market shows `SKIPPED_NON_TRADING_DAY` | Retained calendar says the day is closed | Expected; the artifact records the decision |

## Later phases

Phase 3A adds the read-only coverage and query launcher. Later Phase 3 slices
add the explicit scan/research launcher (including watchlist-screen with its
provider effects disclosed), downloads, comparison and progress/cancellation. Phase 4 adds read-only
portfolio and data health. Phase 5 adds paper/evaluation. Phase 6 is separately
governed analytics for fundamentals, FII/DII, global market, and news/sentiment.
See PRD sections 6.7–6.13 and Plan 90.
