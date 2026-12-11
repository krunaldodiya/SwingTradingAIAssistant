# Plan 91: Live portfolio heat, GTT stop audit & offline-safe sizing bridge (PR 1 / PRD Slice 1)

Status: **IMPLEMENTED 2026-12-11 — pending independent R4 review + PR (goal pause gate).** Freeze approved by owner 2026-12-11 (D1–D4 resolved as recommended, §9).
Date: 2026-12-11
Governing PRD: `docs/prd/2026-12-09-institutional-swing-risk-and-execution-prd.md`
(PRD sha256 at freeze draft: `808be2bfd79f759eec318ee11b1ca518249c6be09846d4d8bb7572bf963c4ee5`, 209 lines)
Issue: #515
Base: `main` @ `0fcc052eec85671fae7be5f51a3d07915a4d50ea`; branch `feat/portfolio-heat-gtt-audit`
Risk tier: **R4** (live account data adjacency; read-only connector only, no new credential handling)
Goal-mode note: no persistent goal facility exists in pi 1.9.1 (docs/extensions/tool catalog checked
2026-12-11) — executed under mandatory §5 fallback as an ordinary bounded workflow with the same
freeze/pause gates. This spec is that freeze draft.

## 1. Problem

Offline `portfolio_risk.py` gates backtests, but live holdings/GTT state never reaches the
daily scan/pass report: no ₹ heat, no unprotected-holding detection, no live sector counts,
no remaining risk/cash budget, no event alerts on held names. `GttRecord` carries no `isin`
while Angel One symbols may carry `-EQ` suffixes, so naive matching silently misclassifies
protection. There is no cash/funds endpoint in the connector allowlist (Plan 85), so equity
basis must be explicit, never assumed.

## 2. Scope

In: `portfolio/heat.py` + `portfolio heat` CLI; GTT classification/audit; sector + correlation
vs held; `HELD_EVENT_NOTICE_ALERT`; shock scenarios; `STALE_MARKET_EVIDENCE` freshness;
offline-safe `--portfolio-heat-json` sizing in `pass_report.py` and the premarket brief surface;
distinct stop labels; ADV20 liquidity cap; AST broker-decoupling test; runtime-manifest refresh.
Out: dynamic scaling/funnel/SQN/MC (PR 2); Stage-2/sector-RS/breakeven/staged label (PR 3);
`reconcile-paper` (PR 3); any order/GTT mutation; any funds-endpoint invention; credential
storage; ICT/SMC/crypto/F&O/intraday/leverage anything.

## 3. Frozen contracts (owner approval requested; open decisions D1–D4 in §9)

### 3.1 Session & fetch discipline
`portfolio heat` performs **exactly one** read-only login per invocation (broker sessions can be
invalidated by a second login). It fetches holdings + GTT rules within that one login via
`BrokerConnector` only. No other live command is run concurrently by this feature. See D1 on
positions/orders.

### 3.2 Heat output schema (JSON; table mirrors the same facts)
Envelope mirrors existing record envelopes: `schema_version`, `account_id`, `broker`,
`retrieved_at`, `limitations` (`BROKER_READ_ONLY`, `POINT_IN_TIME_SNAPSHOT`), plus:
- `summary`: `holdings_value_inr`, `cash_state` (`AVAILABLE`|`CASH_UNAVAILABLE`),
  `account_equity_inr` (null when unavailable), `equity_basis`
  (`TOTAL_EQUITY`|`HOLDINGS_VALUE_BASIS`), `protected_heat_inr`, `protected_heat_pct`
  (null + basis label when cash unavailable — never a silent holdings-as-equity %),
  `unprotected_notional_inr`, `remaining_heat_budget_inr` (null when basis unavailable),
  `remaining_slots` (existing 10-slot policy constant, read from policy — not redefined here).
- `holdings[]` (order: current value desc, then symbol — existing review ordering):
  `symbol`, `exchange`, `symbol_token`, `quantity`, `t1_quantity`, `average_price`,
  `last_price`, `current_value_inr`, `industry` + `industry_status`
  (`AVAILABLE`|`INDUSTRY_UNAVAILABLE`), `coverage_status`
  (`PROTECTED`|`PARTIALLY_PROTECTED_GTT`|`UNPROTECTED_NO_GTT`|`UNPROTECTED_UNKNOWN_GTT`),
  `protective_stop_inr` (null unless PROTECTED/PARTIAL), `covered_qty`, `uncovered_qty`,
  `open_risk_inr`, `entry_risk_inr`, `unprotected_notional_inr`, `event_notice_alert` (bool).
- `sector_counts`: live counts per mapped industry (unmapped under `INDUSTRY_UNAVAILABLE`).
- `shocks[]`: `{scenario, impact_inr, impact_pct_of_basis}` for worst-holding −10%,
  sector-cluster −10%, unprotected-gap −15% (basis labelled like equity basis).
- `freshness`: `{expected_session, latest_retained_session, state: FRESH|STALE_MARKET_EVIDENCE|UNAVAILABLE}`
  from retained artifacts only (never a live fetch inside heat sizing consumers).
- `limitations` additive labels: `CASH_UNAVAILABLE` / `INDUSTRY_UNAVAILABLE` /
  `LIQUIDITY_UNAVAILABLE` / `GTT_STATUS_UNKNOWN` appear in place (summary or row), never hidden.

### 3.3 Matching & classification (deterministic, fail-closed)
1. Held qty = `quantity + t1_quantity` (both from `HoldingRow`; odd-lot/T1 flagged in output,
   never sourced from `positions()` — see D1).
2. Match protective candidates by `(exchange, symbol_token)` first; fallback: normalised symbol
   (case-insensitive, strip trailing `-EQ`). `GttRecord.isin` does not exist — never used.
   `symbol_token=None` matches only via the symbol fallback.
3. Only `side == SELL` rules whose status is in the fixture-verified active allowlist count
   (allowlist seeded from adapter fixtures, e.g. `"NEW"` in `tests/portfolio/test_angel_one_records.py`;
   comparison case-insensitive after strip). Cancelled/triggered/expired/unknown statuses never count.
4. By type: `OCO` → `stoploss_trigger_price` operative iff `< last_price`;
   `SINGLE` → `trigger_price` operative iff `< last_price`. Sell rule with operative trigger
   `>= last_price` → `TARGET_LIMIT_ONLY` (reported, never protection). Unknown `gtt_type` or
   unknown status on an otherwise matching rule → row coverage `UNPROTECTED_UNKNOWN_GTT`.
5. Multiple protective rules for one holding: covered qty = min(held, Σ quantities of operative
   rules); stop for risk math = the operative trigger of the rule covering the first shares in
   stable `rule_id` order; partial remainder → `PARTIALLY_PROTECTED_GTT`.
6. `open_risk_inr = max(0,(last_price − stop)·covered_qty)`;
   `entry_risk_inr = max(0,(average_price − stop)·covered_qty)`; uncovered notional =
   `uncovered_qty · last_price` labelled uncapped.
7. Sector: retained universe/industry snapshot only; unmapped ⇒ `INDUSTRY_UNAVAILABLE`, no guessing.
   Correlation vs held: retained bars, existing semantics (60-session returns, cap 0.85,
   <20 overlap sessions ⇒ `CORRELATION_UNAVAILABLE`, never 0).
8. Events: held symbols ∩ retained event evidence ⇒ `HELD_EVENT_NOTICE_ALERT`
   (alert is a fact flag, never advice). Admitted sources are the retained
   corporate-action snapshots (by ISIN; premarket projection window
   for_session−7d…+30d) and the retained event-notice archive
   (`.current-event-notice-v1`, co-written by v2 retention; broadcast window
   today−7d…today) — the same sources the premarket brief projects. If those
   readers fail, the payload carries `EVENT_CONTEXT_UNAVAILABLE` instead of a
   silent all-clear.
9. Freshness: retained artifacts only; lagging latest session ⇒ `STALE_MARKET_EVIDENCE`.

### 3.4 Sizing bridge (offline-safe; no network in scan path)
- `pass_report.py` and the premarket brief gain optional `--portfolio-heat-json <path>`
  (absolute owner-private artifact produced by `portfolio heat --output json`).
  Omitted ⇒ today's outputs byte-identical. Unreadable/malformed ⇒ explicit warning label,
  report otherwise unaffected — never a crash, never a live fetch. `daily_after_close_scan.sh`
  passes the artifact only if a path is explicitly configured; it never invokes `portfolio`.
- Artifact is point-in-time context: consumers print its `retrieved_at` and age; no rejection
  on age in PR 1 (see D3).
- Stops on cards are always distinct: `v3_causal_stop_inr` (V3 scan, when present) and
  `eval_stop_inr = max(structural_10d_low, entry − 2.5·atr20)` bounded to ≤15% distance;
  `--sizing-stop-basis` selects which stop drives share math (default `eval_stop_inr`).
- `risk_shares = floor(risk_budget_inr / (entry − stop))` (stop ≥ entry ⇒ 0 + `STOP_NOT_BELOW_ENTRY`);
  `cash_capped_shares = floor(remaining_deployable_cash / entry)` (skipped + labelled when
  `CASH_UNAVAILABLE`); `adv20_capped_shares = floor(1.0% · median20_turnover_inr / entry)` where
  median20 turnover = median of `close·volume` over the retained bars already loaded for that
  symbol (same computation family as the scan safety turnover gate); insufficient bars/volume ⇒
  `LIQUIDITY_UNAVAILABLE` and ADV cap skipped-with-label (see D2). The 1.0% default ships only
  with sensitivity evidence in this spec's implementation PR (0.5%/1%/2% rows reported).
- Emitted per candidate: `shares = min(...)`, `deployed_inr`, `risk_inr`, `risk_pct`,
  `sector_headroom_ok`, `max_corr_vs_held`, stop basis used. No sizing is emitted for
  non-actionable outcomes.

### 3.5 Exit codes
Reuse portfolio conventions: `0` facts established (flags like `UNPROTECTED_NO_GTT` are facts,
not failures); `1` domain/stored-state (account not found, registry corrupt); `2` credential/
auth/provider/malformed/internal. Redacted JSON envelope on stderr for `2`, per Plan 84/85.

## 4. Adversarial matrix (tests-first; every row is a failing-before-passing test)

| Case | Expected |
|---|---|
| GTT symbol `ABC-EQ` vs holding token match | matched via token; `-EQ` fallback only if token absent |
| `gtt_type` unknown / status unknown (e.g. `"NEW2"`) | `UNPROTECTED_UNKNOWN_GTT`, zero protection counted |
| Sell trigger ≥ last price | `TARGET_LIMIT_ONLY`, `UNPROTECTED_NO_GTT` |
| Two GTTs sum qty > held | covered capped at held; partial label never exceeds held |
| `t1_quantity > 0` | included once, flagged; positions never consulted (D1) |
| No cash override | `CASH_UNAVAILABLE`, heat-% labelled `HOLDINGS_VALUE_BASIS`, cash cap skipped+labelled |
| Industry unmapped | `INDUSTRY_UNAVAILABLE`, sector counts exclude with label |
| <20 overlapping sessions for correlation | `CORRELATION_UNAVAILABLE` (never 0.0) |
| Volume missing / <20 bars for ADV20 | `LIQUIDITY_UNAVAILABLE`, ADV cap skipped+labelled (D2) |
| Heat artifact malformed/stale/missing in pass_report | warning label, report unaffected, zero network |
| Stop ≥ entry in sizing | shares 0 + `STOP_NOT_BELOW_ENTRY` |
| Held symbol in event notices | `HELD_EVENT_NOTICE_ALERT=true` on that row + summary count |
| Retained bars lag expected session | `STALE_MARKET_EVIDENCE` |

## 5. File ownership

New: `src/swing_trading_ai_assistant/portfolio/heat.py`, `tests/portfolio/test_portfolio_heat.py`,
this plan. Edit: `portfolio/cli.py` (subcommand only), `scripts/pass_report.py` (+ its tests),
premarket brief surface (`scripts/premarket_brief.sh` plumbing only if the brief CLI gains the flag),
`docs/agent-usage.md` (portfolio section), affected `*_runtime_identity_manifest.py` digests,
`docs/prd/...` (add file as governing spec). Untouched: `portfolio/angel_one.py` adapters’ transport,
`market_data/` scan logic, `historical_evaluation/`, `desktop/`, MCP tools.
No other agent’s worktree/branch is written to.

## 6. Acceptance evidence (PRD §5 rows 1–2)

Row 1: multi-broker stub tests (ZERODHA-style fake connector + Angel fixture) covering §4 matrix,
ADV20 sizing, shocks, event alert. Row 2: pass-report tests proving zero network + clean
degradation + distinct stop labels. Plus §3.5 exits, AST decoupling test (§2), ≥87% branch
coverage, pyright strict, ruff clean, `ensure_source_permissions` clean.

## 7. Review ownership & gates

Coordinator: implementing session (this pi goal workflow). Independent functional/domain reviewer
and independent security/privacy/provenance reviewer on exact committed bytes (neither may be the
implementer); coordinator re-verifies full SHA + tree + clean worktree before/after review.
Any mismatch invalidates the review. Hosted CI must pass; merge via PR only.

## 8. Pause conditions (goal stops and reports, does not improvise)

Owner decision needed (D1–D4 below); any live broker call (credentials/protected effect);
missing fixture evidence for a GTT enum value (fail-closed `UNPROTECTED_UNKNOWN_GTT` stands —
implementation must not guess); scope creep toward PR 2/PR 3 items; conflicting shared-tree work;
review/release boundaries.

## 9. Owner decisions (RESOLVED 2026-12-11, all as recommended)

- **D1 — Fetch set:** recommended holdings+GTT only in one login (t1 from holdings; day orders are
  not standing stops, so positions/orders add double-count and session-invalidation risk for no
  protection value). PRD Slice 1 lists all four snapshots — approve the narrower fetch, or require all?
- **D2 — ADV20 unavailable behaviour:** recommended skip-cap-with-label (mirror CASH pattern)
  vs block sizing entirely (`shares=0`) until liquidity evidence exists.
- **D3 — Heat-artifact staleness in pass_report:** recommended print age + use as labelled context,
  never reject on age in PR 1. Alternative: reject artifacts older than the latest completed session.
- **D4 — Active-status allowlist:** seed `{NEW}` from fixtures and extend only with fixture evidence
  per broker adapter (recommended), vs attempting a broader guessed set (rejected: guessing is how
  target GTTs became "protection" in the first place).

**Resolved 2026-12-11:** D1 holdings+GTT only in one login; D2 skip ADV cap with
`LIQUIDITY_UNAVAILABLE` label; D3 label artifact age and still use; D4 fixture-seeded
`{NEW}` allowlist, fail-closed unknowns. Owner approval to proceed to tests-first
implementation recorded; the goal pauses again at review/release per §8.

## 10. Non-goals restated

No dynamic scaling, funnel, metrics/Monte Carlo, Stage-2/sector/breakeven/staged-label,
reconcile-paper, order placement/mutation, credential storage, funds endpoint, ICT/SMC concepts,
crypto/F&O/intraday/leverage, or changes to frozen `swing-analysis-policy@v1`.

## 11. Implementation evidence (2026-12-11, pending review)

- Heat core + CLI + pass_report/premarket bridge implemented per §3 (one login,
  holdings+GTT only per D1; ADV20 skip-with-label per D2; artifact age labelled and
  used per D3; fixture-seeded `{NEW}` allowlist per D4).
- Focused suites: 254 passed (`tests/portfolio/`, `test_portfolio_heat`,
  `test_pass_report_heat`, `test_pass_report`, premarket brief/runner).
- Lint/types: `ruff check` + `ruff format --check` clean on touched files;
  full-project `uv run pyright` = 0 errors. Runtime-identity manifests refreshed
  to a verified fixpoint (0 stale entries on re-audit).
- Full suite in this environment: 9,471 passed, 220 failed — every sampled failing
  file (historical_upstox_raw, open_month_download, stored_coverage_evaluator,
  catalog, public_preview_preparation) reproduces identically on the clean
  `0fcc052` tree (stash controls) and in the main checkout, i.e. pre-existing
  here and unrelated to this change; no touched-area test fails.
- Not yet done (pause gates): independent R4 functional + security/privacy reviews
  on exact committed bytes, hosted CI, PR creation/merge, live broker smoke
  (requires explicit owner credential approval). No live call was made.

## 12. Review-fix evidence (2026-12-11, bounded re-review pending)

Both R4 reviewers BLOCKED `ff8af65` (candidate identity held, no drift). Fixes,
tests-first, in disposition order: ADV20 now last-20-session median bound to the
scan session (was 20-largest-ever); summary equity basis computed from held
(qty+T1) rows, not the adapter's settled-only snapshot total; eval stop is the
walkforward parity stop (max of last-10-session low and entry−2.5·ATR, from
retained bars + member ATR) with the >15% risk-distance block, and both
`eval_stop_inr`/`v3_causal_stop_inr` are emitted as distinct fields with a Stop
column; heat-absent pass_report rows are byte-identical to base (sizing inputs
read from the members map, not added row keys); AST broker-decoupling test
added (175 files, 0 hits), ADV sensitivity test, second-broker (ZERODHA-style)
stub CLI test; artifact loader rejects deeply-nested/non-finite/shallow payloads
without raising; premarket embeds summary-only heat context; daily scan gains
`SWING_PORTFOLIO_HEAT_JSON` plumbing (never invokes `portfolio`); event-alert
sources corrected to the admitted retained sources with
`EVENT_CONTEXT_UNAVAILABLE` on reader failure; `remaining_heat_budget_inr` is
null when cash is unavailable (per §3.2); freshness UNKNOWN maps to UNAVAILABLE
with `latest_retained_session`; OCO trigger ≥ last is `TARGET_LIMIT_ONLY`;
absent-industry sector headroom is True; `GTT_STATUS_UNKNOWN` also fires on
UNKNOWN classification; heat/ADV constants read from policy
(`DEFAULT_MAX_HEAT_PCT`, `DEFAULT_MAX_SLOTS`).
Gates on the fix commit: 307 focused tests passed (portfolio, pass_report,
premarket, daily-scan runner), ruff clean, full `uv run pyright` 0 errors,
manifests re-refreshed to fixpoint. Bounded re-review by both original
reviewers requested on the new commit; no push/PR/live call yet.

## 12. Live-smoke follow-up (2026-12-11): GENERIC GTT classification

First live `portfolio heat` smoke (one read-only login, exit 0, no cash
override) completed successfully. A follow-up diagnostic GTT fetch
(counts/enums only) showed every live Angel One rule carries
`gtt_type='GENERIC'` with status `'NEW'` — not `SINGLE`/`OCO` — so matched
rules initially classified `UNPROTECTED_UNKNOWN_GTT` (fail-closed by
design, D4). All held-symbol triggers sat **above** last prices
(take-profit targets, hence no recognised stop protection), and one rule
sits on a different exchange than its holding, correctly unmatched.
Fix: `GENERIC` is classified exactly like `SINGLE` (operative
`trigger_price` iff 0 < trigger < last; `TARGET_LIMIT_ONLY` at/above).
Fixture tests use the observed enum strings with synthetic prices; no raw
payload, account values, or instrument tokens are recorded here. Unknown
types/statuses remain fail-closed UNKNOWN.
