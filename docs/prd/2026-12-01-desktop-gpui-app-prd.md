# PRD: Native Desktop App for Swing Research (Rust + GPUI)

Status: **Proposed — first read-only slice approved to start; later phases not started**
Date: 2026-12-01
Owner: repository owner
Tracking issue: [#457](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/457)
Governing plan: `docs/plans/89-desktop-research-browser.md`
Scope: Indian NSE listed-equity swing-trading **research and analysis only**. No automation, broker execution, position sizing, advice, or target-price recommendation.

> **Owner direction — 2026-12-01.** The owner confirmed that fundamentals, FII/DII,
> global-market context, and news/event context are intended parts of the research
> capability, not permanently discarded ideas. They are **accepted direction but
> not implemented analytics** in the current engine. This PRD therefore:
>
> - keeps them in the product target;
> - shows them in the desktop app as explicit `NOT_IMPLEMENTED` / `DEFERRED`
>   capabilities until a governed analytics contract exists;
> - never substitutes invented values, neutral scores, or AI guesses;
> - does not implement those analytics inside the desktop app.
>
> Recorded authority: [#178](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/178)
> (closed, preserving the bounded-fundamentals direction), repository
> `analytical_scope` entries with disposition `DEFERRED`, and
> `docs/notes/2026-08-07-research-vision-validation-and-instrument-extensibility.md`.

---

## 1. Executive summary

The tool already provides a large, versioned research surface: deterministic
market-data ingestion, market regime, structure, price action, volume, relative
strength, Industry participation, safety eligibility, causal candidate scanning,
strict policy gates, research tiers, descriptive levels, lifecycle, evidence
provenance, paper tracking, historical evaluation, and read-only portfolio
records.

Its remaining user-facing gap is **usability**. The terminal is efficient for
automation and agents, but it is awkward for:

- browsing past research and comparing sessions;
- seeing the full per-stock picture in one place;
- understanding why a candidate failed a gate;
- managing an explicit watchlist;
- exporting research for review;
- downloading provider data without remembering flags;
- checking portfolio records without remembering command syntax.

This PRD defines a **native desktop app** built with **Rust + GPUI**. The app is
a presentation and interaction layer over the same versioned artifacts and CLI
commands. It does not reimplement research logic, change any research contract,
or add new market claims.

The CLI remains the single source of truth and the automation/agent surface. The
desktop app adds a visual, navigable edition of the same facts.

---

## 2. Problem and current state

### 2.1 What the tool does today

Delivered research path:

```text
provider capture -> retained completed sessions
-> structure / price action / volume / RS / regime / Industry / events
-> safety eligibility -> causal candidate scan
-> analysis / research tier -> external AI explanation
-> read-only broker holdings / positions / orders / trades / GTTs
```

Current user surfaces:

| Capability | Command | Output |
|---|---|---|
| Daily Nifty scan | `signal-decisions scan` | `swing-trade-scan@v3`, candidate cards |
| Candidate analysis | `swing-analysis --scan-json` | `swing-analysis@v2` |
| Strict 8-gate policy | same | `swing-analysis-policy@v1` |
| Research tier | `swing-analysis --research-tier` | `swing-analysis-research-tier@v1` |
| Descriptive levels | `swing-analysis --levels` | `research-levels@v1` |
| Pass report | `scripts/pass_report.py` | Markdown/JSON report |
| Market breadth trend | report pipeline | `market-breadth-trend@v1` |
| Lifecycle | report pipeline | `swing-lifecycle@v1` |
| Benchmark freshness | report pipeline | `benchmark-freshness@v1` |
| Single-stock research | `market-data research-current` / `research-run-current` | versioned research packet/dossier |
| Watchlist screen | `market-data watchlist-screen-current` | factual close-direction screen |
| Portfolio | `portfolio review` / `snapshot` | read-only broker records |
| Evidence/provenance | handles, identities, manifests | versioned JSON records |
| Market-data download | `market-data download`, `equity-data-download` | structured retained data |

### 2.2 The exact gap

The facts exist, but the user must:

- remember many commands and flags;
- open multiple JSON files to see one stock;
- manually compare sessions;
- copy facts into another tool to visualize them;
- remember which evidence handle belongs to which report;
- re-run commands to see the same facts again;
- inspect a 180 KB lifecycle file to answer a simple question.

A desktop app can remove this friction without changing the research logic.

### 2.3 Capability gaps the owner has asked about

These are **product targets**, not present analytics:

| Requested area | Current engine | Desktop treatment |
|---|---|---|
| Company fundamentals (revenue, earnings, cash flow, leverage, valuation) | Not implemented. Direction preserved in #178; exact facts, sources, thresholds, and ranking rules are unapproved. | `NOT_IMPLEMENTED` panel with the recorded candidate families and a link to the future governed capability. No values. |
| FII/DII and institutional flows | Not implemented. Aggregate-flow context is proposed only. | `NOT_IMPLEMENTED` panel. No values. |
| Global-market impact (US, Asia, Europe, VIX, currency, rates, commodities) | Not implemented. The existing "market regime" is **scanned-cohort breadth**, not global macro. | Domestic regime/breadth shown with its exact caveat; global macro shown as `NOT_IMPLEMENTED`. |
| News sentiment / materiality classification | Not implemented. Event notices and corporate-action evidence exist only where an admitted source artifact provides them. | Show admitted event/corporate-action evidence when present; show `NOT_AVAILABLE` or `DEFERRED` otherwise. Never infer sentiment. |
| Sector analysis | Implemented as Industry participation in candidate context. | Full sector participation panel. |
| Event impact | Partial: setup event, event session, event age, safety event blackout. | Show exact setup event and admitted evidence; label the boundary. |
| Volume analysis | Implemented. | Full volume/RVOL panel. |
| Price action / SMC | Implemented within the project's independently derived definitions. | Full structure, BOS/CHoCH, demand zone, levels panel. |
| 8 strict gates | Implemented. | Full matrix with PASS/FAIL/PENDING/UNAVAILABLE. |
| Fundamentals, flows, and global macro effect on **accuracy** | Not measurable today because the facts do not exist. | No accuracy or prediction claim is made. A future analytics PRD must prove incremental value before the app presents it as supporting evidence. |

The app must not hide these gaps behind empty cards or generic "coming soon"
labels. Each gap states what is missing, why, and which governing record owns it.

---

## 3. Goals and outcomes

### 3.1 Goals

1. **Visual research browsing** — open any past scan/report and see the full per-stock picture.
2. **Per-stock detailed view** — strict gates, research tier, progress, sector, volume, price action/SMC, event context, evidence provenance, and lifecycle in one place.
3. **Actionable research launch** — run a Nifty scan, single-stock research, watchlist screen, or data download from the UI.
4. **Explicit watchlist** — add/remove symbols and run the existing factual watchlist screen.
5. **Export** — save the displayed facts as JSON, Markdown, or CSV.
6. **Data download** — run the existing provider download commands with visible progress, bounds, and exit status.
7. **Portfolio visibility** — read-only holdings, positions, orders, trades, GTT, and snapshot.
8. **Evidence trust** — show handles, identities, timestamps, missing states, and stale states exactly.
9. **Agent-neutral backend** — reuse the same CLI/MCP boundaries, not a second implementation.

### 3.2 Success criteria

- A user can open the app, see the latest pass report, open one stock, and understand every strict gate and research-tier outcome without opening a terminal.
- A user can run a new Nifty 200 scan from the app and view the resulting report.
- A user can export the displayed report and reconcile it with the CLI output.
- All displayed values match the retained artifacts exactly in meaning and precision.
- No research contract, policy, or gate outcome changes.

---

## 4. Non-goals

- No fundamental analysis, FII/DII, global macro, or news-sentiment **implementation** in the desktop app. Those remain separately governed analytics capabilities.
- No target prices, expected returns, rankings, position sizing, or advice.
- No order placement, order modification, GTT mutation, or broker execution.
- No recomputation of research facts from raw OHLC bars.
- No mixing of completed-session and provisional facts without explicit labels.
- No changes to `swing-analysis-policy@v1`, scan decisions, research tiers, or any versioned contract.
- No replacement or removal of the CLI, MCP server, or project skills.
- No cloud sync, telemetry, remote logging, or AI calls from the app.
- No web view, embedded browser, or JavaScript runtime.
- No automatic trading, scheduling, or background market polling.

---

## 5. Architecture

### 5.1 Principle

The CLI and retained artifacts remain the **single source of truth**. The desktop app is a **read-only presentation layer plus a command launcher**.

```text
+--------------------------------------------------------------+
|  GPUI Desktop App (Rust)                                     |
|  +--------------+  +----------------+  +------------------+  |
|  | Past research |  | New research   |  | Watchlist mgmt  |  |
|  | viewer        |  | launcher       |  | + add stock     |  |
|  +------+-------+  +--------+-------+  +--------+---------+  |
|         |                   |                   |            |
|  reads JSON artifacts      invokes CLI       invokes CLI     |
|  directly                  via subprocess     via subprocess  |
+---------+-------------------+-------------------+------------+
          |                   |                   |
          v                   v                   v
+--------------------------------------------------------------+
|  Existing research tool (Python CLI + versioned artifacts)    |
|  scans, analysis, research, levels, watchlist, download,      |
|  portfolio                                                   |
+--------------------------------------------------------------+
```

### 5.2 Data sources

- **Artifact directory** — `~/SwingTradingAIAssistantData/daily-scan/` by default.
- **Private ledger** — `~/SwingTradingAIAgentLedgerVault/`.
- **Google Drive sync** — `gdrive:SwingResearchLedger`.
- **Portfolio** — read-only broker records through the existing `portfolio` CLI.
- **Market data** — the existing provider-backed download commands.

### 5.3 Reading strategy

- **Past research**: read JSON/Markdown artifacts directly. No provider call, no CLI invocation.
- **New research**: invoke the exact CLI command via subprocess, capture JSON, and display the result.
- **Credentials**: the CLI invocation inherits the owner's environment/Doppler scope; the app never stores provider secrets.
- **Output bounds**: enforce a maximum artifact size and a subprocess timeout, matching the MCP server pattern.
- **Fail closed**: schema mismatch, identity mismatch, corrupt JSON, symlinked artifact, or oversized artifact is reported as unavailable; no partial value is silently substituted.

### 5.4 GPUI versioning

- Pin `gpui-kit = "=0.12.0"` in `desktop/Cargo.lock`. `gpui-kit` bundles the
  matching GPUI snapshot, `gpui-base`, `gpui-component`, and assets.
- Pin the Rust toolchain in `desktop/rust-toolchain.toml`.
- Keep the Rust workspace in `desktop/`; the Python package remains independent.
- Isolate all GPUI imports in `swing-desktop`; `swing-core` must compile and test
  without a display, GPU, or GPUI dependency.
- Keep a documented migration path to official `gpui` crates when a stable
  1.x release exists. The app-facing imports stay behind the Kit facade.

### 5.5 Repository layout

```text
desktop/
  Cargo.toml                      # workspace
  Cargo.lock
  rust-toolchain.toml
  crates/
    swing-core/                   # artifact reader, view model, export; no GPUI
      src/
        artifacts/                # discover, read, validate, hash
        view/                     # typed view models and availability states
        export/                   # JSON, Markdown, CSV
        cli/                      # subprocess allowlist (Phase 2)
      tests/
        fixtures/                 # synthetic only, never owner-private data
    swing-desktop/                # GPUI application shell
      src/
        app.rs
        screens/
        components/
```

Synthetic fixtures are required. No retained market data, account data, or
owner-private path content may be committed to the public repository.

---

## 6. Screens and features

### 6.1 Daily Scan Dashboard

- Latest scan date selector and session list.
- Scan summary: completed session, evidence handle, members evaluated, eligible/ineligible/unknown counts, candidate count, regime, benchmark freshness.
- Candidate cards: symbol, tier, event, age, price, stop, risk/share, outcome.
- Strict 8-gate matrix for all candidates.
- Artifact-observed progress table.
- Research watchlist.
- Market breadth trend with caveat.
- Data quality and missing-artifact status.
- `analytical_scope` dispositions, including `DEFERRED` families.

### 6.2 Stock Research Dossier

Layered view matching the dossier contract:

1. **Identity & safety** — symbol, ISIN, exchange, universe tier, Industry, safety status, all safety-eligibility rules.
2. **Strict 8 gates** — ATR, VOL, CANDLE, RETEST, WEEKLY, DEMAND, EXT, RISK with PASS/FAIL/PENDING/UNAVAILABLE and observed values.
3. **Research tier** — tier, soft-gate strengths, hard-gate statuses, flags, risk ATR.
4. **Artifact-observed progress** — latest close, broken high, vs-level %, stop, stop ATR, retest state, age, nearest resistance, resistance ATR.
5. **Sector analysis** — industry candidate count, total stocks, participation rate, peers.
6. **Volume analysis** — event volume, prior average/median, RVOL, expansion flag.
7. **Price action & SMC** — BOS/CHoCH, trend, broken high, demand zone, extension, structural stop, support/resistance clusters.
8. **Event & disclosure context** — setup event, event session, candidate age, safety event blackout, admitted event notices or corporate actions where present; otherwise explicit `NOT_AVAILABLE`.
9. **Fundamentals** — explicit `NOT_IMPLEMENTED` panel with the recorded candidate families and governing reference. No values.
10. **Institutional flows and global market** — explicit `NOT_IMPLEMENTED` panel. Domestic cohort regime and breadth are shown separately with their exact caveat.
11. **Evidence & provenance** — evidence handle, scan/analysis identities, observation identities, source identities, retrieval timestamps, raw-file SHA-256.
12. **Lifecycle** — universe → data → safety → structure → policy → candidate analysis → basket with statuses.

### 6.3 Candidate Analysis & Levels

- ATR20/ATR%, event volume vs prior average/median, retest state, weekly trend and 20-week average, demand zone, extension/risk in ATR.
- Support/resistance clusters with nearest levels, kind, touches, last session, distance INR/ATR.
- Descriptive levels with `not_a_target: true`.
- Strict gate matrix and research tier.

### 6.4 Setup Lifecycle & Comparison

- Latest causal setup screen (`MATCH`/`NO_MATCH`/`UNKNOWN`).
- Event continuity (`REPLAY`/`SAME_EVENT`/`REVISED_EVENT`/`NOT_REPRESENTED`/`OUTSIDE_WINDOW`).
- Invalidation (`INVALIDATED`/`NO_CONTRADICTION_OBSERVED`).
- Age, close-vs-level, range relation, inclusion, first inclusion close.
- Observation comparison before/after.

### 6.5 Market Context

- Market regime (breadth, counts, member directions).
- Industry participation (per-Industry advance/decline/unchanged).
- Current/provisional price context with explicit session labels.
- Corporate actions and event notices only when admitted.
- Benchmark freshness and caveat.
- **Not global macro.** The UI must say "scanned-member cohort breadth" wherever the regime is shown.

### 6.6 Action Launcher

- Run `signal-decisions scan` for Nifty 50 / Next 50 / 100 / 200 or an explicit symbol list.
- Run `market-data research-run-current` for an explicit symbol.
- Run `market-data research-current` with an explicit question.
- Run `market-data watchlist-screen-current` for the app watchlist.
- Run `equity-data-download` for an explicit instrument/date range.
- Run `market-data download` for an operator segment/date range.
- Show the resolved executable path, exact argument vector (with private paths
  redacted in logs), exit code, elapsed time, stdout/stderr bounds, and the
  resulting artifact path.
- Cancel a running process; report termination explicitly.
- Never auto-retry a provider call.

### 6.7 Watchlist

- App-managed explicit list, separate from the scan's `RESEARCH_WATCH` tier.
- Add any valid NSE symbol for research, even when it is not in the current scan universe.
- Remove and reorder symbols.
- Persist as `desktop-watchlist@v1` beside the app config, not inside the scan
  artifact directory.
- Run the factual close-direction screen with an explicit direction.
- Show the difference between "my watchlist" and "research watch tier" plainly.

### 6.8 Paper & Evaluation Lab

- Paper observation registry (`paper-trade-record@v1`).
- Paper tracking report (counts, win rate, average R, trades).
- G09 single-page opportunity grading.
- G09 series aggregation.
- Historical census and capability gate (diagnostic only).

### 6.9 Portfolio (read-only)

- Account registry: list/add/verify.
- Holdings with invested/current, P&L, day change.
- Positions with realized/unrealized P&L.
- Orders, trades, GTT rules.
- Full snapshot with degraded-section handling.
- No mutation surface.

### 6.10 Data Health & Provenance

- Coverage (`VERIFIED`/`PROVISIONAL`/`MISSING`/`STALE`/`CORRUPT`/`SCHEDULE_UNPROVEN`).
- Benchmark freshness (`FRESH`/`STALE`/`UNKNOWN`).
- Mapping identity, schedule identity, partition checksums.
- Immutable capture revisions and point-in-time snapshots.
- Runtime source identities.
- Source failures and missing evidence.

### 6.11 Research Diary

- Daily Markdown report.
- Private ledger entries.
- Coverage gaps (`OK`/`MISSING`/`DEGENERATE_ONLY`).
- Backup/sync status.

### 6.12 Operations

- Capture jobs and checkpoints.
- Scheduler units and status.
- Backup snapshots and restore instructions.
- Environment and distribution diagnostics.

---

## 7. Presentation constraints

1. **Render versioned facts exactly** — do not recompute analytics from raw bars.
2. **Never treat `UNKNOWN` as neutral** — show the missing/insufficient state.
3. **Never mix completed and provisional sessions** without an explicit label.
4. **Never present a research tier as a strict finalist** — show both labels.
5. **Never present corporate-action/event coverage as exhaustive** — preserve the limitation.
6. **Never present the scanner's benchmark as an official index series** — label it as scanned-member median.
7. **Never broaden the regime module into "global macro"** — it is cohort breadth.
8. **Never present a paper observation as a live position** — it is descriptive only.
9. **Never add target prices, expected returns, rankings, or advice** — the boundary text stays visible.
10. **Never present an unimplemented capability as available** — use `NOT_IMPLEMENTED`, not an empty value or zero.
11. **Preserve numeric strings** — display the artifact's exact string (`"950"`, `"950.0"`, `"6.04x"`) rather than reformatting into a new precision.
12. **Owner-private disclosure** — V3–V5 NSE-derived context must not be sent to hosted AI; the app makes no AI call at all.

---

## 8. Security and privacy

- The app reads owner-private paths; file permissions and path validation follow the existing CLI rules.
- The storage root must be absolute, owner-owned, and not world-readable. A loose root is a prominent warning and blocks exports into it.
- Artifact discovery accepts only known file names under the root; no traversal, no symlinks, no device files.
- Artifact size is capped (16 MiB default) and JSON depth is bounded.
- No provider credentials are stored in the app; CLI invocations inherit the owner's environment/Doppler scope.
- Subprocess calls use a fixed allowlist, an argument array, and no shell.
- Child environments are inherited but never logged. Secret-looking values are redacted.
- Output size and timeout bounds match the MCP server.
- Portfolio commands are read-only; no order/GTT mutation.
- Export files stay within the owner's disclosure scope and state that they contain owner-private research.
- No telemetry, crash upload, or remote logging.

---

## 9. Phasing

### Phase 0 — PRD and architecture (this document)

- Freeze scope, screens, data flow, constraints, and the first slice.

### Phase 1 — Read-only research browser (first delivery)

- Session list, latest report, dashboard.
- Strict gate matrix, artifact-observed progress, research watchlist, breadth, data quality.
- Per-stock dossier with all available facts and explicit unavailable panels.
- Export current view as JSON/Markdown/CSV.
- No subprocess, no network, no watchlist mutation.

### Phase 2 — Action launcher and data download

- Run a Nifty scan.
- Run single-stock research.
- Run `equity-data-download` and `market-data download`.
- Progress, cancellation, exit-code mapping, and result navigation.

### Phase 3 — Watchlist and comparison

- App watchlist persistence.
- Factual watchlist screen.
- Compare two observations.

### Phase 4 — Portfolio and data health

- Read-only account/holdings/positions/orders/trades/GTT/snapshot.
- Coverage, freshness, provenance, and source-failure screens.

### Phase 5 — Paper and evaluation lab

- Paper tracking, G09 grading, historical census (diagnostic).

### Phase 6 — Governed analytics for the requested gaps (separate authority)

- Bounded fundamentals (#178 direction).
- FII/DII and institutional context.
- Global-market context.
- News/event impact and sentiment with point-in-time source contracts.
- Each requires its own PRD, data-source authority, point-in-time tests, and
  evidence review before the desktop app may display it.

---

## 10. Acceptance criteria

### Phase 1 (MVP)

- App opens to the latest pass report.
- User can select a past date and see the same report.
- Strict 8-gate matrix is visible with PASS/FAIL/PEND/UNAV.
- Research tier and artifact-observed progress are visible.
- Per-stock detailed view shows identity, gates, tier, progress, sector, volume, price action/SMC, event context, evidence provenance, lifecycle, and explicit unavailable panels for fundamentals/flows/global macro/news sentiment.
- Export produces JSON/Markdown/CSV that matches the artifact facts.
- No network call is made for past-research browsing.
- No research logic is recomputed.
- Schema, identity, corruption, symlink, and size failures are visible and fail closed.

### Phase 2 (Action launcher)

- User can trigger a Nifty 200 scan and see the resulting report.
- User can run single-stock research and see the result.
- User can run both download commands and see retained-data results.
- Errors, timeouts, cancellations, and non-results are displayed explicitly, not hidden.

### Phase 3+ (later phases)

- Defined per phase in the implementation plan.

---

## 11. Risks and open questions

### Risks

- **GPUI maturity** — pre-1.0 with breaking changes; `gpui-kit` pins a snapshot and isolates UI code.
- **Third-party distribution** — `gpui-kit` is a community distribution, not an official Zed release. Apache-2.0, but the migration path must stay open.
- **Platform coverage** — Linux first (WSLg); Windows/macOS later.
- **Artifact drift** — schema changes must be detected and reported, not silently ignored.
- **Performance** — 180 KB lifecycle files and 80 KB scans are small today, but the reader must virtualize lists and cap sizes.
- **Privacy** — owner-private paths and V3–V5 context must not leak.
- **Scope confusion** — the UI must not let "market regime" read as global macro or "research watch" read as a trade recommendation.
- **CI cost** — a GPUI build is large; the desktop job is path-filtered and uses a lean dev profile.

### Open questions

1. Which export formats are required first? Plan 89 includes JSON, Markdown, and CSV.
2. Should the watchlist live beside app config or in the storage root? Plan 89 chooses app config.
3. Should new research invoke the CLI directly or go through the MCP server? Plan 89 chooses the CLI directly; MCP remains the agent surface.
4. Which GPUI version/commit should be pinned? Plan 89 pins `gpui-kit 0.12.0`.
5. Single binary per platform or hybrid? Plan 89 builds a native binary; no web view.

---

## 12. Approval

The owner approved starting the read-only Phase 1 slice on 2026-12-01 and chose
`gpui-kit 0.12.0`. Later phases require their own plan updates and, where noted,
separate analytics authority. The CLI, MCP server, and all versioned contracts
remain unchanged.
