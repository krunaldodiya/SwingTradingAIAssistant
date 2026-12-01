# Desktop research browser

Status: **Phase 1 read-only application**. The desktop app does not run research,
recompute facts, contact a provider, or place orders.

Governing PRD: `docs/prd/2026-12-01-desktop-gpui-app-prd.md`
Governing plan: `docs/plans/89-desktop-research-browser.md`

## What it is

A native Rust + GPUI window over the retained session artifacts in
`~/SwingTradingAIAssistantData/daily-scan/`. It lists past sessions, renders the
pass-report facts, opens a per-stock dossier, and exports the displayed facts.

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

Environment variables (Phase 1):

| Variable | Default |
|---|---|
| `SWING_DESKTOP_STORAGE_ROOT` | `~/SwingTradingAIAssistantData` |
| `SWING_DESKTOP_EXPORT_DIR` | `~/Documents/SwingResearchExports` |

The storage root must be absolute and owner-owned. On Unix, the root owner UID
must match the current effective UID; a foreign-owned root is refused. A root
with group/world permission bits is shown as a warning and blocks exports into
that root. Exported files are created with mode `0600` through a same-directory
temporary file and rename; symlinked export files or CSV bundle directories are
refused.

No credential variable is read by the app. Phase 1 never invokes the CLI.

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

`swing-core` tests use synthetic JSON only. No retained market data or account
data is committed. The `swing-desktop` tests use GPUI's headless harness: they
render the real dashboard, click a candidate, open the dossier, switch to the
published report, and write a JSON export without opening a desktop window.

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

## Later phases

Phase 2 adds CLI subprocess actions and data download. Phase 3 adds the app
watchlist and factual watchlist screen. Phase 4 adds read-only portfolio and data
health. Phase 5 adds paper/evaluation. Phase 6 is separately governed analytics
for fundamentals, FII/DII, global market, and news/sentiment. See Plan 89.
