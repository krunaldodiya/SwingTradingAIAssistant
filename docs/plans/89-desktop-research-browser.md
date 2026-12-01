# Plan 89: Desktop Research Browser (Rust + GPUI) — Phase 1

Status: **Proposed — first read-only slice approved to start**
Date: 2026-12-01
Owner: repository owner
Tracking issue: [#457](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/457)
Governing PRD: `docs/prd/2026-12-01-desktop-gpui-app-prd.md`
Risk tier: **R3** (new delivery surface reading owner-private evidence and rendering research facts; no mutation, no network, no broker effect in Phase 1)
GPUI baseline: `gpui-kit = "=0.12.0"` (GPUI snapshot pinned by the Kit)

## Outcome

Deliver a native, read-only desktop browser for retained swing research:

- open any retained session;
- see the pass-report facts, strict 8-gate matrix, research tier,
  artifact-observed progress, breadth, and data quality;
- open one stock and see every available fact in one place;
- see explicit `NOT_IMPLEMENTED` / `DEFERRED` panels for capabilities the engine
  does not yet produce;
- export the displayed facts as JSON, Markdown, or CSV.

Phase 1 does **not** run the CLI, contact a provider, mutate a watchlist, place
an order, or recompute any research fact.

## Scope

### In scope

- `desktop/` Rust workspace with two crates:
  - `swing-core`: artifact discovery, schema validation, identity binding,
    typed view models, exports, no GPUI and no display requirement;
  - `swing-desktop`: GPUI application shell and screens.
- Synthetic fixture tests for the reader, view model, and exports.
- Session dashboard, per-stock dossier, evidence panel, and export.
- `--symbol SYM` launch flag to open one dossier directly.
- Headless GPUI interaction tests for dashboard → dossier → back, the published
  report, and export.
- Path-filtered hosted Rust gate.
- A short operator guide at `docs/workflows/desktop-app.md`.

### Out of scope

- CLI subprocess execution (Phase 2).
- Watchlist persistence and watchlist screen (Phase 3).
- Portfolio, paper tracking, G09, historical census (Phases 4–5).
- Fundamentals, FII/DII, global macro, news sentiment (Phase 6, separate
  governing analytics contracts).
- Any change to Python research logic or versioned contracts.

## Artifact contract

### Discovery

A **session page** exists when `scan-YYYY-MM-DD.json` is present and the date is
a real calendar date. The app lists session pages newest first. Other files are
ignored, not interpreted.

Known siblings:

| Role | File | Accepted schema |
|---|---|---|
| Scan | `scan-<date>.json` | `scan-decision-evidence-envelope@v1` wrapping `swing-trade-scan@v3`, or bare `swing-trade-scan@v3` |
| Analysis | `analysis-<date>.json` | `swing-analysis@v2` |
| Research run | `research-<date>.json` | `agent-current-research-run@v1` … `@v6` (common fields only; unknown fields ignored) |
| Breadth | `breadth-<date>.json` | `market-breadth-trend@v1` |
| Lifecycle | `lifecycle-<date>.json` | `swing-lifecycle@v1` |
| Benchmark freshness | `benchmark-freshness-<date>.json` | `benchmark-freshness@v1` |
| Published report | `report-<date>.md` | Markdown; displayed as published, never parsed for facts |
| Paper tracking (later) | `paper-tracking-<date>.json` | `paper-tracking-report@v1` |

### Identity binding

The reader verifies, fail-closed:

1. `analysis.scan_result_identity_sha256 == scan.scan.result_identity_sha256`
2. `analysis.report_identity_sha256` is present and non-empty.
3. `lifecycle.scan_result_identity_sha256 == scan.scan.result_identity_sha256`
4. `lifecycle.analysis_report_identity_sha256 == analysis.report_identity_sha256`
5. `breadth.window.last == analysis.latest_session` when both are present.
6. `benchmark.expected_session == analysis.latest_session` when both are present.

A mismatch makes the **dependent** artifact unavailable with
`IDENTITY_MISMATCH`. Independent artifacts remain viewable. The dashboard shows
the mismatch prominently. No value from a mismatched artifact is displayed as
current.

### Availability states

Every optional artifact and every requested fact is one of:

```text
AVAILABLE
MISSING
UNSUPPORTED_SCHEMA
CORRUPT
IDENTITY_MISMATCH
OVERSIZED
INSECURE_PATH
NOT_IMPLEMENTED
DEFERRED
```

`NOT_IMPLEMENTED` and `DEFERRED` are product states, not parse failures. They
must name the missing capability and its governing record.

### Numeric fidelity

Artifact numbers are frequently strings with intentional precision (`"950"`,
`"950.0"`, `"6.04x"`, `"+1.89%"`). The reader stores and displays those strings
verbatim. It does not parse them into floats for display, re-round, or
recompute percentages, ATR multiples, or risk.

The only arithmetic the app may perform is presentation-neutral counting of
already-present list items (for example, "8 of 8 gates present"). Even that count
must be labelled as an inventory count, not a research result.

### Size and path bounds

- Maximum artifact size: **16 MiB**. Larger files are `OVERSIZED`.
- Each artifact must be a regular file directly under the canonical storage
  root's `daily-scan/` directory.
- Symlinks, hard-link ambiguity, device files, and paths containing `..` are
  rejected with `INSECURE_PATH`.
- The storage root must be absolute, owner-owned, and not group/world-readable.
  A loose root is a warning; exports into it are blocked.
- JSON nesting is bounded by `serde_json`'s default recursion limit; a panic is
  caught and reported as `CORRUPT`.

### Raw-file provenance

For each loaded artifact, the reader records:

- file name (basename only);
- byte size;
- SHA-256 of the raw file;
- observed schema string.

This is file provenance, not a research identity. It must be labelled
`raw_file_sha256` so it is never confused with the artifact's canonical
`result_identity_sha256` or `report_identity_sha256`.

## View model

`swing-core` exposes one `SessionView` per session:

```text
SessionView
  session_date
  artifacts: Vec<ArtifactReceipt>
  scan: Availability<ScanView>
  analysis: Availability<AnalysisView>
  research: Availability<ResearchView>
  breadth: Availability<BreadthView>
  lifecycle: Availability<LifecycleView>
  benchmark: Availability<BenchmarkView>
  published_report: Availability<String>
  warnings: Vec<Warning>
```

### ScanView

- universe type, total/evaluated/eligible/ineligible/unknown counts;
- candidate count, priority-validated count;
- regime (uptrend %, downtrend %, cohort size);
- benchmark median return and its caveat;
- evidence handle;
- scan timestamp;
- candidates;
- other stocks (decision, failed rule, safety status, Industry, price);
- universe evidence (window, source URLs, retrieved_at).

### CandidateView

- symbol, ISIN, exchange, universe tier, decision;
- candidate summary: setup event/direction, event session, age, price, broken
  high, stop, risk/share, breakout distance, candle quality, relative strength,
  sector participation, volume analysis, invalidation condition;
- `policy` gates (8);
- `policy_decision`: disposition, decision code, causal evidence, decision
  policy, eligibility ledger, `analytical_scope`;
- `safety_eligibility` ledger;
- `optional_context`;
- `ai_guidance` allowed/forbidden claims, shown read-only with the boundary.

### AnalysisView

- latest session, policy summary, research-tier summary;
- per-member:
  - identity: symbol, ISIN, exchange, analysis identity;
  - ATR20/ATR%;
  - volume: event volume, prior average/median, prior sessions, ratio;
  - weekly: trend, 20-week average, last week close, above-average flag;
  - retest: state, sessions after event, last close, low since event;
  - demand zone: low/high/kind/origin/tested-after-event;
  - levels: broken high, display stop, structural stop and source, risk/share,
    risk ATR, extension ATR, nearest support/resistance, distance ATR, full
    clusters;
  - policy: all gates, failed gates;
  - research tier: tier, mode, hard gates, soft gates, weak gates, flags;
  - history: first/last session, sessions;
  - provider history: request count, response SHA-256s, retrieved_at;
  - flags.

### Gate matrix

The dashboard has a fixed 8-column matrix in policy order:

```text
ATR | VOL | CANDLE | RETEST | WEEKLY | DEMAND | EXT | RISK
```

- Status tokens: `PASS`, `FAIL`, `PEND`, `UNAV`.
- Missing gate: `UNAV` with reason `NOT_PRESENT_IN_ARTIFACT`.
- Unknown status string: `UNAV` with reason `UNRECOGNIZED_STATUS: <value>`.
- No gate is inferred from another gate, from the tier, or from the outcome.
- Research-tier-only gates such as `RISK_WITHIN_3_5_ATR` are shown in the tier
  panel, not inserted into the strict 8-gate matrix.

### Research tier panel

- tier (`RESEARCH_QUALIFIED`, `RESEARCH_WATCH`, `NOT_QUALIFIED`,
  `INSUFFICIENT`);
- mode (`PROVISIONAL_RESEARCH`);
- hard gates with kind/status/observed/requirement;
- soft gates with strength;
- weak soft gates and flags;
- the boundary text: "Provisional research tier; not a strict finalist or a
  recommendation."

### Artifact-observed progress

- join scan candidate and analysis member by symbol; verify ISIN when both are
  present;
- show latest close, broken high, vs-level percentage, display stop, stop ATR,
  retest state, age, nearest resistance, resistance ATR;
- if a field is absent, show `—` plus the missing reason;
- never compute a new percentage or ATR multiple;
- keep the exact disclaimer: no entry price, position, P&L, or performance claim.

### Sector / volume / price action

- Sector: Industry name, candidate count, total stocks, participation rate,
  peers. Label: "Industry participation in the scanned cohort."
- Volume: event volume, prior 20-session average and median, RVOL, expansion
  flag. Preserve the artifact's ratio string.
- Price action/SMC: structure state, trend, BOS/CHoCH, broken high, demand zone,
  extension, structural stop, support/resistance clusters.
- Never call a level a target.

### Event & disclosure context

Available from artifacts:

- setup event (`BOS`, `CHoCH`), direction, event session;
- candidate age in completed sessions;
- safety event blackout and corporate-action rule outcomes;
- admitted event notices when the research artifact carries them;
- `analytical_scope` dispositions.

Not available:

- news sentiment, materiality scoring, NLP classification, or ranking;
- an exhaustive corporate-action feed when no admitted artifact provides it.

The panel must show `NOT_AVAILABLE` or `DEFERRED` with the exact reason. It must
not say "no news" when the truth is "news was never acquired."

### Fundamentals, flows, and global macro

These panels are intentionally present in the dossier and intentionally empty:

- **Fundamentals** — `NOT_IMPLEMENTED`. Show the recorded candidate families
  from #178 (revenue/earnings trends, profitability and operating cash flow,
  leverage/interest coverage/cash conversion, distress/audit/promoter-pledging
  changes, newly reported results, sector-appropriate valuation context) as
  *planned questions*, not values. Link to the future governed capability.
- **FII/DII and institutional flows** — `NOT_IMPLEMENTED`. No values.
- **Global market** — `NOT_IMPLEMENTED`. The existing regime/breadth is shown
  separately and labelled "scanned-member cohort breadth, not an index or global
  macro."
- **News sentiment** — `NOT_AVAILABLE` unless an admitted future artifact
  provides it.

No placeholder number, zero, dash-as-neutral, or AI-generated sentence may stand
in for a missing fact.

### Lifecycle

- stages in artifact order: `UNIVERSE`, `DATA`, `SAFETY`, `STRUCTURE`, `POLICY`,
  `CANDIDATE_ANALYSIS`, `BASKET`;
- status, observed summary, and identity per member;
- missing stage is `UNAV`, not skipped;
- lifecycle identity mismatch is surfaced as a bundle warning.

### Market context

- regime and breadth with the exact breadth caveat;
- benchmark freshness (`FRESH`/`STALE`/`UNKNOWN`) and its caveat;
- completed vs provisional labels;
- no global-macro claim.

### Evidence panel

Show:

- evidence handle (`decision_evidence_handle`);
- scan result identity, scan runtime code identity;
- analysis report identity, scan result binding, runtime code identity;
- per-member analysis identity;
- lifecycle report identity and its two bindings;
- research result identity and contract version when present;
- breadth schema and window;
- benchmark store namespace, last session, expected session, state;
- `raw_file_sha256`, bytes, and basename for every loaded artifact;
- scan timestamp, provider retrieval timestamps, research data-selection and
  evidence-known-at timestamps.

Identities are displayed as full lowercase hex. No truncation by default; a
copy button is allowed.

## Export contract

All exports are generated from the same `SessionView`; no export path reads the
files again.

### JSON

```json
{
  "schema": "swing-desktop-session-export@v1",
  "generated_at": "<injected RFC 3339 UTC>",
  "session": { "...": "SessionView" },
  "artifacts": [
    { "kind": "scan", "file": "scan-2026-11-30.json", "bytes": 82539, "sha256": "..." }
  ],
  "boundary": [
    "Every value is copied from a retained artifact.",
    "No target, recommendation, ranking, or performance claim is made.",
    "Fundamentals, FII/DII, global macro, and news sentiment are not implemented."
  ]
}
```

- Deterministic for a fixed `generated_at` and fixed inputs.
- Basenames only; no absolute owner-private paths.
- No environment variables, credentials, or CLI stderr.

### Markdown

Sections in this order:

1. Header and boundary
2. Session summary
3. Candidates
4. Strict 8-gate matrix
5. Research watchlist and artifact-observed progress
6. Market breadth and caveat
7. Data quality and warnings
8. Evidence and raw-file hashes
9. Unavailable capabilities

The Markdown export must be self-contained and readable without the app.

### CSV

CSV export writes a directory containing:

- `candidates.csv`
- `gates.csv`
- `progress.csv`
- `evidence.csv`
- `availability.csv` (kind, status, detail for every optional artifact)

Fixed column order, UTF-8, RFC 4180 quoting, no locale-dependent formatting.
The export fails if a target file exists unless the user confirms overwrite.

## CLI subprocess contract (Phase 2, frozen here)

Phase 1 implements only the types and no execution. Phase 2 enables these exact
templates:

| Action | Program | Arguments |
|---|---|---|
| Nifty scan | `signal-decisions` | `scan --storage-root <root> --nifty100\|--nifty200 --output json --retain-decision-evidence` |
| Single-stock research | `market-data` | `research-run-current --symbol <SYM> --storage-root <root> --contract-version v6 --output json` |
| Current research | `market-data` | `research-current --symbol <SYM> --storage-root <root> --output json --question <QUESTION>` |
| Watchlist screen | `market-data` | `watchlist-screen-current --symbol <SYM>... --close-direction <UP\|DOWN\|UNCHANGED> --storage-root <root> --output json` |
| Structured daily download | `equity-data-download` | `--instrument <ISIN:EXCHANGE:SYMBOL>... --start <DATE> --end <DATE> --storage-root <root>` |
| Operator minute download | `market-data` | `download --segment <SEGMENT> --from <DATE> --to <DATE> --storage-root <root> --output json --universe nifty50-current` |

Rules:

- The executable is resolved from, in order: explicit app setting, app config,
  `PATH`, then the development checkout's `.venv/bin`.
- Arguments are passed as an array. No shell, no string interpolation into a
  command line.
- User-supplied symbols and dates are validated before invocation:
  symbol `^[A-Z0-9&-]{1,20}$`, ISIN `^[A-Z]{2}[A-Z0-9]{9}[0-9]$`, date
  `YYYY-MM-DD`, segment from a fixed enum.
- Default timeout: 15 minutes for scan/download, 5 minutes for research. On
  timeout, kill the process group and report `TIMEOUT`.
- stdout cap: 32 MiB; stderr cap: 1 MiB. Overflow is `OUTPUT_LIMIT`; the app
  keeps the truncated head and says so.
- Environment is inherited. The app never stores, prints, or exports secrets.
  Logs redact values for keys matching `KEY`, `TOKEN`, `SECRET`, `PASSWORD`,
  `CREDENTIAL`.
- Exit codes are displayed with the documented meaning, not translated into
  success:
  - `0` evidence produced;
  - `1` research/no-result outcome;
  - `2` rejected/no evidence;
  - `3` partial coverage;
  - `4` unavailable;
  - `5` provider/transport failure;
  - `130` interrupted.
- After a successful scan, the app locates the new page by the retained
  `scan.result_identity_sha256` or by the newest matching `scan-<date>.json`
  mtime; it never trusts stdout alone.
- No automatic retry.

## Watchlist contract (Phase 3, frozen here)

File: `${XDG_CONFIG_HOME:-~/.config}/swing-desktop/watchlist.json`

```json
{
  "schema": "desktop-watchlist@v1",
  "symbols": ["INDUSINDBK", "POLICYBZR"],
  "updated_at": "2026-12-01T00:00:00Z"
}
```

- Mode `0600`; atomic write through a temporary file in the same directory.
- Maximum 50 symbols.
- Uppercase, deduplicated, order preserved.
- Separate from the scan's `RESEARCH_WATCH` tier; the UI labels both.
- Add any valid NSE symbol, even if it is outside the current scan universe.
- Removing a symbol never deletes research artifacts.

## Configuration (Phase 2; Phase 1 uses environment variables)

Phase 1 reads `SWING_DESKTOP_STORAGE_ROOT` and `SWING_DESKTOP_EXPORT_DIR`.
The TOML file below is the Phase 2 contract:

File: `${XDG_CONFIG_HOME:-~/.config}/swing-desktop/config.toml`

```toml
storage_root = "/home/<owner>/SwingTradingAIAssistantData"
cli_path = "/home/<owner>/WorkSpace/Code/SwingTradingAIAssistant/.venv/bin"
export_dir = "/home/<owner>/Documents"
theme = "system"          # system | light | dark
```

- Unknown keys are rejected, not ignored.
- Missing config uses defaults and does not create the file until the user saves.
- No credential fields exist.
- The config path is displayed in diagnostics.

## Repository changes

```text
desktop/
  Cargo.toml
  Cargo.lock
  rust-toolchain.toml
  crates/swing-core/
    Cargo.toml
    src/lib.rs
    src/artifacts/{mod.rs,discover.rs,read.rs,validate.rs,receipt.rs}
    src/view/{mod.rs,session.rs,candidate.rs,analysis.rs,gate.rs,evidence.rs,availability.rs}
    src/export/{mod.rs,json.rs,markdown.rs,csv.rs}
    src/cli/{mod.rs,command.rs,resolve.rs}        # Phase 2 command allowlist
    tests/{discovery.rs,validation.rs,view_model.rs,export.rs,security.rs}
    tests/                                         # generated synthetic builders only
  crates/swing-desktop/
    Cargo.toml
    src/main.rs
    src/app.rs
    src/state.rs
    src/screens/{dashboard.rs,stock.rs,evidence.rs,settings.rs}
    src/components/{gate_matrix.rs,availability.rs,data_table.rs}
```

CI:

- Add `.github/workflows/desktop.yml`, path-filtered to `desktop/**` and
  `docs/workflows/desktop-app.md`.
- Job steps on `ubuntu-24.04`:
  - install the pinned Rust toolchain;
  - install Linux build packages required by GPUI (X11, Wayland, xkbcommon,
    fontconfig, freetype; final set proven by the build spike);
  - `cargo fmt --check`;
  - `cargo clippy --all-targets --all-features -- -D warnings`;
  - `cargo test -p swing-core`;
  - `cargo test -p swing-desktop`;
  - `cargo llvm-cov -p swing-core --fail-under-lines 90`;
  - `cargo build -p swing-desktop --release`.
- Use a lean dev/release profile (`debug = 0`, `incremental = false`) to bound
  runner disk.
- Pin every action by SHA, matching the repository's existing convention.
- Keep the existing Python `quality` gate unchanged in the first desktop PR.
  A later, separately reviewed change may stop running the Python gate for
  desktop-only diffs.
- No hosted job launches the GUI; runtime visual verification is local because
  hosted runners have no display.

Documentation:

- `docs/workflows/desktop-app.md`: build, run, first-run config, storage-root
  permission check, WSLg note, export locations, troubleshooting, and the
  explicit boundary that the app does not implement fundamentals, flows, global
  macro, sentiment, advice, or execution.
- `docs/agent-usage.md`: one line in the surface table pointing to the desktop
  app as a read-only viewer, so agents do not mistake it for a research engine.
- PRD and Plan links in the Issue.

## Adversarial matrix

| Area | Cases |
|---|---|
| Discovery | empty root; no scan files; invalid dates; duplicate dates; unrelated JSON; scan without analysis; analysis without scan; report without scan; future date |
| Schema | envelope and bare scan; wrong top schema; wrong inner schema; unsupported analysis version; unknown research version; schema string with whitespace; numeric schema |
| Identity | matching pair; mismatched scan/analysis; mismatched analysis/lifecycle; missing identity; uppercase hex; empty string; identity from a different session |
| Corruption | truncated JSON; invalid UTF-8; top-level array; null; deeply nested payload; duplicate keys; huge string |
| Bounds | exactly 16 MiB; 16 MiB + 1; zero-byte; 50 MB sparse file |
| Paths | `..`; absolute path as file name; symlink to a valid file; symlink to `/etc/passwd`; hard link; directory named like a scan; world-readable root |
| Gates | all 8 PASS; mixed; PENDING; UNAVAILABLE; unknown token; duplicate gate id; missing gate; extra gate; gate order changed |
| Join | candidate and member match; ISIN mismatch; symbol missing from analysis; symbol missing from scan; duplicate symbols |
| Numeric fidelity | `"950"` vs `"950.0"`; `"+1.89%"`; `"6.04x"`; `"0.00"`; exponent notation; leading `+`; negative zero |
| Deferred scope | `DEFERRED` family present; absent; multiple dispositions; reason empty; fundamentals family named differently |
| Breadth | caveat present; caveat absent; `STALE` benchmark; `UNKNOWN` benchmark; window last mismatch |
| Export | deterministic JSON; Markdown table escaping; CSV quoting with comma/quote/newline; existing file; read-only directory; 0 candidates; 0 gates; missing artifacts |
| Security | no `sh -c`; no shell metacharacter path; secret in environment not logged; absolute path absent from export; file permissions `0600` for watchlist/config |
| UI state | no session; session load error; selection persists; detail back to dashboard; export without session; 200-row table; long symbol/Industry text |
| Platform | `DISPLAY` missing; `WAYLAND_DISPLAY` missing; `DISPLAY=:0` under WSLg; window resize; 100% and 200% scale |

## TDD sequence

1. **Discovery tests** — list sessions, ignore unrelated files, reject invalid
   dates, cap files.
2. **Reader tests** — schema envelope, malformed JSON, size cap, symlink,
   traversal, raw-file hash.
3. **Identity tests** — bind scan/analysis/lifecycle/breadth/benchmark; fail
   closed on mismatch.
4. **Gate tests** — 8 columns, order, statuses, missing/extra gates, no
   inference.
5. **View-model tests** — candidate join, tier, progress, sector, volume, price
   action, event context, deferred scope, unavailable panels, numeric fidelity.
6. **Export tests** — deterministic JSON, Markdown sections, CSV quoting, no
   private paths.
7. **GPUI headless tests** — render the real dashboard with
   `gpui-kit`'s `test-support` harness, click a candidate, assert the dossier,
   navigate back, open the published report, and write a JSON export.
8. **UI smoke** — launch on WSLg, open 2026-11-30, select INDUSINDBK, inspect all
   panels, export three formats, reopen exports, screenshot.

Tests are written before the implementation for each step. Fixtures are
synthetic and minimal; they never contain retained market data.

## Acceptance evidence

Phase 1 is complete only when:

- `cargo fmt --check` passes.
- `cargo clippy --all-targets --all-features -- -D warnings` passes.
- `swing-core` tests pass with at least 90% line coverage.
- `swing-desktop` state tests pass.
- `cargo build -p swing-desktop --release` succeeds.
- The app launches on the actual Linux surface (WSLg `DISPLAY=:0` or a real
  desktop session), and the dashboard and stock dossier are visually inspected.
- Exports are produced from the running app and reconciled with the retained
  artifacts by exact string comparison for a sample of fields.
- Hosted `desktop` CI passes on the exact candidate tree.
- Independent functional/domain and security/privacy/provenance reviews pass on
  the exact candidate tree.
- No Python research contract, test, or artifact changes.

## Delivery order

1. Docs-only PR: PRD + Plan 89 + Issue #457 body refresh. Lightweight Markdown
   gate only.
2. `feat(desktop): artifact reader and session view model` — tests first.
3. `feat(desktop): read-only GPUI dashboard and stock dossier`.
4. `feat(desktop): JSON, Markdown, and CSV exports`.
5. `ci(desktop): path-filtered Rust quality gate`.
6. `docs(desktop): operator guide and surface-table entry`.

Each executable PR follows the repository workflow: branch/worktree, focused
tests, independent R3 review, hosted CI, exact-tree merge. Phase 1 is one
delivery outcome; later phases start only after Phase 1 is merged and verified.

## Risks and mitigations

| Risk | Mitigation |
|---|---|
| GPUI build is heavy or fails on WSL2 | Build spike before the first UI commit; pin `gpui-kit`; lean profile; document required packages. |
| GPUI API churn | Isolate GPUI imports in `swing-desktop`; `swing-core` has no GPUI dependency; pin the Kit. |
| Artifact schema drift | Explicit schema allowlist; unsupported schema is visible, never guessed. |
| Identity drift | Fail-closed binding; independent artifacts remain viewable. |
| Privacy leak through export | Basenames only; no env; no absolute paths; secret redaction; review checklist. |
| UI implies unavailable analytics exist | Dedicated `NOT_IMPLEMENTED` / `DEFERRED` states from `analytical_scope`; no empty neutral values. |
| UI implies advice | Boundary text on dashboard, dossier, and every export; no target/ranking fields. |
| Rust gate blocks unrelated PRs | Path-filtered workflow; first PR keeps the Python gate unchanged. |

## Review corrections (2026-12-01)

The first independent functional review found the following gaps. The current
candidate closes them and adds discriminating tests:

- **Canonical identity** — scan, analysis, and lifecycle identities must be
  non-empty lowercase SHA-256 values. Empty, whitespace, uppercase, or malformed
  identities fail closed. `analysis.latest_session` must equal the selected
  session.
- **Strict JSON** — duplicate object keys are rejected recursively. Duplicate
  candidate symbols, analysis-member symbols, and lifecycle stages are rejected
  as ambiguous.
- **Progress fidelity** — `stop_atr` is the artifact's `levels.risk_atr` (risk to
  stop), not `support_distance_atr`. `display_stop` has no structural-stop
  fallback. Missing values render as `— (not in artifact)`.
- **Lifecycle** — the dossier always shows the seven ordered stages; an absent
  stage is `UNAVAILABLE` with reason `NOT_PRESENT_IN_ARTIFACT`.
- **Research and decision context** — the dossier renders the research member
  status, context, features, result identity, timestamps, limitations, policy
  causal evidence, optional context, and the analysis/member join status.
- **Evidence** — the panel includes lifecycle bindings, breadth window,
  benchmark namespace/store/expected session, scan timestamp, provider
  retrieval, research timestamps, and labels file hashes `raw_file_sha256`.
- **Labels** — total scanned and evaluated are shown separately; regime is
  labelled cohort breadth; benchmark is labelled scanned-member median with its
  caveat.
- **Overwrite** — confirmation is scoped to the exact format and session; a
  conflict in one target cannot authorize overwriting another. Export writes use
  a same-directory temporary file and rename; the export directory is
  canonicalized; the export directory must be owner-owned and owner-only; the
  app creates it `0700`; symlinked export files and CSV bundle directories are
  rejected and never followed; the CSV bundle directory is mode `0700`.
- **Missing evidence** — when scan or analysis is unavailable, the dashboard and
  exports say `UNAVAILABLE` / `MISSING_DEPENDENCY`; they do not say “no
  candidates”, “no watch members”, or fall back to the scan decision. An
  unjoined candidate outcome is `ANALYSIS_UNAVAILABLE`. CSV bundles carry an
  `availability.csv`; progress CSVs use the same `— (not in artifact)` sentinel
  as the UI/Markdown.
- **Storage-root ownership** — on Unix the root owner must match the current
  effective UID; a foreign-owned root is rejected. Loose mode remains a warning
  and blocks exports into that root.
- **Strict JSON and duplicates** — duplicate object keys, candidate/member
  symbols, and lifecycle stages are rejected.

## Approval

Owner approved the read-only Phase 1 slice and `gpui-kit 0.12.0` on 2026-12-01.
Implementation may start after this Plan and the PRD are merged. Phase 2–5
require plan updates; Phase 6 requires separate analytics authority.
