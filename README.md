# Swing Trading Research Tool for AI Assistants

[7-phase delivery roadmap](docs/roadmap.md#delivery-roadmap) · [Private web app requirements](docs/prd/2026-12-23-swing-web-app.md) · [Current ten-milestone status](docs/prd/2026-12-29-beyond-16pct-cagr-roadmap-prd.md#current-ten-milestone-status-and-acceptance-checks)

The local-only Phase 7 research web app uses Django sessions, PostgreSQL/Redis, Inertia, React and Docker Compose; the CLI and MCP remain available. It is not a hosted or public service. The default backtest path is `SANDBOXED_FIXTURE`; the opt-in local engine worker is disabled by default (`SWING_WEB_LOCAL_BACKTEST_ENABLED=false`) pending Docker packaging and performance verification. See the [web README](web/README.md).

## Current program status

The single synchronized ten-milestone status and acceptance-check snapshot is the [beyond-16% roadmap PRD](docs/prd/2026-12-29-beyond-16pct-cagr-roadmap-prd.md#current-ten-milestone-status-and-acceptance-checks), verified against `main` `4977e095` and live GitHub on 30 December 2026. Open issues are [#636](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/636), [#637](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/637), [#638](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/638), [#654](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/654) and [#661](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/661).

Key current distinctions: local permission drift is resolved on the current machine only; market-data conflict hardening is merged via PR #664; exact Python-control parity is delivered via PR #657 but accelerated execution is not; local worker/envelope code is merged via PR #658 but the flag stays disabled pending Docker packaging and benchmark limits; #654 experiment results remain scratch/issue-receipt evidence rather than committed reproducible artifacts, with `WIN-HOLD-01`/`TAIL-SWAP-01` rejected, `EXEC-NET-01` stopped below threshold, `METHOD-02` exploratory, and delivery/universe studies data-blocked or deferred; #662 (broker statement XLSX importer) is closed unmerged and stages 1–4 of #661 remain open.


## How to use the assistant

Ask for an outcome in plain language. For example, “Review my portfolio and
today’s candidates. What changed, what can be funded, and what needs my attention?”

The assistant coordinates the research. It checks the latest available evidence,
compares new opportunities with existing holdings, explains risk and reports
what the selected policy supports. The software supplies the calculations,
timestamps and validation. You retain control of every real trade.

| Ask the assistant | What to expect |
|---|---|
| “Which stocks qualified and why?” | A dated shortlist, reasons, exclusions and evidence gaps. A public scan needs no broker login. |
| “I’m fully invested. What changed?” | A review of current exposure and new candidates, with any cash or policy limits explained. |
| “What quantities does the strategy model?” | A private review where available. If evidence is incomplete, affected quantities stay unknown and the report explains what would resolve them. |
| “Can we improve this rule?” | A separate research question with a baseline, costs, downside checks and evidence needed for adoption. |

Start with the [portfolio review walkthrough](docs/agent-usage.md#portfolio-review)
or the [command guide](docs/agent-usage.md). The standard scanner and the
[Rank-First portfolio study](docs/prd/2026-12-20-verified-portfolio-quantities.md)
have different universes and evidence requirements. Current reviews are
snapshots. Scheduled research jobs cover specific steps only. Continuous AI
monitoring and autonomous strategy changes are outside the delivered workflow.

## Research capabilities

[Checked external interpretation](docs/workflows/causal-setup-interpretation.md) binds caller response claims to the exact admitted continuity, invalidation and age evidence. Caller explanation remains unverified; research-only and no-trade postures establish no eligibility or recommendation.

[Candidate completed-session age](docs/workflows/causal-setup-age.md) reports
one descriptive session count for an unchanged original event. It does not
establish validity, expiry, active status or trade eligibility.

[Evidence-based candidate invalidation](docs/workflows/causal-setup-invalidation.md)
adds one anchored structural contradiction across admitted observations.
Absence of contradiction never proves a valid or profitable trade.

Opt-in agent research V6 adds one explicitly supplied hypothetical loss scenario
beside V5 facts. See the [agent workflow](docs/workflows/agent-current-research-run.md#hypothetical-loss-assumptions-beside-research-v6)
for inputs and assumption limits.

This repository is building a trustworthy, deterministic research and analysis
tool for listed-equity swing trading. Product research, qualification, and
default workflows focus on the point-in-time Nifty 50 plus Nifty Next 50 (the
Nifty 100). It supplies structured, traceable market facts to an external AI
assistant so the assistant can explain research, compare setups, monitor
supported holdings, and return an explicit `NO_TRADE`, unsupported, or
insufficient-evidence result.

The objective is capital preservation, consistency, low drawdown, explainable
high-quality setups, and repeatability—not maximum returns or frequent trades.

## Using the tool as an AI assistant

The [AI agent tool usage guide](docs/agent-usage.md) is the single source of
truth for how an external AI assistant uses the tool: which command answers
which research question, the private inputs and exit codes, interpretation
limits, and links to each capability's authoritative contract. Start there
before running any command.

## Developing with an AI agent

Start with [AGENTS.md](AGENTS.md) and the [mandatory project instructions](docs/mandatory-agent-instructions.md).
The [portable development workflow](docs/agent-workflow.md) applies to Pi,
Oh My Pi, Codex, OpenCode, and other capable harnesses. If your harness does not
auto-load repository instructions, explicitly read those links before work.
No particular harness, model, terminal manager, or unrestricted permission mode
is required.

## Scan Nifty 50 / Nifty Next 50 / Nifty 100 / Nifty 200 for swing candidates

Use the 1-click [automated universe scan workflow](docs/workflows/automated-nifty100-scan.md) to screen one exact index universe, verify 24/7 safety eligibility, detect causal Break-of-Structure setups, and generate AI-ready briefing cards:

```bash
doppler run -- signal-decisions scan \
  --storage-root ~/SwingTradingAIAssistantData \
  --nifty200 \
  --provider nse-bhavcopy \
  --output table
```

Choose exactly one universe per run: `--nifty50` (50), `--niftynext50` (50), `--nifty100` (100), or `--nifty200` (200). `--nifty100` scans exactly the current official Nifty 100. An explicit 1–100 symbol list uses repeated `--symbol`. Nifty 500 is no longer a runtime scan universe.

If a scheduled session was missed, do not skip it: download its bars first, then reconstruct it with `--sessions-back N` oldest → newest **before** running the newest session. See [Filling a missed completed session](docs/workflows/automated-nifty100-scan.md#f-filling-a-missed-completed-session).

```text
================================================================================
SWING TRADING CANDIDATE SCAN — EXPLICIT
================================================================================
Scanned: 5 | Candidates: 2 | Eligible: 3 | Ineligible: 2 | Unknown: 0
--------------------------------------------------------------------------------
CONFIRMED RESEARCH CANDIDATES:
SYMBOL     PRICE      SETUP    DATE         BROKEN HIGH  STOP REF   RISK/SH
--------------------------------------------------------------------------------
LTM        INR 4387.4 UP CHOCH 2026-10-13   INR 4183.6   INR 3905.6 INR 481.8
PFC        INR 335.0  UP CHOCH 2026-10-12   INR 332.25   INR 313.35 INR 21.65
--------------------------------------------------------------------------------
FILTERED BY SAFETY POLICY (2 stocks):
-  - TECHM: LOW_PRICE_AND_CIRCUIT_DISTANCE (Price: INR 1779.6)
-  - TCS: SUPPORTED_CORPORATE_ACTION_BLACKOUT (Price: INR 2462.1)
--------------------------------------------------------------------------------
```

Use `--output json` to emit prompt-ready `swing-trade-brief@v1` cards for external AI assistants (ChatGPT, Claude, local agents) to generate plain-English trade briefs with strict guardrails against hallucinated target prices or unverified financial advice.

## Live daily data: official NSE bhavcopy

The live daily-price path uses the official **NSE bhavcopy** provider. It does
not require a BharatStock subscription. BharatStock remains available only as a
rollback/historical provider; its retained evidence is never relabelled as NSE.

- **Scheduled pass:** `swing-daily-scan.timer` fires at **16:45 IST**, captures
  the NSE raw/adjusted data first, then runs the scan and post-scan research
  targeting **17:30 IST**. Scheduled quantities come only from the read-only
  owner-attested Rotation-4 readiness review of the verified private ledger;
  legacy daily paper simulation and its null/BLOCKED projection files are
  retired.
- **Manual scan:** pass `--provider nse-bhavcopy` (as in the scan example above).
- **Manual research:** `market-data research-run-current --symbol SYM
  --storage-root ROOT --contract-version v6 --provider nse-bhavcopy --output json`.
- **Capture:** `scripts/capture_provider_data.sh` with
  `SWING_CAPTURE_PROVIDER=nse-bhavcopy` (the systemd unit sets it explicitly).
  The wrapper retains the current official schedule first and derives the exact
  expected sessions for each adjusted download.
- **Manual NSE downloads:** `equity-data-download` requires an
  `--expected-session` for every requested session. List them with
  `scripts/print_nse_sessions.py --storage-root ROOT --start YYYY-MM-DD --end YYYY-MM-DD`
  and repeat `--expected-session` in order.
- **Stores:** adjusted bars are under
  `adjusted_daily/provider=nse-bhavcopy`; raw bhavcopy evidence is under
  `bhavcopy-raw/source=nse-cm`.
- **MCP:** the `scan`, `swing_analysis` and `research_run_current` tools default
  to `nse-bhavcopy`; an explicit `provider` argument is available for rollback.
  `swing_analysis` requires the matching `storage_root` for a live NSE page.

Exact expected-session enforcement applies to the live capture and the recent
calendar-backed history window. Older provider-published sessions feed only the
252-session listing-age count; a missing older session can only fail that count
closed. See the
[provider-neutral NSE bhavcopy PRD](docs/prd/2026-12-09-provider-neutral-nse-bhavcopy-market-data-prd.md)
and the [automated scan workflow](docs/workflows/automated-nifty100-scan.md).

### Candidate Ordering & Anti-Manipulation Protection
* **Keep every validated candidate:** The scan has no fixed 5- or 10-stock
  candidate ceiling. It returns all policy-qualified candidates, ordered by the
  current ranking calculation for review; ranking is not portfolio allocation.
* **One-pass Nifty 200:** The tool evaluates each current Nifty 200 member once
  and tags the Nifty 100 subset. Nifty 200-only candidates remain alongside
  Nifty 100 candidates. `priority_validated_candidate_count` and
  `tier2_fallback_triggered` are informational cohort fields; neither applies a
  minimum Nifty 100 threshold or drops a qualifying candidate.
* **Exact Nifty 50 / Nifty Next 50 / Nifty 100 Scans:** These evaluate exactly the
  resolved membership of their universe with no cross-universe gap fill. Nifty 500
  is no longer a runtime scan universe; its historical evidence remains preserved.
* **Anti-Manipulation Filter:** Rejects newly listed IPOs ($< 120$ sessions), penny
  stocks ($< \text{INR } 50$), illiquid small-caps
  ($< \text{INR } 25\text{ Cr / day}$ turnover), and circuit-locked stocks
  ($< 2.0\%$ distance).

## Live read-only broker records

Register a broker account once, then read its current holdings, positions,
order book, trade book, and GTT rules live. The registry stores only a
non-secret credential reference; credentials stay in the environment (for
example, injected by Doppler). **No CSV or portfolio snapshot is stored.**

```bash
portfolio accounts add --storage-root PRIVATE_ROOT \
  --broker angel-one --account-id angel-main \
  --display-name "Angel One main" --credential-prefix ANGEL_ONE

portfolio accounts list --storage-root PRIVATE_ROOT

portfolio review --storage-root PRIVATE_ROOT --account angel-main
portfolio snapshot --storage-root PRIVATE_ROOT --account angel-main --output json
portfolio gtt --storage-root PRIVATE_ROOT --account angel-main
```

The private on-demand four-session Selective Sizing review, opening-inventory
proposal and persistent ledger commands live in
[rotation4_readiness.py](research/rotation_challenger/rotation4_readiness.py)
(`opening-proposal`, `initialize-ledger`, `review`). They read the same
registered account and retained ranking/action evidence read-only, write only
private cache artifacts (`0600`), and report explicit blockers (including
missing confirmed opening ledger, unresolved payout/GTT/action evidence,
insufficient reference history or a changed/stale second read) instead of
fabricating quantities. See the
[readiness PRD](docs/prd/2026-12-21-rotation4-portfolio-readiness.md) and
[usage guide](docs/agent-usage.md#private-4-session-selective-sizing-review-commands).

The prefix resolves four environment variables: `ANGEL_ONE_API_KEY`,
`ANGEL_ONE_CLIENT_CODE`, `ANGEL_ONE_PIN`, and `ANGEL_ONE_TOTP_SECRET`. Use a
distinct prefix for each account. `add` checks all four, performs a read-only
login, and stores only the reference plus an HMAC identity fingerprint.

`snapshot` returns all five sections in one versioned envelope; `holdings`,
`positions`, `orders`, `trades`, and `gtt` return one section each. Every
command performs a read-only login. Only login, the read-only RMS funds and GTT detail endpoints and the five record endpoints
are allowlisted; order placement, modification, cancellation, position
conversion, and GTT mutation are not implemented. Section failures are
explicit and do not erase successful sections in a snapshot. The registry is
`0600` inside a `0700` directory. Exit codes are `0` success, `1`
domain/stored-state failure or an incomplete snapshot, and `2` invalid request,
unsafe path, unsupported schema, credential/auth/provider failure, parser
failure, or internal error. Failures are a redacted JSON envelope on stderr.
See [Plan 84](docs/plans/84-live-broker-portfolio-accounts.md) and
[Plan 85](docs/plans/85-read-only-broker-records.md).

## Try single-stock research with a local assistant

Use the [single-stock research workflow](docs/workflows/single-stock-research.md)
for a reproducible synthetic demonstration of price behaviour, structure and
missing evidence through the existing CLI. It blocks network access and uses no
private captures or provider credentials. See the
[observed explanation and limitations](docs/workflows/single-stock-research-observation.md).
Then use the
[two-observation comparison workflow](docs/workflows/single-stock-research-comparison.md)
to explain deterministic changes between compatible admitted observations.
The separate live command still requires authorized acquisition and disclosure.

## Long-horizon research and portfolio review status

The research-only profile selector (`research-profiles`) exposes the seven core
profiles (Swing Growth V3/V4, Fast, Breadth, Defensive, Rank-First Daily and
Selective Sizing) and routes them to the existing engines without changing
strategy logic. Long-horizon studies remain exploratory reconstructed-history
research; no profile is promoted and no default, scheduled-paper, broker or live
behavior changed. The five consolidation PRs (#565, #566, #568, #564 and #570)
are merged on `main` in dependency order. The consolidated workspace covers:

- **Rotating allocation-count experiment:** Rotation-4 reproduced the frozen
  Selective Sizing baseline full-precision at both costs; no allocation variant
  cleared the strict 25% drawdown ceiling or 15% fallback floor. See
  [the report](research/rotation_challenger/selective_rotation_allocations_v1.md)
  and [dashboard](research/rotation_challenger/selective_rotation_allocations_v1.html).
- **Stock-selection Phase 0/1 evaluation:** corrected Nifty 500 scan and cohort
  outcomes, matched-cell weighting and frozen scanner/sizing arms found no
  qualifying promotion; altered-account paths with unverified marks remain
  explicit `BLOCKED` outcomes. See
  [the report](research/rotation_challenger/stock_selection_research_v1.md).
- **Pooled first-batch sizing:** `delivery_pooled.py` passes Q01–Q02 synthetic
  first-batch checks with exact shared-budget/cap/fee accounting; full-history
  pooled replay, real account evidence and Q11 verification remain pending.
  See [verified portfolio quantities](docs/prd/2026-12-20-verified-portfolio-quantities.md).
- **Private on-demand Rotation-4 readiness:** the read-only review CLI returns
  sanitized `BLOCKED` reports and withholds quantities until a confirmed opening
  ledger, payout/GTT semantics, corporate-action coverage, a 252-session live
  reference history and quote trading-status evidence exist. The 21 December
  open-market request returned `BLOCKED` with no ledger initialized and no order
  or GTT change. See
  [the readiness PRD](docs/prd/2026-12-21-rotation4-portfolio-readiness.md).

Authoritative details, evidence links and remaining work are in the
[long-horizon PRD](docs/prd/2026-12-15-long-horizon-swing-research-prd.md) and
[research profiles workflow](docs/workflows/research-profiles.md).

## What this project is—and is not

The product has two strict layers:

1. **This repository: deterministic research tool.** It owns point-in-time data,
   validation, calculations, backtesting, risk evidence, timestamps, and
   provenance.
2. **External AI assistant.** It consumes versioned structured facts and owns
   contextual reasoning and explanation. It must not invent missing facts or
   silently recompute them from raw OHLC data.

This repository is not an autonomous trading bot. It does not place broker
orders or guarantee returns. The swing segment excludes intraday trading,
futures, options, crypto, and generic multi-asset research. Long-term investment
research is a separate listed-equity segment; the current implementation only
fetches raw NSE financial-results payloads and does not yet provide parsed
statements or screens. Explicitly supplied listed stocks outside the Nifty 100
may use a capability only when their canonical identity and that capability's
required evidence are supported; they are not the primary swing research,
qualification, or default-workflow focus. See the
[codebase lifecycle](docs/codebase-lifecycle.md) for the full data-to-research
flow and current boundaries.

## Research responsibilities and dependencies

```text
Higher-level universe policy
  -> default point-in-time Nifty 50 + Nifty Next 50
     or an explicitly supplied supported listed equity
  -> bounded canonical listed-equity cohort
  -> Market regime
  -> Sector analysis
  -> Market structure
  -> Price action
  -> Liquidity / SMC
  -> Volume
  -> Relative strength
  -> Risk validation
  -> Structured research facts

External boundary:

Structured research facts
  -> AI reasoning
  -> Explainable recommendation or no-trade decision
```

The diagram describes product responsibilities, not a requirement that every
module succeed before any fact is visible.
[Issue #172](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/172)
governs the versioned migration to question-specific dependencies. Each fact
still requires its own identity, data, time, authority and integrity evidence;
unrelated missing context must not suppress an independently admitted result.

Universe selection and point-in-time index membership are higher-level policy.
Reusable feature cores consume explicit bounded canonical equity identities and
declare their required data capabilities; they return unsupported or
insufficient evidence instead of deciding index membership.

The planned product includes reproducible market-data ingestion, deterministic
research modules, bias-aware backtesting, risk validation, structured facts,
and read-only monitoring of supported listed-equity holdings. Default discovery,
research qualification, and validation concentrate on the point-in-time Nifty
100. Each module is specified, implemented, and validated separately; its
actual evidence dependencies govern execution rather than a universal chain.

## Current implementation status

**Live-provider note (2026-12-10):** the live daily path is the official
**NSE bhavcopy** provider described under
[Live daily data](#live-daily-data-official-nse-bhavcopy). The BharatStock
status and downloader text below is retained as historical/rollback evidence;
BharatStock is not the live provider and should not be renewed.

**Current delivery baseline:** [PR #185](https://github.com/krunaldodiya/SwingTradingAIAssistant/pull/185)
merged on September 11, 2026; #183 and #184 are closed/completed. It delivered
source-preserving BharatStock acquisition, exact capture reuse and independently
available member/feature facts. Historical Yahoo records below remain historical
delivery evidence, not an active Yahoo acquisition path.

**Delivered current-research slices:**
[#187](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/187)
delivered the explicit V2 current-stock research result through PR #196. It keeps
the unversioned V1 command while independently admitting one-, two- and
21-session BharatStock evidence into an integrated V5 envelope. Fresh regime,
Industry and event context are not acquired by this command. Issues #188 and
#189 delivered separate raw-price-context and bounded-refresh contracts;
#190 remains open for measured acquisition efficiency. Parent #172 remains open.
The separately recorded #186 PNB observation supports only its stated
capture-to-Price-Action scope, not V2 live-provider qualification or trading returns.

Use V2 only with an explicit closed question:

```bash
market-data research-current --symbol PNB \
  --storage-root /absolute/private/research-root \
  --contract-version v2 --question PRICE_BEHAVIOR --output json
```

`LATEST_COMPLETED_CANDLE` requires one completed official session;
`PRICE_BEHAVIOR` requires geometry plus two consecutive completed official
sessions; `CURRENT_STRUCTURE` requires exactly 21 completed official sessions;
and `INTEGRATED_CURRENT_RESEARCH` requires all of those price facts plus
independently retained Event, Market Regime, and Industry evidence. Missing
context or a local long-window failure makes only its dependent question/fact
not ready. V2 emits readiness facts, not a recommendation; it preserves the
invocation selection time separately from later evidence acquisition time.

## Same-observation research and candidate facts (Sprint 48)

[Issue #282](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/282)
implements [Plan 61 G01](docs/plans/61-first-use-gap-reconciliation.md) through
the additive public command below. Its delivery gates and release remain pending
in the live Issue.

```bash
market-data setup-research-current --symbol PNB --symbol RELIANCE \
  --storage-root /absolute/private/research-root --output json
```

Supply 1–10 distinct symbols and an absolute private storage root. For each stock,
one serial `INTEGRATED_CURRENT_RESEARCH` observation supplies both the unchanged
compact current-research report under `research` and the existing causal latest
upward-BOS candidate facts under `members`. The SDK is
`market_data.agent_setup_research.run_agent_setup_research_current(symbols,
storage_root, *, research)`; production CLI dispatch uses the existing V2 producer.
The command adds no refresh, provider, retained context or candidate store.

Candidate rows are MATCH, NO_MATCH or UNKNOWN. Missing candle geometry or
previous-close comparison does not hide independently admitted Structure facts.
Exit 0 means all required price/Structure projections are available; exit 1
returns a complete report with missing facts; exit 2 returns a fixed diagnostic
and no partial report. An all-NO_MATCH report can exit 0. Detection and availability
do not assess eligibility, entry confirmation, validity/expiry, persistent
lifecycle, AI interpretation quality or market effectiveness. Comparability
retains the existing contracts' separate scopes, with no shared acquisition
cutoff or inferred list membership.

For a deterministic demonstration without a live source call:

```bash
python examples/current_setup_research_demo.py --scenario positive
```

The demonstration explicitly labels its fixed synthetic evidence. It also covers
negative, insufficient, geometry-missing, comparison-missing, interrupted,
corrupt and invalid-request scenarios. It cannot qualify actual market use.

## Current raw price context (Issue #188 delivered)

The additive `current-price-context@v1` command, delivered through PR #197,
accepts an owner-private closed request for an explicit 1–50 canonical NSE-equity cohort:

```bash
market-data price-context-current \
  --input-file /absolute/private/current-price-context-request.json \
  --storage-root /absolute/private/research-root \
  --output json
```

The equivalent SDK is
`research_current_price_context_v1(request, storage_root, acquire_missing=False)`.
Both the absolute request file and the existing absolute owner-private storage
root are required; neither belongs in a public repository or command output.
Retained-only is the default and does not read credentials or call a provider.
`--acquire-missing` is the explicit, serial, bounded opt-in; it still requires
already-retained exact calendar coverage for the selected 21 sessions and the
physical download plan, otherwise it returns a typed calendar-prerequisite
outcome before any provider or credential effect. Results use only retained
Upstox raw completed-session provenance (`UPSTOX / RAW / 1d-derived-from-retained-1m`),
not BharatStock or adjusted prices. Literal `INDUSTRY` participation is local:
missing or unsupported retained Industry evidence does not suppress independent
raw facts. The command emits research facts, never an analytic recommendation,
live/provider proof, or a claim that missing evidence is neutral.

## Completed-session Volume context (Sprint 26)

`market-data volume-context-current` compares the latest completed session's
retained raw volume with its preceding 20-session mean. It returns an exact
ratio and above/equal/below relation for each admitted stock, with explicit
missing evidence and no provider calls. See the [CLI/SDK usage and boundaries](docs/volume-context.md)
and [Issue #226](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/226)
for the current delivery state. This feature is independent of agent V1–V4.

## Bounded current price-context refresh (Issue #189 delivered)

The additive `current-price-context@v2` boundary, delivered through PR #200, is selected only by
`--contract-version v2`; V1 remains the CLI default. V2 is still exactly one
bounded request/response pass—not polling, streaming, subscription, background
refresh, or a service. Its closed request owns one of `RETAINED_ONLY`,
`ACQUIRE_MISSING`, or `REFRESH_ONCE` and whether separately labelled
current-session evidence is included:

```bash
market-data price-context-current \
  --input-file /absolute/private/current-price-context-v2-request.json \
  --storage-root /absolute/private/research-root \
  --contract-version v2 --output json
```

The SDK is
`research_current_price_context_v2(request, storage_root, clock=None,
cancellation=None)`. `RETAINED_ONLY` has zero provider effects;
`ACQUIRE_MISSING` fills only admissible missing evidence; and `REFRESH_ONCE`
adds at most one requested Intraday V3 current-session pass per member after
missing completed evidence is handled. It does not force-refresh reusable
Calendar, Mapping, historical, corporate-action, or Industry evidence. The
result preserves an exact V1 completed-session result, keeps provisional
current-session observations separate, and publishes a bounded sanitized
per-source freshness ledger with immutable digests, closed states and exact
provider-call accounting. V1 schemas, canonical bytes, retained evidence, and
the default CLI remain compatible. The only V1 reader change is narrow and
additive: current-month provisional lookup uses canonical security ID so an old
alias can be read, but still requires the current mapping's exact provider
instrument key and the existing data/knowledge cutoffs. It performs no migration
or dual write. See
[Plan 36](docs/plans/36-bounded-current-price-context-refresh-contract.md) for
temporal, cancellation, conflict, and correction rules.

The repository contains the Nifty 50 market-data foundation and provider-free
research cores. Delivered behavior includes:

- the persistent downloader-v1 workflow for one, several, or all retained
  point-in-time Nifty 50 members, with Upstox raw historical/current candles,
  bounded shared resources, immutable monthly/provisional storage, provider-free
  coverage and `1m` through `1d` queries, and point-in-time universe, schedule,
  instrument, and corporate-action evidence;
- the Plan-19 current supplied-cohort path for bounded current price/volume
  facts and immutable temporal-availability records;
- the provider-neutral Plan-21 corporate-action screen, merged through PR #128
  as `cdb9ab1c2796356a3e9f604bdd5aeb404cf7519b`,
  with an Upstox retained-snapshot adapter and explicit nonexhaustive coverage;
- the separate Issue-127 adjusted-daily MVP, merged through
  [PR #129](https://github.com/krunaldodiya/SwingTradingAIAssistant/pull/129)
  as `c530ae3d6dc43714a71c1f874fe81ecb6b4944c6`, using explicit
  `YFINANCE` / `ADJUSTED` selection and supplied
  `isin`/`project_symbol`/`provider_symbol` mappings without changing Upstox raw
  candles;
- the Issue-132 canonical explicit-stock adjusted-close input, merged through
  [PR #133](https://github.com/krunaldodiya/SwingTradingAIAssistant/pull/133)
  as `847dfbdf7b6114cb736e00abf9126c995d30e828`;
- implemented `nifty50-market-regime@v1` deterministic exact-50 reduction and
  its fail-closed evidence boundary;
- Sprint 11 current Market Regime V2 comparability, with
  [Issue #116](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/116)
  closed/completed after [PR #124](https://github.com/krunaldodiya/SwingTradingAIAssistant/pull/124)
  merged reviewed head `d56120fb5966dffea32207b59f1edf0673b2e51b` as
  `f03edf3690e34e25a57b58a15450129e3bf9a5e9`, with 296 focused tests,
  2,867 full tests, 91.03% coverage, Ruff, Pyright, Vulture, build, sealed
  no-network and live current-prospective smokes, hosted Quality/build, and
  GitGuardian passed; and
- implemented `nifty50-sector-participation@v1` provider-free exact-50
  aggregation over the same-pass Market Regime handoff and point-in-time opaque
  sector labels.

The Market Regime and Sector Participation implementations preserve their
frozen Nifty 50 V1 cardinalities and contracts. They do not establish an
observed live result, effectiveness, or instrument-agnostic support. The
adjusted-daily MVP likewise remains a supplied Plan-19/Nifty-50-composed
boundary with incomplete canonical listed-equity identity.

[Plan 23](docs/plans/23-instrument-agnostic-feature-boundary-and-coupling-audit.md)
owns separate future migrations toward reusable listed-equity feature
boundaries. It does not reinterpret historical exact-50 V1 evidence, reopen
completed Issues #125/#127/#132, or extend the delivered Sprint 11 V2
comparability semantics.
Sprint 12 / [Issue #117](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/117)
is **closed/completed** under
[Plan 24](docs/plans/24-current-supplied-cohort-sector-analysis-contract.md).
[PR #135](https://github.com/krunaldodiya/SwingTradingAIAssistant/pull/135)
merged exact reviewed head `b8c416709ebae82879c5dceae603b141b0dd1fa8`
as merge commit `4dfa8ecd1854aec4b4b2181cf2d0310072f65b49`.
Independent exact-revision quality review returned **APPROVE** and security
review returned **PASS**. Local gates passed 2,991 tests at 90.82% coverage,
Ruff format/check, Pyright, Vulture 80, and build; hosted Quality/build and
GitGuardian also passed. Issue #117 is closed and its Project item is **Done**.

The delivered slice preserves the source's literal NSE Indices `Industry`
field; it does not claim official `Sector` taxonomy, Industry-to-Sector mapping,
historical classification, supplied-cohort index membership, live
participation, effectiveness, recommendation, order placement, or authority to
publish raw/member evidence. The official parser smoke admitted the exact
current 100-row, 6,610-byte artifact with SHA-256
`5d9a01187c02ace7837f1e2c9fb636458cf33bae6d39c6a7d815acc06e93ab85`;
that result is parser provenance only.

Sprint 13 / [Issue #118](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/118)
is **closed/completed** under
[Plan 25](docs/plans/25-current-supplied-cohort-event-notice-contract.md).
[PR #137](https://github.com/krunaldodiya/SwingTradingAIAssistant/pull/137)
merged independently reviewed head `2b65aa46f3f67552bf600675c6f1a5c09d363e12`
as merge commit `75ca9c3d3302f6d0a46ac772099c7b4d65e041c3`.
Independent functional review returned **APPROVE** and security review returned
**PASS**. Exact committed local gates passed Ruff format/check, Pyright 0/0,
Vulture 80, `uv build`, `git diff --check`, and 3,038 tests at 90.68%
coverage; hosted Quality/build and GitGuardian passed on the reviewed head.
Issue #118 is closed, its Delivery Project item is **Done**, and it is the
Sprint 13 milestone.

The delivered first slice accepts one operator-acquired, unfiltered official
NSE Equity `1D` corporate-announcement CSV only for attributed owner-private
personal/noncommercial local use. It binds the exact supplied canonical cohort,
provenance, typed failures, immutable archive-owned `known_at`, and
retain-before-return behavior; it has no automated collection, attachment fetch,
redistribution, sentiment, recommendation, signal, or order. The exact
8,016-byte, 20-row official artifact has SHA-256
`a395f454dd39b3befd14ac2f1b3e0dce312c8ba0441098b80e596be172749210`.
Production parse/project/real `StorageRootLease` archive-and-retry admitted one
`GODREJCP` / `INE102D01028` notice and returned
`NO_MATCHING_NOTICE_IN_SNAPSHOT` for `TCS` / `INE467B01029`; this is
parser/projection/retention evidence only, not source completeness, live
participation, historical coverage, commercial permission, correction lineage,
recommendation quality, or effectiveness.

Plan-25 event evidence remains prospectively archived and unavailable event
history remains explicit. Sprint 14 / [Issue #119](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/119)
is **DELIVERED/CLOSED — PR #140 MERGED; ISSUE #119 CLOSED/COMPLETED; DELIVERY PROJECT ITEM DONE; SPRINT 14 MILESTONE; EXACT REVIEWED HEAD APPROVED/PASSED; ALL REQUIRED CURRENT SMOKES, 852 FOCUSED, 3,400 FULL AT 89.53% COVERAGE, ALL EXACT-CURRENT LOCAL GATES, HOSTED QUALITY/BUILD, AND GITGUARDIAN PASSED** under
[Plan 27](docs/plans/27-current-same-pass-market-regime-contract.md). The owner
selected the current-only same-pass correction after operational evidence showed
zero usable Plan-20 21-object prospective inputs.

Official acquisition automation retained and validated the current exact
schedule, mapping, Industry, event, raw, and Plan-21 evidence. Fresh post-close
evidence passed with schedule SHA-256
`f50e7853ce91e3868678b40b5ece79beea0aa469317d348129e96b1c3b71b0a0`,
Industry SHA-256
`1a40e33a0febf458986a178bc76f7b0051f163718f2a8bc11a726ba70a39c0a9`,
and Event SHA-256
`fe77c222ccf73c9a90b7c94641f6e39055c5a4956467729fabda4c8a9ea4b297`.
The final 14-file focused portfolio passed **852 tests** with `--no-cov`.
The strict one-lease post-close `RELIANCE` positive passed for the 2026-08-26
decision session: 21 raw bars; Market Regime, Industry, and Packet `OBSERVED`;
partial `NOT_APPLICABLE`; Plan 21 `SCREENED`; Plan 22 `SUCCESS`; and guarded
retries preserved exact bytes, identities, and original times.

The mandatory Aug-27 market-hours `RELIANCE` positive passed on frozen
fingerprint
`61d5574bc6ae034cab471d3cc30b1b6d7aa891859c6c48c6eaf60f65224c541d`
during the actual active session. The decision cutoff was
`2026-08-27T04:29:06.612060Z` (`09:59:06` IST), and the effect deadline was
`2026-08-27T04:28:36.612060Z`. Composed schedule SHA-256
`fb4e60b4c9e62887211cd5083403a4b0dfca2ab4b95f1c7415b27c0c8e1ac9ae`
defined 2026-08-27 as `REGULAR`, 09:15–15:30 IST, with S0 2026-07-29 and S20
2026-08-26; the 2026-08-27 mapping observation was
`02e150b0b910f9ebe825b1c77f48126e4a0046073bf24ae767211fe66480bbf3`.

Raw was 21/21 `OBSERVED`; Plan 21 was `SCREENED`; live Plan 22 was `SUCCESS`
before the deadline; Market Data, Market Regime, Industry, and Packet were
`OBSERVED`; Event was `RETAINED`. Packet identity SHA-256 was
`cc3619cddcd2a35c73500947f40db863a5cb56df5a6aa377c2b0d91261556474`,
and context identity SHA-256 was
`e8b0371527994b39d6c905967c7814fce792fee627221cfd54cc51f65285153a`.
The requested partial was truthfully `UNAVAILABLE` /
`PARTIAL_MEMBER_MISSING` with zero rows, separately labelled
`PARTIAL_CURRENT_SESSION`, excluded from the completed grid and Market Regime,
nonfatal, and never substituted. Exact retries preserved bytes, identities, and
original times and caused zero effects; source remained unchanged and all
resources were closed.

Current Market Regime availability will not depend on prior tool runs. For each
bounded cutoff it resolves the latest 21 completed official sessions, admits
exact approved raw evidence available now, and retains the full grid with
truthful current `known_at` and `CURRENT_SAME_PASS_ONLY`; 0/1/7/30-day inactivity
cannot itself cause insufficiency. During market hours S20 is the prior completed
session; after the official close it may be today. An optional separately
labelled `PARTIAL_CURRENT_SESSION` is provisional context only and never a
completed close, Market Regime/Industry input, historical claim, signal,
recommendation, or order.

Plan-26 packet `@v1` is unpublished WIP superseded before delivery by Packet V2;
its 101 focused-test result remains historical WIP/repair evidence only. It will
not ship and no alias is authorized.

PR #140's two P2 blockers are fixed on the exact current source candidate 66-path
set. Active-session partial acquisition now requires canonical identity and an
effective provider mapping valid on the active date before any partial query;
expired canonical or mapping validity performs zero partial queries. Industry V2
preserves the schema-specific legacy/current source URL and Packet attribution.

The mandatory Aug-27 market-hours `RELIANCE` positive rerun **PASSED** on exact
current source candidate 66-path fingerprint
`3940ffe433887360c2744507c4075ac2404ffcd1482b2799380d26776623229e` at cutoff
`2026-08-27T08:18:59Z`. Raw, Market Regime, Industry, and Packet were
`OBSERVED`; Plan 21 was `SCREENED`; Plan 22 was `SUCCESS`. Active-date canonical
and mapping validity passed before the partial path returned `UNAVAILABLE` /
`PARTIAL_MEMBER_MISSING` with zero rows. Industry and Packet retained the current
`nsearchives.nseindia.com` URL attribution. Exact retries preserved bytes,
identities, and original times and caused zero provider effects. The prior
post-close positive, earlier Aug-27 market-hours positive, genuine IRCTC
negative, and exact 66-path set remain preserved.

The exact-current full suite passed **3,400 tests at 89.53% total coverage**
against the **87%** threshold, and the 14-file focused portfolio passed 852 tests.
All exact-current local gates pass: Ruff format/check over 275 files, Pyright 0/0,
Vulture at 80%, `git diff --check`, `uv build` producing sdist and wheel, and clean
installed-wheel imports/runtime checks. Installed runtime identities are raw
`8d99ebe8781d48d6a45a331878ff3a730bd23237c152e5837797c003c71d047b`,
Industry V2 `e8e4c5408afe49e4f99484c0ab8a23cc897dfb3a34b84d00f7230405e7d93f29`,
Market Regime V3 `74928b2b190e0e676ebb88fd4df5ae3d3856edaf8a08694da325393543a3542a`,
and Packet V2 `a36e3f42a773f0d533dcfbc3726b83c800028bdf9f11bcae299e176eb020a4ea`.
PR #140 merged exact reviewed head
`0236942ced7127bc7220282d71e2cc35f0ff0c05` to `main` as merge commit
`893c2127fac6ab7a2f3f416e315aee26d8b06b4f`. Exact functional review returned
**APPROVE** and exact privacy/provenance review returned **PASS**. Hosted
Quality/build and GitGuardian passed. Issue #119 is closed/completed, its
Delivery Project item is **Done**, and this is the Sprint 14 milestone. Sprint
14 is delivered and closed as a research-only capability: no autonomous trading,
financial advice, guaranteed outcome, or broker order placement is delivered.

Ten review blockers are fixed locally without a new subsystem: the two PR #140
P2 fixes for active-date partial canonical/mapping validity and schema-specific
Industry/Packet URL attribution; late
completion-marker retry guards; zero-redirect enforcement; restored global
`ScheduleSession` kind compatibility with the exact `REGULAR`/`SPECIAL` gate
kept Plan-27-only; Industry V1 compatibility; Event legacy adoption; 62-day
month-start acquisition; pre-Plan-22 deadline enforcement; and corrected
Plan-24 wording.

The directory-edge `st_nlink` portability fix remains in place without
weakening leaf metadata checks; exact source-file checks remain enforced and
the dependent runtime identity manifests remain current. Plan-27 cohort bridge
mappings remain implemented, including truthful Plan-22 suppression after
upstream raw or screen insufficiency.

Owner platform boundary: the native supported target is POSIX-style macOS and
Linux with identical evidence guarantees. Native Windows is unsupported and not
claimed; Windows users use Linux through WSL2 or Docker. Hosted Quality/build and GitGuardian passed on the exact reviewed head.

The fresh current-byte genuine IRCTC production negative passed with the exact
`NO_TRADE` outcome: raw `INSUFFICIENT` / `RAW_ACQUISITION_UNAVAILABLE`; Market
Regime V3 insufficient; Plan 22 `NOT_ATTEMPTED` upstream; Industry V2
`UNSUPPORTED` with `MARKET_REGIME_UNAVAILABLE` and
`CLASSIFICATION_MEMBER_UNSUPPORTED`; and Packet insufficient with the exact
ledger, five null AI facts, and mandatory `NO_TRADE`. Guarded V3, Industry,
event, and Packet retries preserved exact bytes, identities, and original times.
All required current smokes have passed: the retained post-close `RELIANCE`
positive, mandatory market-hours `RELIANCE` positive, and genuine IRCTC
negative. The two positive modes remain separate; neither substitutes for the
other. The two PR #140 P2 blockers are fixed. All exact-current local gates pass. PR #140 is merged; exact reviews and hosted gates passed; Issue #119 is closed/completed; its Delivery Project item is Done; Sprint 14 is delivered/closed as the research-only milestone, with no autonomous trading or financial-advice claim.

**BharatStock source path — #184 / #183:**
[Issue #184](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/184)
governs the complete daily-provider cutover;
[Issue #183](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/183)
governs independent member outcomes.
[PR #185](https://github.com/krunaldodiya/SwingTradingAIAssistant/pull/185)
records exact-byte review, verification and delivery evidence.
The commands below describe source behavior, not a claimed PyPI publication.
See the [migration scope and evidence limits](docs/roadmap.md#bharatstock-migration-direction).
Historical Yahoo evidence retains its original labels and supported readers.

Upstox remains primary for live/raw OHLCV and retained corporate-action
screening. Direct BharatStock acquisition supplies separately labelled daily
prices under the accepted as-provided assumption, not a silent fallback, live
broker feed, total-return series, or strict point-in-time authority.
`NSE_EQ` is an Upstox exchange-segment identifier, not a second NSE API
integration. A caller-supplied canonical universe snapshot establishes
historical Nifty 50 membership and sector provenance; it does not supply prices
or make network requests.

Legacy persistent market-data commands require provenance-complete supplied NSE
schedule evidence and fail closed when it is unavailable. Current evidence
acquisition uses the explicitly approved NSE/Upstox composition policy, not a
generic exchange-calendar fallback. Strategy rules, recommendations, and broker
execution are not implemented.

## Single-stock current research

[#186](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/186) delivered
`current-stock-research@v1` through PR #191. Its completion evidence includes one
authorized real PNB capture-to-Price-Action observation, with no claim of general
provider qualification, trade eligibility or a new current result.
Use an existing empty owner-private directory (`0700`), or an admitted private
storage root. The command does not create the root or repair permissions:

```bash
market-data research-current \
  --symbol PNB \
  --storage-root /absolute/private/research-root \
  --output json
```

A cold invocation acquires the approved official calendar and Upstox BOD
mapping, then verifies the canonical stock through BharatStock. PNB is an
example, not a claim that its current evidence or trade eligibility is admitted.
The command selects the latest two officially completed sessions at invocation
time within a 32-calendar-day lookback. Its acquisition/publication ceiling is
30 minutes, capped before the next IST date; that future deadline never selects
a future close and is not a latency promise or forcible-cancellation guarantee.

Warm reuse validates exact retained evidence, current source/configuration
identities, same-day mapping/calendar freshness and the unchanged session
window before price access. `--refresh` forces the full two-session price
refresh. A changed day/window revalidates the bounded requirement; this is not
suffix-only incremental acquisition. Immutable captures and receipts survive
replacement of the private current-result locator.

JSON contains feature-local Price Action, source/basis labels, exact references,
actual knowledge times and scoped reasons—not raw bars, an observed whole
report, a corporate-action qualification or a trade recommendation. Exit `0`
means observed Price Action; `1` means a structured unavailable/insufficient
result. Invalid arguments or an unexpected internal failure return `2` with a
sanitized stderr code. Live provider use and real-stock validation still require
their exact authority; deterministic synthetic checks do not establish them.

## Structured daily OHLCV downloader

**Rollback/historical profile.** The live daily path is the official NSE
bhavcopy provider described above. This section documents the BharatStock
profile retained for rollback and historical replay; do not renew the
subscription. Pass `--provider nse-bhavcopy` for live downloads.

**Accepted operating assumption — 2026-09-10.** Use supplied BharatStock OHLCV
unchanged by default, assuming for now that the provider has adjusted it
correctly. The [owner decision](docs/roadmap.md#accepted-as-provided-ohlcv-decision-and-member-isolation)
supersedes waiting for field clarification before implementing this mode.
The earlier extra-factor finding remains historical evidence, not proof that
unchanged provider prices are wrong. Current review and delivery status belongs
to PR #185; independent review and release gates remain required.

This source revision exposes one `equity_data_downloader`
implementation for bounded direct BharatStock daily acquisition. Its CLI and
Python API use the same core. Parquet is the sole
persisted OHLCV source of truth. Persistent output never uses `Downloads` or an
arbitrary caller-selected file. Every invocation writes beneath one configured
structured-data root, whose default is:

```text
~/SwingTradingAIAssistantData
```

The derived layout is:

```text
# Live path
adjusted_daily/provider=nse-bhavcopy/request=<request-sha256>/data.parquet
# BharatStock rollback/historical replay
adjusted_daily/provider=bharatstock/request=<request-sha256>/data.parquet
```

DuckDB is the SQL query engine over those Parquet files; it is not a second
OHLCV copy. PyArrow is only the Parquet reader/writer library. Feather is not
used. There is no Yahoo cookie/timezone cache or Yahoo fallback. The utility
accepts between 1 and 100 explicit canonical ISIN/exchange/effective-symbol
identities and one inclusive date range. Each stock uses an identity lookup
followed by bounded price pages; acquisition is serial and does not retry.
It does not infer exchange calendars, canonical mappings, decision
cutoffs, capture revisions, or project evidence, so the resulting dataset
remains transport/research data rather than automatically qualified
capture-forward evidence.

Dataset publication is direct and mode-gated: the canonical `data.parquet` name
is created without replacement as mode 0600, written and validated through its
held descriptor, file- and directory-synced, then committed to immutable mode
0400. Reuse rejects mode-0600 content unless the complete Parquet schema,
schema and field metadata, rows, and request identity validate exactly.
Successful recovery syncs and commits that same held inode, then rereads and
revalidates its exact physical digest and full table before returning.
Publication never renames or unlinks a path, so canonical-name substitution
fails without moving or deleting another file.

Run from this source checkout with its locked dependencies:

```bash
uv sync
```

Provide the authorized account key through `BHARATSTOCK_API_KEY`; do not put
credentials in request files, command arguments, retained evidence, or logs.
Repeat `--instrument ISIN:EXCHANGE:SYMBOL` for each stock:

```bash
uv run equity-data-download \
  --instrument INE062A01020:NSE:SBIN \
  --instrument INE002A01018:NSE:RELIANCE \
  --start 2026-08-01 \
  --end 2026-08-28
```

Use `--storage-root /absolute/path` to configure a different single structured
data root. The selected root must be an existing absolute directory owned by the
invoking user with mode `0700`; relative, symlinked, shared, or extra-linked
storage is rejected before any provider call. The complete derived dataset
remains under that root; there is no arbitrary output-file option.

The downloader preserves supplied OHLCV unchanged and labels prices
`BHARATSTOCK_SOURCE_REPORTED_OHLC`. It does not apply `adjustment_factor` to
OHLC or volume. The former `apply_adjustment` API argument and
`--apply-adjustment` CLI flag are retired, not accepted as ignored options.
Original OHLC and separate optional adjustment fields remain retained as exact
decimal strings in the `source_*` columns. Processed OHLC columns use float64;
reuse validates them against the exact original source values.
The single volume field is never rescaled and is labelled `SOURCE_REPORTED`;
this does not certify exchange-raw units. No total-return equivalence is claimed.
The exact request identity binds ordered canonical instruments, dates,
provider `bharatstock-api@v1`, source-preserving configuration, and
schema/contract V5. Earlier schema identities cannot be reused as this contract.
An existing dataset is reused only
after its owner, permissions, singleton identity, metadata, complete schema, and
all OHLCV values pass validation; `REUSED` performs zero provider requests and
zero file writes. A different or expanded request, provider version, call
configuration, or schema is a new coherent adjusted-price snapshot; the
downloader never appends a new adjustment vintage to old rows.

The same behavior is available as a Python API:

```python
from datetime import date

from equity_data_downloader import download_daily_ohlcv
from swing_trading_ai_assistant.market_data.bharatstock import BharatStockInstrument

receipt = download_daily_ohlcv(
    (
        BharatStockInstrument("INE062A01020", "NSE", "SBIN"),
        BharatStockInstrument("INE002A01018", "NSE", "RELIANCE"),
    ),
    date(2026, 8, 1),
    date(2026, 8, 28),
)
```

The receipt reports canonical instruments, request identity, requested period,
row count, per-instrument row counts, provider version, retrieval time, and
derived Parquet path. A member-local missing history contributes zero rows;
shared authentication, authorization, quota, transport, or provider failures
stop the run. This transport receipt is not a claim of complete research.

Existing Yahoo V2 Parquet remains readable through
`equity_data_downloader.read_retained_yahoo_daily_ohlcv_v2(symbols, start, end,
storage_root=None, *, provider_version="1.6.0")`. Supply the original symbol
tuple, inclusive dates, storage root, and provider version. Its distinct
`RetainedYahooDatasetReceiptV2` preserves the original request identity, Yahoo
price/volume labels, retrieval time, counts, and path. This is a read-only
operation: no provider client, cache creation, download, repair, conversion, or
BharatStock identity is involved. Missing or corrupt evidence fails closed.



## Sprint 4 historical evidence census

The provider-free `historical-census` command consumes an explicit retained evidence seal and emits the canonical strict point-in-time census. It never downloads data. The retained Sprint 4 sample is classified `EXPLORATORY_DEVELOPMENT`; its result cannot support prediction, claimed accuracy, strategy or profitability acceptance, or a trade recommendation.

```bash
uv run historical-census \
  --seal /path/to/retained-nifty50-evidence-seal-v1.json \
  --evidence-seal-sha256 <64-hex-seal-file-digest> \
  --universe /path/to/nifty50-universe.json \
  --schedule /path/to/july-schedule.json \
  --schedule /path/to/august-schedule.json \
  --data-manifest /path/to/coverage-all50-provider-free.json \
  --observation-cutoff 2026-08-12T15:30:00Z \
  --code-sha <40-hex-git-sha> \
  --configuration-sha256 <64-hex-configuration-digest>
```

The command fails closed when the seal is missing or malformed and reports zero provider attempts on successful output. Exact semantics and evidence limitations are frozen in [Plan 10](docs/plans/10-five-session-opportunity-census-contract.md).

## Downloader v1 quickstart

Requirements:

- Python 3.11 or newer;
- [`uv`](https://docs.astral.sh/uv/); and
- for real provider requests, a current Upstox access token or read-only
  Analytics Token supplied through `UPSTOX_ACCESS_TOKEN`. The controlled proof
  below needs no credential.

Install the locked development environment:

```bash
uv sync --extra dev
```

Run the credential-free controlled end-to-end proof. It persists verified
one-minute data, repeats with zero requests, and exercises provider-free
coverage plus `1m`, `5m`, and `1d` queries:

```bash
uv run --extra dev pytest \
  tests/market_data/test_sprint3_quickstart.py \
  --no-cov -q
```

Prove the distributable artifact independently of the source checkout. Use a
fresh path for each proof:

```bash
uv build
uv venv /var/tmp/swing-downloader-v1-venv
uv pip install --python /var/tmp/swing-downloader-v1-venv/bin/python \
  dist/swing_trading_ai_assistant-0.1.0-py3-none-any.whl
/var/tmp/swing-downloader-v1-venv/bin/market-data --help
```

For approved canonical universe/schedule files and an environment-only Upstox
credential, a bounded multi-symbol closed-month workflow is:

```bash
uv run market-data download \
  --segment NSE_EQ --symbols RELIANCE,SBIN,TCS --workers 3 \
  --from 2026-07-01 --to 2026-07-31 \
  --universe-file /var/tmp/nifty50-universe.json \
  --universe-as-of 2026-07-31 \
  --schedule-file /var/tmp/nse-schedule.json \
  --output json

uv run market-data coverage \
  --segment NSE_EQ --symbols RELIANCE,SBIN,TCS --workers 3 \
  --from 2026-07-01 --to 2026-07-31 \
  --output json

uv run market-data query \
  --segment NSE_EQ --symbols RELIANCE,SBIN,TCS --workers 3 \
  --from 2026-07-01 --to 2026-07-01 --timeframe 1m \
  --fields ts,open,high,low,close,volume --max-rows 1000 \
  --output json

uv run market-data query \
  --segment NSE_EQ --symbol SBIN \
  --from 2026-07-01 --to 2026-07-01 --timeframe 15m \
  --fields ts,open,high,low,close,volume --max-rows 100 \
  --output json
```

Use `--universe nifty50-current` instead of `--symbols` to operate on all 50
members retained for the request's point-in-time cutoff. Dates are inclusive.
Persistent commands default to `~/SwingTradingAIAssistantData` and create that
directory recursively when it is missing. Override it with
`--storage-root /absolute/path`; a missing override is also created recursively.
Read each JSON `outcome`, per-symbol result, and typed month evidence before
retrying. Never manually edit catalog, manifest, schedule, snapshot, or Parquet
files; correct the dependency or unsafe path and rerun the same command.
Verified repeats and all coverage/query commands make zero provider requests.

### Current month through the latest completed minute

A range ending in the current month is supported. Closed months remain
immutable; the current month is explicitly `PROVISIONAL` and advances only
through the latest completed authoritative session minute. A later invocation
fetches only the suffix after the last persisted point and atomically
publishes a new snapshot rather than overwriting the previously retained one.

```bash
uv run market-data download \
  --segment NSE_EQ --symbol RELIANCE \
  --from 2026-08-01 --to 2026-08-12 \
  --schedule-file /var/tmp/nse-current-schedule.json \
  --output json

uv run market-data query \
  --segment NSE_EQ --symbol RELIANCE \
  --from 2026-08-01 --to 2026-08-12 --timeframe 5m \
  --fields ts,open,high,low,close,volume --max-rows 5000 \
  --output json
```

If the range crosses from closed months into the current month, also pass
`--closed-schedule-file` for the closed-month evidence. Coverage and query stay
available while another process owns the exclusive writer; they read the last
atomically published snapshot. No current month is falsely labelled as a fully
verified closed month.

`1d` and the approved higher intraday views are derived only from complete
authoritative sessions in verified/provisional `1m` evidence. They never make a
second historical request. Raw candles are never rewritten for corporate
actions; the Python provenance boundary reports adjusted prices and historical
symbol changes as unsupported until separate versioned specifications exist.

The controlled proof contains no credential or private market data. The Sprint
3 release record distinguishes deterministic tests, sanitized Upstox live
evidence, clean package installation, and hosted CI; none substitutes for
another.

## Run the Upstox diagnostic

Create a local `.env` from `.env.example` and set the token:

```dotenv
UPSTOX_ACCESS_TOKEN=your-current-token
```

Run the diagnostic with its default recent date window:

```bash
uv run market-data probe-upstox \
  --segment NSE_EQ \
  --symbol RELIANCE
```

Or supply real ISO dates explicitly:

```bash
uv run market-data probe-upstox \
  --segment NSE_EQ \
  --symbol RELIANCE \
  --from 2026-08-03 \
  --to 2026-08-03
```

`YYYY-MM-DD` describes the required format; do not pass those letters literally.
Use `uv run market-data probe-upstox --help` for the current options.

The diagnostic keeps candles in memory and emits only HTTP status, row count,
first/last timestamp, and schema validity. It never prints the token or writes
candle data. Recognized provider, payload, and credential failures produce only
`probe_failed` on stderr and exit code `2`; exception-class suffixes are not
published. An unexpected implementation failure produces only `internal_error`
on stderr, empty stdout, and exit code `2`. Argument-parser rejection produces
only `request_invalid`; existing command-specific admission diagnostics remain
sanitized.

An internal error does not mean that retained market evidence is missing or
corrupt. Do not delete or relabel evidence, silently switch providers, or publish
a partial result. Preserve the private inputs and report only the command name,
software version, and fixed failure code—not arguments, paths, exception text,
tracebacks, credentials, or provider payloads. The complete
[internal-error policy](docs/architecture-freeze-v1.md#internal-errors-and-operator-diagnostics)
also defines the unchanged V1 coverage/query generic-failure envelope.

Credentials, broker sessions, generated datasets, and private market data must never be committed.

## Project documentation

- [Codebase lifecycle](docs/codebase-lifecycle.md): how the data, research,
  evaluation, and user-facing surfaces fit together.
- [Architecture freeze](docs/architecture-freeze-v1.md): authoritative mission,
  module boundaries, and exclusions.
- [Roadmap](docs/roadmap.md): phased product direction.
- [Beyond-16% roadmap PRD and current ten-milestone status](docs/prd/2026-12-29-beyond-16pct-cagr-roadmap-prd.md): live status, acceptance checks and issue/PR links.
- [Astra remediation PRD](docs/prd/2026-12-29-astra-review-remediation-prd.md): reconciliation of Work Items #651–#655.
- [Data foundation and Upstox ingestion plan](docs/plans/01-data-foundation-and-upstox-ingestion.md):
  downloader milestones and acceptance gates.
- [Sprint records](docs/sprints/README.md): committed work and retrospectives.
- [Plan 23 — Instrument-agnostic feature boundary and coupling audit](docs/plans/23-instrument-agnostic-feature-boundary-and-coupling-audit.md):
  owner decision, current coupling evidence, and ordered remediation slices.
- [Project notes](docs/notes/README.md): curated decisions, hypotheses, and
  external-reference assessments.
