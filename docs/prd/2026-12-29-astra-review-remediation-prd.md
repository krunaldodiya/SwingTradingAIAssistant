# Astra review remediation — five sequential work items and preregistered research experiments

Date: 2026-12-29 IST
Status: **owner-review PRD and execution contract**, status synchronized 2026-12-30 IST against `main` `aa434da1e7df41cbc90ec282519aa0d8216c5edb`. Sequential work items tracked in issues [#651](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/651)–[#655](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/655): #651 closed completed ([PR #650](https://github.com/krunaldodiya/SwingTradingAIAssistant/pull/650)); #652 closed completed ([PR #656](https://github.com/krunaldodiya/SwingTradingAIAssistant/pull/656), follow-ups [#663](https://github.com/krunaldodiya/SwingTradingAIAssistant/pull/663)/[#664](https://github.com/krunaldodiya/SwingTradingAIAssistant/pull/664)); #653 closed completed ([PR #657](https://github.com/krunaldodiya/SwingTradingAIAssistant/pull/657)); #654 remains open with partial scratch/issue-receipt results and data-blocked arms; #655 closed completed ([PR #658](https://github.com/krunaldodiya/SwingTradingAIAssistant/pull/658)) with residual local-worker packaging/performance limits tracked under [#637](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/637). See the [ten-milestone status snapshot](2026-12-29-beyond-16pct-cagr-roadmap-prd.md#current-ten-milestone-status-and-acceptance-checks). This PRD authorizes no strategy, default, broker, order, GTT, schedule, paid-data or live-trading change.

Governing audit: independent architecture and quantitative review of repository commit `19947bfc7f334f55dd8a44333daa00f803d8385a`. The audit's findings are fixed in dependency order without rewriting historical controls or relaxing existing risk and causality gates.

## 1. Collaboration protocol

- **Senior strategy and architecture reviewer — Astra 6.3 (ChatGPT / Codex Desktop):** high-level architecture audit, quantitative and strategy critique, falsifiable experiment design, and iterative review. Messages to Astra are privacy-safe and contain only code-derived, synthetic, or already-public evidence.
- **Autonomous orchestrator — Gemini (Antigravity Desktop):** roadmap prioritization, coordination of the senior review, enforcement of safety/privacy/CI gates, result review, merging of green PRs, and dispatch of concrete scoped execution tasks.
- **Execution worker — DeepSeek (`opencode-go/deepseek-v4.1-flash#max`, OpenCode Desktop):** implements one scoped PR at a time in an isolated worktree with offline tests, read-only backtests, and exact verification evidence.
- **Privacy-safe handoff rule:** never send or commit private cash balances, holdings, order quantities, order identifiers, credentials, tokens, account identifiers, or local absolute paths. Public repository paths are written relative to the repository root. Synthetic fixtures only in committed tests and public reports.
- **Sequential delivery rule:** each work item is one focused PR with its own tests and review. Shared files, frozen baselines, and retained artifacts remain serialized. A work item does not absorb or rewrite a later item.

## 2. Objective, honest baseline and cost realism

### 2.1 Target and gates

The research target is a non-leveraged, long-only pure-equity swing strategy with a **20–25%+ annualized CAGR minimum step-up** (`>25%` aspirational). It must respect strict causality, realistic costs, and a hard `<=25%` maximum-drawdown ceiling for formal promotion. No leverage, margin, derivatives, shorting, hindsight backfill, survivorship-biased universes, or relaxed gates are allowed.

Verified starting controls on the `2015-01-01..2026-12-14` panel (`2,961` sessions, ₹`10,00,000`, modeled 25/50 bps round-trip costs):

| Control | 25/50 bps net CAGR | 25/50 bps win rate | 25/50 bps max DD | Ex-2021 25/50 bps CAGR | Status |
|---|---|---|---|---|---|
| `NOVOL25_RETAIN` / `GATE_RANK_NOVOL_PLUS_RETAIN` | `16.18% / 14.21%` | `46.74% / 44.93%` | `26.07% / 27.34%` | `10.49% / 8.79%` | Exploratory in-sample leader; fails the `25%` DD ceiling; not a live/default promotion |
| `BASELINE_R4` | `14.83% / 12.43%` | `46.69% / 44.71%` | `26.19% / 28.80%` | — | Frozen formal comparison control |

The ex-2021 ablation is a fragility check, not a forecast. The `25/50` labels are not guaranteed flat total costs: the tariff model applies order-level brokerage, levies, DP charges and 0 or 12.5 additional bps per side, while the legacy backtest selection carries zero native fee. Synthetic equal entry/exit with one debit costs **`50.57 bps` on ₹`25,000` versus `29.33 bps` on ₹`1,00,000`** before stress. `BASELINE_R4` fee/gross traded value is about `20.13` and `34.06 bps` per rupee traded at the two modeled arms. Never add a second flat fee or label an adverse stress scenario as observed impact. Freeze current-tariff counterfactual evidence separately from historical effective tariffs, and validate DP grouping against actual depository debits and settlement (multiple orders, same-day offsets, external sells, reversals, partial fills).

### 2.2 Execution-realism guardrails

Preserve the old parity run unchanged. Separately test adverse 5/10/20 bps per side on raw executable prices, rounded adversely to exchange ticks, with no fill above a buy limit or below a sell limit. Respect the precommitted participation budget across sleeves and never reuse sale proceeds before settlement. A daily printed open alone cannot prove queue priority. Reconcile locks, suspensions, dividends, splits/bonus restrictions, delistings, transfers, and terminal proceeds. Never mark unknown losses as zero. Report both price-index and aligned dividend-inclusive comparisons without double-counting dividends.

## 3. Sequential work items

### 3.1 Work Item 1 — broker reconciliation, quantity/alias integrity, amendment gate and alert privacy ([#651](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/651), closed completed; PR #650 merged)

Implemented and Astra-approved in [PR #650](https://github.com/krunaldodiya/SwingTradingAIAssistant/pull/650), merged into `main` at `d1c5ef09`; issue #651 closed completed 2026-12-29:

- Shared strict whole-share, strictly-positive, status-aware order quantity resolution across the Angel One adapter and Rotation-4 auto-reconciliation; reject over-total or fractional fully populated counts and never infer fills from zero pending on cancellation/rejection.
- Strict alias resolution and conflict rejection for status, order type, filled/pending quantities, exact Decimal-paise prices, parent aliases, and timestamps. Symmetric `LIMIT` buy cap and sell floor checks in exact paise.
- Amended/ambiguous orders fail closed with `ORDER_REVISION_UNVERIFIED`; unsupported market/unknown states fail closed.
- Closed-enumeration `review_health_alert` redaction so unknown uppercase strings aggregate to `UNCLASSIFIED`.
- Independent trade-fill consistency checks and fractional informational `averageprice` precision preserved while execution prices remain strict paise.
- Symmetric full-datetime/time-only trade timestamp resolution: preserve the full datetime, anchor the time-only alias to its IST calendar date, preserve timezone offsets, compare absolute instants including date rollover, and validate the preserved date against the linked order session.

### 3.2 Work Item 2 — standalone collector post-fetch clock and timing provenance ([#652](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/652), closed completed; PR #656 merged)

Fixes the audit finding that standalone collectors in `src/swing_trading_ai_assistant/market_data/orthogonal_collectors.py` sampled the default clock before `fetch(...)`, allowing a synthetic receipt to precede the response, while the bundle path sampled after fetch returned. Implemented in [PR #656](https://github.com/krunaldodiya/SwingTradingAIAssistant/pull/656); issue #652 closed completed 2026-12-30 after the bounded prospective capture. Later [#663](https://github.com/krunaldodiya/SwingTradingAIAssistant/pull/663) and [#664](https://github.com/krunaldodiya/SwingTradingAIAssistant/pull/664) merged the live parser/alias fail-closed follow-ups; [#636](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/636) remains open for accumulating coverage history.

- Standalone collectors and `collect_daily_orthogonal_bundle(...)` share one causal clock helper. Request start is sampled immediately before `fetch(...)`; response completion/observation is sampled strictly after `fetch(...)` returns. Reversed clock samples fail closed with `ValueError`.
- Caller-provided `observed_at` cannot override or backdate fetched evidence: it is rejected, and combining `observed_at` with `clock` raises `ValueError`. Deterministic offline tests inject `clock` instead.
- Every receipt records distinct provenance fields: `request_started_at_ist`, `response_completed_at_ist` (alias-compatible with `observed_at_ist`), `first_usable_at_ist` (equal to response completion when `COLLECTED`, explicitly `None` otherwise), optional `decision_cutoff_ist`, and `eligible_for_decision_cutoff` computed only from response completion `<= decision_cutoff_ist`. `eligible_for_decision_cutoff` is timing-only; use `is_usable_for_decision(receipt)` to require `COLLECTED` status, a non-null `first_usable_at_ist`, and on-time completion.
- Exchange publication (`broadcast_at_ist`) remains strictly separate on announcements and board meetings and is never backfilled from request, response, or first-usable timestamps.
- Offline tests prove standalone default/injected clocks sample after fetch, explicit `observed_at` cannot backdate fetched evidence, reversed clocks fail closed, exact cutoff boundaries (`== cutoff` eligible, `+1us` ineligible) and all eight sources share timing invariants across standalone and bundle paths, non-collected receipts keep `first_usable_at_ist = None` and are unusable for decisions, missing exchange timestamps stay `None`, and the runtime identity manifest digest matches `orthogonal_collectors.py`.
- The bounded prospective free-source capture run remains a separate owner-authorized step: per-source `COLLECTED`/`UNAVAILABLE`/`BLOCKED_UPSTREAM`/`MALFORMED` receipts and a coverage summary with exact reason codes, zero paid APIs, zero credential/private-account access, zero anti-bot/CAPTCHA/proxy bypass, and zero automated timers. Never invent historical availability or backdate historical downloads; stop each unsupported feed separately.

### 3.3 Work Item 3 — Polars calendar/warm-up parity, retention cap and input identity ([#653](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/653), closed completed; PR #657 merged)

Fixes the three audit findings in `polars_backtest_kernel.py` and `forward_paper_shadow.py` without rewriting historical controls. Implemented in [PR #657](https://github.com/krunaldodiya/SwingTradingAIAssistant/pull/657) (`#653` closed completed 2026-12-29): the portable reference parity runner verified 4/4 exact 64-hex `nav_sha256`/`fills_sha256` matches for `BASELINE_R4` and `NOVOL25_RETAIN` at 25/50 bps on the 2,961-session panel. That is exact Python-control parity, not accelerated execution or a speed benchmark; [#637](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/637) remains open for the local worker/performance path.

The original required behavior:

- Require a complete authoritative session calendar with prehistory, including empty ranking sessions; distinguish missing calendar from missing features; freeze the observation that starts scoring. Test 99/100/101 observations, a missing session, 39/40-day boundaries, late corrections, flat windows, near ties, and slicing invariance.
- Freeze whether the industry-retention cap applies before or after retention as an explicit versioned arm; replicate the original rule for comparison; measure changed sessions; never silently rewrite historical controls. Test failed fills, a different active sleeve, same-issuer conflicts, and reduced shortlists. Shadow weights are never account orders.
- Bind ranked pool and breadth to the session and immutable input revision; use dated identity/action/adjustment snapshots; refuse conflicting duplicates, future revisions, and stale breadth; filter files and columns at scan time; lock the complete read/check/append transaction or guarantee a single writer, with concurrent identical/conflicting run tests.
- Restore one portable reproducible runner for exact historical `BASELINE_R4` and `NOVOL25_RETAIN` parity at 25 and 50 bps. Stop on any unexplained parity delta.

### 3.4 Work Item 4 — churn audit and preregistered structural experiments ([#654](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/654), open — partial)

The Work Item 3 exact-parity prerequisite is delivered in [PR #657](https://github.com/krunaldodiya/SwingTradingAIAssistant/pull/657). Issue #654 remains OPEN. The incumbent `NOVOL25_RETAIN` account is the primary subject and `BASELINE_R4` is the formal control. Use the same ranking, entry limits, four allocations, cash, exposure, exits, and constraints unless an arm explicitly changes one component. Run sequentially without stacking. No price from after the decision close may enter features or fills at that close. Freeze IDs, data digests, code revision, costs, and thresholds before reading outcomes.

#### METHOD-02 — turnover-matched random-entry twins

- Run at least `999` seeds on identical as-of eligibility, issuer/industry/liquidity limits, and turnover-matched retention.
- Preserve incumbents and randomize only feasible new-entry identities within predeclared strata. Predeclare common eligibility, deterministic infeasibility, and execution treatment; do not silently discard blocked paths.
- Compare against full eligible controls and common-mask controls. Report cash exposure, pre-cost P&L, cost difference, and residual net advantage. Decompose gross selection, cost, exposure, and residual net advantage to audit churn.
- Report the twin tail fraction `(1 + number of twins at least as good) / (1 + valid twins)` only with a justified exchangeable null. Five trials have minimum resolution `1/6`; weak designs are inconclusive.

#### EXEC-NET-01 — same-side order consolidation

- Establish the theoretical upper bound first. Count orders with identical session, ISIN, side, venue, product, settlement, and limit across all allocations before fills.
- Preserve original cash reservations and supply priority. For each group compare the sum of stand-alone costs with a single executed order cost on the same total, preserving the original unique DP debit count. Do not cross buys with sells, borrow, or change target quantities.
- Stop if one-sleeve scheduling leaves no groups or if annual savings (sum of daily fee differences divided by previous NAV, annualized with `252 / sessions`) are below `0.25 percentage points`.
- Otherwise replay grouped orders: allocate fills by reserved quantity with deterministic largest-remainder ties, allocate fees in paise, reconcile cash, and reject if the benefit requires extra fills or a capacity violation. This is an engineering improvement with limited upside.

#### TAIL-SWAP-01 — marginal downside overlap

- New entries only. For each selected new issuer, consider at most the next eligible unselected same-industry issuer in ranks `11–20` within `3` ranks, same trailing 60-session traded-value quintile, and same trailing 60-session volatility quintile.
- Require dated industry membership and `120` valid common raw-to-adjusted close returns known by `t`.
- Define `B` as the value-weighted held book excluding the candidate with weights fixed at `t`. For each of `B` and candidate `i`, mark the bottom `12` daily returns over `120` sessions (ties by earlier date). Define `J(i) = shared_tail_dates / 12`.
- If `J(selected) - J(alternate) >= 3/12`, replace only the eligible pair with the largest gap (ties by original rank). Keep target rupees fixed and repeat all caps. No existing book or inadequate data means unchanged.
- Reject if fewer than `100` changed evenings or `30` in either half, differential eligibility is below `90%` among otherwise matched pairs, `5%` daily expected shortfall worsens, or there is no drawdown improvement at both costs. Test again against random feasible replacements. Static classifications allow exploratory results only.

#### WIN-HOLD-01 — defer a discretionary trim once

- For a target that remains selected, let `H` be current shares, `T` the positive target shares below `H`, and `C` the current adjusted close.
- If `C` exceeds the highest adjusted close over the preceding `20` sessions, the position has positive net liquidation P&L at `t`, and its original rank is `<= 10`, defer `floor((H - T) / 2)` shares until that allocation's next eligible review, once per uninterrupted ownership episode.
- Never defer mandatory exits, liquidity, or risk reductions. Fund by reducing the lowest-ranked discretionary buys by the same target value before committing, without spending unconfirmed proceeds; if impossible, use control.
- Record incremental winner P&L, displaced buys, future losses, fees, and concentration. Reject on fewer than `100` distinct changes, aggregate gain lost excluding the `3` largest contributing issuers, weaker expected shortfall, or net deterioration in either half. Distinguish no sale from a purchase. No averaging down.

#### DELIVERY-01 — dated NSE delivery-percentage surprise

- Pending Milestone A delivery coverage of at least `95%` usable candidate-day coverage in each half and at least `100` matched evenings per half. Start with NSE archives and cross-check EQ delivery quantity and traded quantity between independent file layouts while recognizing the common exchange origin.
- Let `p = delivered / traded quantity`, and `r = percentile of p against the preceding 60 valid observations within 80 sessions`.
- Within the same evening and turnover quintile, compare `r >= 0.8` against `r <= 0.2`, matching pre-signal rank within `3`, industry, and volatility quintile. Primary forward horizon is `20` sessions next open to open; `5/10` are descriptive. Use each evening once.
- No publication proof means descriptive only. If the feed arrives late, use the latest observation available through `t - 1` consistently for the entire predeclared arm; no date-specific switching. Exclude unresolved action windows and label missingness.
- Only after the matched test passes, evaluate a `90%` frozen score plus `10%` within-top-20 percentile of `r` with a neutral missing value. Delivery is not proof of institutional buying.

#### UNIV-01 — point-in-time Nifty 750 / Nifty Total Market expansion

- Blocked until point-in-time historical rosters and corporate actions exist; otherwise mark `DEFERRED_DATA_GAP`.
- Reconstruct the additional `250` eligible names with effective and announcement dates and delisted histories. Use the existing eligibility floor plus `60-day` median traded value at least the contemporaneous Nifty 500 `20th` percentile and unchanged capacity constraints.
- Preserve the original `500` base ranks and score scale for an attribution arm. Compare full reranking separately to decompose membership effects from denominator effects, and apply the same expansion filters to a matched `500` control.
- Reject if missing effective dates, unsupported terminal returns, static survivors, wider spread assumptions, or tiny names explain the result. A broader list changes opportunity, not guaranteed alpha.

**Current outcome (2026-12-30):** the #654 receipt records exact control parity before each locally runnable arm. `EXEC-NET-01` is `STOP_BELOW_THRESHOLD` (savings far below `0.25 pp/yr`), `WIN-HOLD-01` is `REJECTED`, and `TAIL-SWAP-01` is `REJECTED` under the predeclared sample floor (exploratory static labels; one eligible pair / zero changed evenings). `METHOD-02` completed an exploratory 999-turnover-matched-twin audit (static October 2026 labels, survivor/amended cohort, fast fractional approximation and control-conditioning caveats; not promotion-grade); its retained read-only aggregate evidence, control checks, approximate-vs-exact discrepancies, settings, seed schedule, costs and limitations are now preserved in [method_02_v1.md](../../research/rotation_challenger/method_02_v1.md) and [method_02_v1.json](../../research/rotation_challenger/method_02_v1.json) with deterministic verification in `tests/historical_evaluation/test_method_02_evidence.py`. The report and regression explicitly disclose that the retained JSON `0/999` counts and `p=0.001` fields compare fast fractional-engine twins to exact-engine controls (including exact common-mask/gross controls), not fair same-engine inference, and are confounded by fast-vs-exact and schedule differences; no same-engine p-values or significance are claimed. Like-for-like aggregate maxima versus schedule-matched fast controls are `15.570345%` vs `15.434132%` (25-bps net), `13.250242%` vs `13.204371%` (50-bps net on its shared 25-bps schedule, exposing the exact-50-schedule fast validation control `13.332650%` and exact 50 control `14.213170%` as a schedule mismatch), and `18.951130%` vs `18.605105%` (gross, with exact gross control `20.268570%` on a different schedule); at least one twin beats the matched fast control in each arm, exact same-engine counts are not derivable from aggregate evidence, and limitations/nonpromotion stand. The report explicitly records that a fresh full 999-twin re-execution still requires the original retained private data root and scratch snapshot/reference helper not in Git; the committed artifact is reproducible/verifiable aggregate evidence, not a standalone fresh rerun. The earlier five-seed random-twin diagnostic is an inconclusive/lightweight screen. The other arm results remain issue/scratch receipts; preserving their reproducible runner/input/config/output evidence remains open (milestone 4 in the [ten-milestone snapshot](2026-12-29-beyond-16pct-cagr-roadmap-prd.md#current-ten-milestone-status-and-acceptance-checks)). `DELIVERY-01` is data-blocked pending prospective coverage and `UNIV-01` remains `DEFERRED_DATA_GAP`. No strategy/default change.

### 3.5 Work Item 5 — isolated local engine worker and validated engine report envelope ([#655](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/655), closed completed; PR #658 merged; residual limits under #637)

The Work Item 3 exact-parity prerequisite is delivered in [PR #657](https://github.com/krunaldodiya/SwingTradingAIAssistant/pull/657). Implemented in [PR #658](https://github.com/krunaldodiya/SwingTradingAIAssistant/pull/658); issue #655 closed completed 2026-12-29. Keep `SWING_WEB_LOCAL_BACKTEST_ENABLED` defaulting to `false` until verified green. The live cold/warm benchmark on `main` @ `0fb2e0b8` was `684.00 s` cold / `651.61 s` warm with `5.91 GiB` peak RSS, exact metric parity on both controls, and three blockers under [#637](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/637): the web/worker interpreter lacks `pyarrow`/`polars`, `rotation_allocations.corrected_context()` prints debug text to stdout ahead of the JSON envelope, and latency/RSS are not interactive. Docker/worker packaging and benchmark verification therefore remain open while the flag stays false; see milestone 6 in the [ten-milestone snapshot](2026-12-29-beyond-16pct-cagr-roadmap-prd.md#current-ten-milestone-status-and-acceptance-checks).

- Replace the permissive synthetic report behavior in `web/research_browser/evaluation_source.py` with a separately validated engine envelope; never relabel a fixture as an engine report. Bind canonical profile, dates, cash, cost model, universe, input digests, and run revision to the job.
- Recompute accounting, dates, CAGR, drawdown, and net episode statistics against the engine series using the canonical definition.
- Unify the web profile strings with the four canonical kernel identifiers, deduplicate aliases after normalization, preserve unsupported errors, and isolate process-global phase overrides per worker process.
- Test report substitution, aliases, stale worker leases, and truncated output. Report immutable paginated details with exact aggregate counts. Benchmark cold/warm p50/p95, peak RSS, query, hash, features, rank, simulation, serialization, and full-request latency separately before changing limits.

## 4. Paired moving-block bootstrap decision protocol

Every experiment in Work Item 4 follows this preregistered decision protocol:

1. **Exact control parity first:** reproduce both `BASELINE_R4` and `NOVOL25_RETAIN` on the exact `2,961`-session panel at both modeled costs before every comparison. Require full source digests, normalized NAV/fill hashes, ordered decisions, corporate events, cash ledger, risk state, episodes, and every performance field. A portable committed runner is required; ranking modules or prior target lists alone are insufficient.
2. **Fixed windows and causality:** use 2015 as warm-up where necessary, `2016–2020` and `2021–2025` as fixed descriptive halves, and 2026 as partial. For genuinely causal folds, freeze estimates on 5 trailing complete years and score the following year, rolling one year at a time; exclude training labels whose exits cross the boundary. Keep prospective first-seen observations separate. Report continuous and fresh January starts with identical warm-up. Ex-2021 checks exclude trades spanning 2021 in matched studies. All already-inspected dates remain exploratory.
3. **Primary statistic and uncertainty:** predeclare the paired annualized log-growth difference `252 * mean(log(1 + r_arm) - log(1 + r_control))`; report calendar CAGR separately. Use `10,000` paired moving-block bootstrap resamples of `63`-session blocks, preserving same-day dependence, with `21`- and `126`-session block sensitivity. Recompute drawdown on every bootstrap path. Report uncertainty, not a precise probability from one crisis. For a claim of genuine improvement, require a positive one-sided lower bound with Holm adjustment across preregistered return claims; a weak interval is inconclusive. Sample floors are pragmatic stop rules, not power guarantees.
4. **Advancement thresholds (unrounded):** require maximum drawdown `<= 25%` and net CAGR `>= 15%` in both cost arms, positive paired growth in each half and ex-2021, no worse `5%` expected shortfall, and at least `+1.00 pp` CAGR or `+1.00 pp` episode win rate at standard cost without sacrificing growth at either cost. Report matched win rate, average gain/loss, net expectancy, exposure, time underwater, and worst year. Measure the `20–25%+` target separately. Never split episodes or book small wins to improve hit rate. A lower-risk arm that misses growth is a diagnostic only.
5. **Promotion and rejection:** a well-supported rejection completes the experiment and is recorded as negative evidence. Reject failed arms cleanly without threshold retuning. Prospective validation, forward-paper shadow evidence, independent review, and explicit owner approval remain separate; no live/default change follows from an experiment alone.

## 5. Scope and safety guardrails retained from the merged Work Item 2 PR

- Historical scope of [PR #656](https://github.com/krunaldodiya/SwingTradingAIAssistant/pull/656) (merged): `src/swing_trading_ai_assistant/market_data/orthogonal_collectors.py`, its digest entry in `src/swing_trading_ai_assistant/market_data/runtime_identity_manifest.py`, `tests/market_data/test_orthogonal_collectors.py`, and this PRD.
- Explicitly untouched by that PR: Work Item 1 broker/reconciliation files (`angel_one.py`, `rotation4_auto_reconcile.py`, `rotation4_readiness.py`), Work Item 3 `polars_backtest_kernel.py` and `forward_paper_shadow.py`, Work Item 5 `web/`, `pyproject.toml`, and `uv.lock`.
- Zero paid APIs, zero anti-bot/CAPTCHA/proxy bypass, zero live broker or order calls, zero private account data or local absolute paths in code/tests/PRD/PR, and zero automated timers installed.
- That PR referenced `Refs #652, #636` without closing them; Work Items 3–5 remained separate sequential PRs and are now reflected in §3 and the [ten-milestone snapshot](2026-12-29-beyond-16pct-cagr-roadmap-prd.md#current-ten-milestone-status-and-acceptance-checks).

## 6. References

- [Issue #651 — Work Item 1](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/651), [Issue #652 — Work Item 2](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/652), [Issue #653 — Work Item 3](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/653), [Issue #654 — Work Item 4](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/654), [Issue #655 — Work Item 5](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/655).
- Open milestone/work items: [#636](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/636), [#637](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/637), [#638](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/638), [#654](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/654), [#661](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/661).
- Merged remediation PRs: [#650](https://github.com/krunaldodiya/SwingTradingAIAssistant/pull/650) (Work Item 1, merged at `d1c5ef09`), [#656](https://github.com/krunaldodiya/SwingTradingAIAssistant/pull/656) (Work Item 2), [#657](https://github.com/krunaldodiya/SwingTradingAIAssistant/pull/657) (Work Item 3), [#658](https://github.com/krunaldodiya/SwingTradingAIAssistant/pull/658) (Work Item 5).
- [Beyond-16% CAGR roadmap PRD and ten-milestone snapshot](2026-12-29-beyond-16pct-cagr-roadmap-prd.md#current-ten-milestone-status-and-acceptance-checks), [research findings ledger](../notes/2026-12-25-research-findings-ledger.md), [forward-paper shadow tracker PRD](2026-12-27-forward-paper-shadow-tracker.md).
