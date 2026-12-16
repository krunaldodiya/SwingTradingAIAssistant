# How the codebase works: end-to-end lifecycle

This is an implementation map of the checked-in repository. It follows a
research run from the operator or timer, through data capture and validation,
to retained facts, user-facing views, and later evaluation. It also describes
the separate long-term filings path and the read-only broker and desktop
surfaces. It is not a promise that every available module runs in every pass:
each output has its own evidence requirements. For command syntax and agent
use, see the [AI agent tool usage guide](agent-usage.md); for the scheduled
swing pass, see the [automated scan workflow](workflows/automated-nifty100-scan.md).

## Product boundary

The Python engine owns market-data access, identity resolution, calculations,
validation, time and source provenance, and evaluation evidence. It emits
versioned structured results with explicit missing, unsupported, unknown, or
`NO_TRADE` outcomes. An external AI can explain those results, but must not
invent missing values or recompute market facts from raw bars. The repository
does not place broker orders or promise returns.

There are two separate research horizons:

- **Swing research** uses daily cash-equity evidence for days-to-weeks. The
  swing scanner and its gates are price/market based; fundamentals are not
  inputs to its setup, eligibility, or sizing logic.
- **Long-term investment research** is a separate, staged segment. The current
  source includes a command to fetch raw official NSE financial-results
  payloads. Parsed point-in-time values, screens, and portfolio decisions are
  not implemented by that fetch command. The separation is specified in
  [Plan 95](plans/95-swing-fundamentals-decoupling.md) and the
  [long-term research PRD](prd/2026-12-11-long-term-investment-segment-prd.md).

Intraday trading, derivatives, crypto, automated execution, and general
multi-asset research are outside the product boundary.

## Main swing lifecycle

```mermaid
flowchart TD
    A[Operator or scheduled timer] --> B[Resolve one exact stock list]
    B --> C[Capture / read source evidence]
    C --> D[Validate identity, calendar, session and price basis]
    D --> E[Retain raw data and adjusted projections]
    E --> F[Admit completed-session observations]
    F --> G[Evaluate prior/current pair and safety]
    G --> H[Ranked research candidates + explicit other outcomes]
    H --> I[Analysis, current-research facts and lifecycle projection]
    I --> J[Paper tracking, report and private research ledger]
    J --> K[CLI, MCP, desktop and external AI consume facts]
    J --> L[Later scans grade forward observations]
    L --> B
```

The boxes are separate boundaries. An error in one optional research family
does not erase an independently admitted fact. The actual dependencies are
defined by each versioned contract.

### 1. Entry and request admission

The main Python entrypoints are registered in `pyproject.toml` under
`[project.scripts]`:

| Command | Main role |
|---|---|
| `signal-decisions` | Scan an exact universe; check safety and evaluate retained observation pairs; read, measure, and grade retained decision evidence; advance paper tracking. |
| `market-data` | Download, inspect, query, and compose market-data and current-research facts. |
| `equity-data-download` | Run the separate bounded daily OHLCV download interface. |
| `swing-analysis` | Read a scan and retained data to build analysis, research-tier, levels, or lifecycle projections. |
| `stock-observations` | Create, read, and compare retained observation records. |
| `portfolio` | Register accounts and fetch read-only broker records or portfolio heat. |
| `fundamentals` | List NSE companies and fetch official financial-results payloads. |
| `mcp-server` | Expose allowlisted research tools over stdio JSON-RPC. |
| `historical-census`, `evidence-readiness`, `historical-validation-gate`, `walkforward-report` | Inspect data capability and historical evaluation readiness/results. |

Most entrypoint modules are thin argument-validation and output adapters over
the service modules. The long-lived domain logic is under
`src/swing_trading_ai_assistant/`; installed commands should be preferred over
calling private helpers directly.

### 2. Universe and instrument identity

`signal-decisions scan` accepts exactly one retained official universe:
Nifty 50, Nifty Next 50, Nifty 100, or Nifty 200; it can instead receive an
explicit list of 1–100 symbols. Nifty 500 is not a runtime scan option. A
universe request resolves its retained membership evidence and scans those
members; the list and its order are part of the result provenance. A Nifty 200
pass evaluates each member once and labels the Nifty 100 members separately
from Nifty 200-only members.

Reusable feature code operates on canonical listed-equity identities, not on
index membership rules. Symbol, ISIN, exchange, effective dates, and provider
mapping are resolved as evidence; a symbol name alone is not a stable identity.
An explicit union, difference, or reordered cohort is a different request.

### 3. Capture, normalization, and retention

The currently scheduled daily path uses the official NSE CM bhavcopy provider
(`nse-bhavcopy`). `scripts/capture_provider_data.sh` and the
`market_data.nse_capture` / `market_data.nse_bhavcopy` modules acquire and
validate exchange daily bars, retain the source-reported raw evidence, and
produce a separate split/bonus-adjusted daily projection. The raw evidence and
adjusted projection keep separate source and price-basis labels. The scan
workflow also uses authorized Upstox evidence for live safety inputs such as
quotes, price bands, calendar/mapping, and corporate-action context. Credentials
are injected into the process environment through the configured Doppler
project/config; they are not command-line arguments.

BharatStock remains available for explicit rollback or historical replay. It is
not silently substituted into an NSE pass. Raw and adjusted prices are not
interchanged. Other retained-only tools can consume Upstox raw daily revisions,
or query the bounded minute-data store; these are separate paths and are not
automatically part of the daily scan.

Market data lives under an owner-private storage root (by default
`~/SwingTradingAIAssistantData`). Source/provider partitions, calendar and
membership snapshots, observation records, scanner pair state, decision
evidence, and daily artifacts remain separate datasets. Storage services use
leases and controlled publication/recovery so concurrent writers do not
silently replace one another's work. The storage root is not the public source
repository.

The underlying admission checks validate schemas, source, identity, requested
session coverage, timestamps, and price basis before exposing bars to research.
Missing or contradictory evidence produces a typed unavailable or insufficient
result; the code does not fill a missing session with a later bar or label a
later-acquired fact as historically known.

### 4. Observation and pair state

The scan's causal market-structure facts come from the current-stock research
path with the `CURRENT_STRUCTURE` question. On refresh, the result is recorded
as an immutable stock observation addressed by a content identity. A
per-symbol scanner pair-state record keeps the admitted previous and current
observation identities.

The first observation seeds pair state; it is not treated as a confirmed
candidate because there is no predecessor to compare. A later, distinct
completed-session observation forms the exact pair and is evaluated by the
source-bound signal policy. Re-running against the same completed session
replays the same pair rather than advancing it. A runtime-identity change also
starts a new pair-state generation, so the first scan under that build seeds
again. For a missed session, the documented recovery is to acquire the missing
bars and replay sessions oldest to newest with `--sessions-back N --refresh`;
see [Filling a missed completed session](workflows/automated-nifty100-scan.md#f-filling-a-missed-completed-session).

### 5. Safety, candidate formation, and output

For each member, the scanner combines the admitted pair with the versioned
decision policy and safety eligibility. It records candidates and non-candidates
separately, including the rule or evidence gap that explains the result. The
anti-manipulation floors include at least 120 trading sessions of history, a
price of at least INR 50, and 20-session median cash turnover of at least INR
25 crore. Live safety evidence also checks price-band proximity and other
eligibility rules. Missing safety evidence is not a pass.

An upward break is carried as a research candidate only while the policy's
causal conditions remain true: the original event is unchanged, no invalidating
opposite structure event is observed, the close stays above the broken level,
the quote stays above the supporting low, the safety check is eligible, and
price extension remains within the policy's bound. The policy currently uses a
one-to-five completed-session candidate age. Every qualifying candidate is
retained; the scan does not impose a fixed 5- or 10-slot ceiling. Rows are
ordered by the scanner's calculated ranking key for review; that order does
not allocate positions or mean that a stock should be bought.

The scan also returns cohort facts such as market breadth/regime, benchmark
comparison, industry participation, source/evidence identities, and explicit
counts for eligible, ineligible, and unknown members. A retained-decision mode
wraps the scan in a `scan-decision-evidence-envelope@v1` and returns a handle
for later readback and evaluation. See
[the scan workflow](workflows/automated-nifty100-scan.md) for exact schemas,
policy versions, and edge cases.

### 6. Follow-on research and daily artifacts

The scan result is the base decision page. The scheduled runner then performs
separate projections over that page and retained evidence:

| Artifact | Produced by | What it adds |
|---|---|---|
| `analysis-<date>.json` | `swing-analysis` | Deterministic candidate analysis and research tier. |
| `research-<date>.json` | `market-data research-run-current` | Compact versioned per-candidate current-research facts. |
| `lifecycle-<date>.json` | `swing-analysis --lifecycle` | Read-only progress over retained scan and analysis evidence. |
| `breadth-<date>.json` | `scripts/breadth_trend_report.py` | Provider-free breadth projection from retained data. |
| `benchmark-freshness-<date>.json` | `scripts/check_benchmark_freshness.py` | Advisory about whether the benchmark data supports current relative-strength claims. |
| `paper-tracking-<date>.json`, `staged-paper-<date>.json` | `signal-decisions track`, `market-data staged-paper-update` | Forward paper observation and evaluation bookkeeping; no broker activity. |
| `report-<date>.md` | `scripts/pass_report.py` | Human-readable summary assembled from the retained artifacts. |

These outputs do not rewrite the scan page or change its decision. If there
are no candidates, the candidate-specific analysis/research/lifecycle commands
are skipped and stale same-date sidecars are removed. An incomplete primary
scan page is discarded. Optional post-scan stage failures are logged; the
scheduled pass still fails if its required private-ledger write, off-device
sync, or evidence-handle coverage check fails.

### 7. Scheduled day and between-run lifecycle

The repository-owned systemd user schedule has three relevant jobs:

| Job | Schedule | Lifecycle role |
|---|---|---|
| `swing-premarket.timer` | Weekdays at 08:30 IST | Project the latest completed-session facts for the day. It reads retained artifacts and does not call a market-data provider. |
| `swing-daily-scan.timer` | Daily at 16:45 IST | Preflight capture, run the Nifty 200 scan, target research completion by 17:30 IST, produce reports and paper updates, and write the private ledger entry. The script skips weekends, known NSE closures, too-early starts, and duplicate pages. |
| `swing-data-backup.timer` | Daily at 22:00 IST | Run the configured Restic backup of the private data root. |

The after-close page and logs default to the private root's `daily-scan/`
directory. The run uses an explicit provider and Doppler scope. Capture and
scan failures have separate logs; a successful capture can remain available
even if later research fails. A valid scan is written before its sidecars,
then the runner appends a private research-ledger record, syncs it off-device
when configured, and checks the ledger for that exact evidence handle. The
pre-market brief is a projection of previously retained results, not a new
market decision. Schedule installation and recovery instructions are in
[`scripts/install_research_schedule.sh`](../scripts/install_research_schedule.sh)
and the [desktop/operator workflow](workflows/desktop-app.md).

### 8. Human, AI, MCP, and desktop consumption

- **CLI:** the primary operator surface. `docs/agent-usage.md` maps questions
  to commands and explains each version's claim limits.
- **MCP server:** `mcp-server` accepts JSON-RPC on stdio and exposes a fixed
  allowlist. The tools validate arguments and invoke the existing CLI; they do
  not contain a second copy of the research calculations.
- **Desktop:** the Rust workspace has `swing-core` for artifact admission,
  view models, history, watchlist, and export, and `swing-desktop` for the GPUI
  screens and bounded CLI runner. The browser renders retained pages and does
  not calculate market facts. Its current Actions tabs cover retained-data
  coverage and query; its Daily workspace invokes the repository's pre-market,
  after-close, and custom research commands after an explicit user action.
  Macro, news, FII/DII, and fundamentals panels remain explicitly unavailable
  in the desktop view.
- **External AI:** receives structured facts and provides contextual
  explanation. It is not the source of calculations, completeness, or
  provenance.

The desktop's watchlist is a local convenience list; it does not change the
universe selected for a scan. Portfolio records are separate again: account
setup stores a credential reference, then `portfolio` commands perform live
read-only broker access and can report holdings, positions, orders, trades,
GTT rules, or heat. They do not place, change, or cancel orders and do not turn
broker state into scanner evidence.

### 9. Later evaluation and improvement loop

`signal-decisions read-decision-evidence` re-admits one exact retained scan
without a provider call. Measurement and grading commands use retained
observations and later captured bars to report completeness, opportunity
outcomes, or readiness. Historical census, capability validation, prospective
readiness, and walk-forward reports serve related but distinct evaluation
questions. They must not be collapsed into one performance claim: missing
sessions remain pending/unavailable, execution assumptions are named, and
point-in-time membership and data-source revisions stay attached.

Forward paper tracking is evidence collection, not execution. The final G09
qualification remains subject to its separately tracked evidence gates; a
single page or incomplete forward window is not proof of profitability. The
latest state is in [Issue #332](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/332)
and the [automated scan workflow](workflows/automated-nifty100-scan.md).

## Separate long-term filing lifecycle

The `fundamentals` package is isolated from the swing modules. Its current
source supports:

1. `fundamentals companies` to list official NSE symbols (main EQ series by
   default).
2. `fundamentals fetch --symbol SYM --out-dir DIR` to request the official
   financial-results lists, validate that returned records match the symbol,
   and fetch recent XBRL files only from allowlisted NSE archive hosts.
3. Immutable raw retention: list payloads are content-addressed, XBRL files
   use the NSE sequence number, and a per-symbol manifest stores outcomes and
   SHA-256 values. A rerun with the same bytes is idempotent; conflicts are
   explicit.

The current source does **not** parse these payloads into a point-in-time
financial statement store or calculate ratios, screens, or valuation. Those
steps require their own approved contracts and validation; see [Plan 98](plans/98-pit-fundamentals-store-v1.md).
The independent horizon must not flow back into swing gates or decisions.

## Repository map and development lifecycle

| Path | Responsibility |
|---|---|
| `src/equity_data_downloader/` | Bounded downloader and CLI. |
| `src/swing_trading_ai_assistant/market_data/` | Provider adapters, instrument/calendar admission, private stores, scan orchestration, observations, CLI, and evidence lifecycle. |
| `market_regime/`, `sector_analysis/`, `market_structure/`, `price_action/`, `volume_analysis/`, `relative_strength/` | Deterministic research fact families. Their question-specific contracts decide which evidence each result needs. |
| `research_comparison/` | Comparison and explanation facts for candidate continuity, invalidation, age, levels, ranges, and evidence. |
| `historical_evaluation/` | Dataset capability and historical/walk-forward evaluation tools. |
| `portfolio/` | Credentials by environment reference, read-only broker adapters, records, and heat. |
| `fundamentals/` | The separate raw NSE financial-results fetch path described above. |
| `mcp_server/` | Read-only tool protocol adapter over existing commands. |
| `desktop/` | Rust/GPUI artifact browser and controlled command runner. |
| `scripts/`, `scripts/systemd/` | Capture, scheduled orchestration, reports, backup, and operational checks. |
| `docs/plans/`, `docs/workflows/`, `docs/prd/` | Scoped contracts, operator workflows, and product direction. The current executable code and live tracker determine delivered status. |

Python is packaged from `src/`, requires Python 3.11+, and is locked with
`uv.lock`. The desktop is a separate Cargo workspace. Tests live under
`tests/` and `desktop/crates/*/tests`; GitHub Actions owns the repository's
hosted build and release gates. A normal code change moves through its
governed Issue, focused implementation and checks, independent review where
required, a pull request, hosted CI, and merge. Documentation-only edits use
the project's lightweight documentation checks rather than product test
claims.

## Where to look next

- [Architecture freeze](architecture-freeze-v1.md): product and module boundaries.
- [AI agent usage](agent-usage.md): which command to use for a research question.
- [Scheduled scan workflow](workflows/automated-nifty100-scan.md): scan policy, evidence retention, and missed-session recovery.
- [Desktop workflow](workflows/desktop-app.md): artifact browser and CLI runner behavior.
- [NSE bhavcopy PRD](prd/2026-12-09-provider-neutral-nse-bhavcopy-market-data-prd.md): live source and capture boundary.
- [Plan 95](plans/95-swing-fundamentals-decoupling.md), [Plan 97](plans/97-permanent-fundamentals-fetch-command.md), and [Plan 98](plans/98-pit-fundamentals-store-v1.md): long-term research separation and current staged work.
