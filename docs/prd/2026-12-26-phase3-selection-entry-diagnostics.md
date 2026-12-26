# Phase 3.1–3.2 selection, entry timing and confirmation diagnostics

26 December 2026 IST · Status: scoped and pre-registered before real Phase 3 calculation (research-only; no promotion)

Owner clarification (26 December 2026): Phase 3 includes measuring candidate improvements with past full-portfolio backtests, not only diagnostics. The primary results are the full-account backtests below against frozen Rotation-4 (net CAGR, win rate, maximum drawdown, recovery, exposure, fees, turnover and annual counts); missed-winner/unfilled-order and matched-order timing diagnostics remain supporting evidence.

Governing context: [delivery roadmap](../roadmap.md) Phase 3, [long-horizon swing research PRD](2026-12-15-long-horizon-swing-research-prd.md) stock-selection results (#568), and [research findings ledger](../notes/2026-12-25-research-findings-ledger.md). Owner direction (26 December 2026): start Phase 3 now; active window remains 2015–2026 Nifty 500 only, with Nifty 200 active work and 2010–2012 recovery/deferred Phase 2.6–2.9 work preserved read-only and out of scope. No paid provider, broker/order/GTT/ledger mutation, scheduled-paper change, baseline/strategy/policy/default change or live-trading approval.

## Decision and observable outcome

Phase 3.1–3.2 builds on the frozen #568 scanner findings without re-running or re-fitting rejected scanner arms. It produces a deterministic, read-only diagnostic over the frozen corrected Nifty 500 Rotation-4 Selective Sizing baseline (2,961 decision closes, 2015-01-01–2026-12-14, ₹10,00,000 capital, four rotating allocations, 25 bps standard and +25 bps stress = 50 bps modeled delivery costs) that:

1. carries forward the retained #568 selection evidence (baseline parity, final-10 versus next-10/matched-cell/raw-rank results and the predeclared failed E1–E4 scanner arms) and separately quantifies **selection-missed winners** among next-10 eligible alternatives;
2. counts **requested/unfilled purchase orders** and both new-entry and addition outcomes exactly from the frozen baseline selection events and next-open fills, with disjoint states and reconciling order-share totals;
3. counts **execution-missed winners** among selected new candidates not acquired by the baseline, separating unfunded requests, reserved-unfilled orders, partial/clipped orders and no-order cases, with forward outcomes and explicit unknown/censored handling; and
4. tests **entry timing and confirmation independently** on identical baseline new-entry fills using two pre-registered matched-order counterfactual arms: one-session timing delay (`T1`) and follow-through confirmation (`C1`); and
5. measures two pre-registered **full-portfolio Phase 3 candidate arms** over the complete frozen baseline with the unchanged engine and all other rules fixed, reporting net CAGR, win rate, maximum drawdown, recovery, exposure, fees, turnover and annual counts against the frozen baseline: purchase-pause timing (`T_EXTENSION_PAUSE`) and short-term trend confirmation (`C_SMA20_CONFIRMATION`).

The full-account arm measurements are the milestone's primary improvement results. The matched-order and diagnostic sections are supporting evidence and cannot promote a rule. Selection remains the frozen Rotation-4 scanner; no new selection arm is introduced because #568 already tested the frozen single-change selection arms and none passed its predeclared screen or account gates.

## Scope

In scope:

- New read-only Phase 3 module, full-account purchase-pause arm runner, diagnostic module, renderer, focused tests, deterministic tracked evidence (`research/rotation_challenger/phase3_selection_timing_v1.{json,md}` plus summary CSVs) and updates to the roadmap, findings ledger and this PRD's verification record.
- Read-only reuse of the retained corrected data root, retained rotation evidence and retained `stock_selection_research_v1.json`; source-fingerprint and artifact-hash provenance validation.
- Exact counts, reconciliations, uncertainty and explicit limitations.

Out of scope / unchanged:

- No new selection/ranking/gate rule, no change to `rotation.targets`, `selective_pooled`, `rotation_allocations`, execution engine, baseline/policy, V3/V4/V5, scheduled paper, broker, order, GTT, ledger, credential or provider behavior.
- No Phase 3.3–3.8 exits/retention/sizing experiments, no 8-gate ranking experiment, no Nifty 200 or 2010–2012 work, no modification to retained Phase 2/rotation artifacts, no deletion/migration of private data.
- No private account/holdings/quantities/attestation values; evidence contains only public market/strategy research data and sanitized aggregate/row diagnostics.

## Frozen definitions (pre-registered before real calculation)

### Baseline and evidence

- **Baseline:** corrected Nifty 500 Rotation-4 Selective Sizing (`allocation.corrected_context` panel matching `selective_rotation_allocations_v1.json` `context_sha256`/`data_content_sha256`; `stock_selection_research_v1.json` baseline metrics/hashes and recorded 78-module source fingerprints must validate). Standard cost 25 bps includes the modeled Angel One NSE delivery tariff; stress 50 bps adds 25 bps round-trip. Partial 2026 is included only as part of the frozen window and isolated in year tables.
- **Baseline replay:** re-runs only the frozen Rotation-4 baseline replay at 25 and 50 bps to recover its exact selection events/fills for the census; validates `nav_sha256`/`fills_sha256` against retained `stock_selection_research_v1.json`. It does not rerun scanner arms or modify context.
- **Selection evidence:** retained #568 E1–E4 scanner-arm outcomes, matched final-10 minus next-10 cells and baseline parity are re-validated and reported as carried-forward selection evidence; they are not recomputed or re-tuned.

### Unfilled purchase-order census

From each baseline review event (`review` decision close T, one sleeve, `held`, `shortlist`, `requested`, `reserved`) and next-session BUY fills at T+1 open (matched by sleeve and symbol):

- **Order base:** every requested symbol with `requested > 0`. End-of-sample review (no T+1 session) is `censored_end_of_sample` and excluded from fill-status denominators, not treated as unfilled or zero.
- **Disjoint fill state** for T+1 orders:
  - `filled_full`: `reserved > 0` and `filled == reserved`;
  - `partial_filled`: `0 < filled < reserved`;
  - `reserved_unfilled`: `reserved > 0` and `filled == 0`;
  - `unfunded`: `reserved == 0`.
- **Shortfall dimension** (separate, may overlap fill state): `fully_reserved` (`reserved == requested`), `partially_reserved` (`0 < reserved < requested`), `unfunded` (`reserved == 0`); the total `requested > reserved` count reconciles to `partially_reserved + unfunded`.
- **Request kind:** `new_entry` when the symbol is not in the event's sleeve `held` set; `addition` when it is held in that sleeve at decision close.
- **Reserved-unfilled reason:** `above_limit` (T+1 open > event limit), `liquidity_capacity` (positive volume cap below one share/fill), `missing_open`, `vetoed` (action/lock/block), or `other_unfilled`; `end_of_sample` handled above. Reasons are diagnostic and reconcile to `reserved_unfilled`.
- Report counts and requested/reserved/filled shares plus order counts by cost, year, regime, request kind and reason. Reconcile against retained #568 monthly attribution counters (`unfunded_requested_orders`, `reservation_clipped_orders` = requested > reserved, `unfilled_reserved_orders`, `partial_next_open_orders`, `end_of_sample_censored_orders`) and explain any definitional difference explicitly.

### Missed winners and normalized forward outcomes

- **Normalized forward outcome** for a selected or alternative symbol at decision close T and horizon H ∈ {5, 10, 20}: hypothetical buy at T+1 executable open and sell at T+1+H open using adjusted `context.panel[0]` bars, modeled round-trip delivery costs at the stated cost level (one-share normalized percentage; extra 25 bps stress included at 50 bps). If T+1 open or exit open is missing, or an action/lock occurs inside `T+1..T+1+H`, the outcome is `unknown`/`censored` and excluded from return means (never zero). Above-limit T+1 opens are reported separately as `above_limit` but remain observed only as a clearly labelled normalized price-path diagnostic (not actionable fills).
- **Execution-missed winner:** a `new_entry` requested order (`requested > 0`) with `filled == 0` (either `unfunded` or `reserved_unfilled`) whose observed 20-session normalized forward net return from T+1 open is **strictly positive**. Counts are reported at 5/10/20 sessions, with positive-winner counts, mean/median net return, winner/loser averages and share of all requested new-entry orders. These are hypothetical missed opportunities, not incremental portfolio P&L and not assumed avoidable or purchasable.
- **Partial/clipped candidate:** new-entry requested order with `0 < filled < requested`; counted separately as partially acquired (not a fully missed winner), with the same forward outcome reported as context only.
- **No-order candidate:** a new sleeve shortlist name (not held in that sleeve) with no requested order at all; counted separately where observable from the retained 25 bps review records and never mixed into unfilled-order counts.
- **Selection-missed winner:** a next-10 eligible alternative from the retained #568 evening record whose observed 20-session normalized forward net return is strictly positive; these are not unfilled orders or execution failures. Report counts, distinct symbols, mean/median/win rate and agreed overlap with final-10 context, separately by cost and year where useful.
- No rupee opportunity P&L is added to portfolio NAV; all missed-winner figures remain descriptive opportunity counts and normalized percentage outcomes.

### Full-account Phase 3 backtest arms (primary measurement)

Each arm uses the identical corrected Nifty 500 Rotation-4 Selective Sizing baseline replay (`matrix_account` engine path, same orders/rankings/flags/actions/locks/transfers/capacity/costs; no rule change except the single purchase-pause overlay merged into existing `entry_blocked` dates). Purchase-pause blocks only next-open BUY orders for the named symbol on the decision's next trading session; sells, exits, rankings, sizing, cash rules and subsequent reviews are unchanged, blocked cash stays idle with no substitution or redistribution, and existing context blocked names remain blocked.

- **`T_EXTENSION_PAUSE` (entry timing):** at each decision close T, for every symbol in that day's scanner breadth weight map, compute the trailing 20-session population mean and population standard deviation of adjusted closes including T. Block next-open purchase orders (new entries and additions) for the symbol on T+1 when the decision close is strictly above `mean + 2 * population_std`. Missing/insufficient 20-session history leaves the order unchanged (no block). This is the extension-timing idea recorded in the findings ledger, evaluated on the frozen corrected Rotation-4 account rather than as a signal-only study.
- **`C_SMA20_CONFIRMATION` (confirmation):** at each decision close T, block next-open purchase orders (new entries and additions) for the symbol on T+1 when the trailing 20-session simple moving average including T is unavailable or the decision close is less than or equal to that average. Exits/sells and all other rules unchanged. This is a single short-term trend confirmation gate independent of the scanner's 200-session trend eligibility and #568's volume-confirmation arm.

Primary metrics for each arm at 25 and 50 bps using the existing `portfolio_metrics` contract: ending equity, net CAGR, closed-round-trip win rate, maximum drawdown, peak/trough/recovery dates and sessions, mean/median exposure and 95–100% band sessions, fees, turnover, closed round trips, positive complete years, and annual counts reaching 1%, 2% and 5% (complete 2015–2025 years; partial 2026 isolated). Report exact baseline-versus-arm deltas and deterministic circular block-bootstrap 95% intervals (20-session blocks, 1,000 resamples, seed `20261226`) for CAGR and max drawdown from each replay curve. No benchmark alpha/outperformance is claimed; canonical benchmark reporting remains #592's contract.

If an altered full-account arm path encounters `UnverifiedMark` (unverified gap mark), it is reported as `BLOCKED` with the typed reason and never treated as zero or a passing arm; that arm's disposition is `blocked_unverified_marks`. No arm may be promoted regardless of any metric result in this milestone.

**Predeclared disposition (no promotion):** an arm is a `continuation_candidate` only if, at both 25 and 50 bps, max drawdown is ≤25.00%, net CAGR is ≥15.00%, and relative to the frozen baseline neither net CAGR nor win rate regresses by ≥1.00 pp while at least one of those two primary measures improves by ≥1.00 pp at 25 bps with no ≥1.00 pp regression at 50 bps. Otherwise the arm is `rejected_for_this_milestone` (or `blocked_unverified_marks` if a cost path is blocked). Even a continuation candidate requires a separate pre-registered validation/four-account/walk-forward/forward-paper milestone before any promotion; this research PR authorizes none.

### Entry timing and confirmation matched-order diagnostics (supporting)

Identical selection: use every baseline R4 **new-entry BUY fill** at T+1 open (sleeve/symbol filled and symbol not in that sleeve's `held` set) at each cost level. Additions and existing holdings are excluded from the primary test and counted separately. For each baseline fill record its decision close T, T+1 open/close, filled quantity, actual buy fee and exit paths.

- **Immediate baseline (`IMM`):** actual R4 fill at T+1 open to open T+1+H (equal holding period), same costs; baseline rows with missing/lock/action/censored exit are counted and excluded from observed means.
- **Timing arm `T1_delay_one_session`:** skip T+1 open, observe T+1 completed close, place the same filled quantity at T+2 open with a refreshed +3% tick limit over T+1 close. Cancel/veto to a resolved non-fill (0% return) on action/lock/blocked/announced on T+1 or T+2, or when T+2 open exceeds the refreshed limit. Missing T+1/T+2 session or prices are `unknown` (excluded, reported separately), not zero.
- **Confirmation arm `C1_follow_through_confirmation`:** identical to T1 except entry requires strict `T+1 close > T close`; if not, it is a resolved non-fill (0% return). T+1 close is observed only after decision close and before T+2 open (causal; no future price).
- For both arms measure equal holding period exits at entry_idx + H (H=5/10/20) and common-calendar exit at T+1+H open as secondary sensitivity. Model costs with `delivery_costs.buy_total`/`sell` tariff and extra 25 bps stress at 50 bps. Report all-opportunity resolved means (resolved non-fills = 0), baseline immediate means, difference in pp, win-rate difference, filled counts, rule non-fills, censored counts and paired matched-fill subset differences. Rows are decision-evening opportunities; multiple sleeves/names on the same evening remain separate exposed rows, with equal weighting over rows and a non-overlapping date view (decision dates separated by ≥ H sessions).
- **Predeclared promising screen (diagnostic only):** at 20 sessions and 25 bps, all-opportunity mean net return must improve by at least +0.25 pp with win rate not worse by more than 0.5 pp, or win rate must improve by at least +1.0 pp with mean not worse by more than 0.25 pp; at least 100 resolved opportunities; the same directional improvement at 50 bps; and the paired matched-fill subset must not show a material (≥1 pp mean or ≥1 pp win-rate) regression. A passing arm is only eligible for a separate pre-registered whole-account replay under the Phase 3 four-account, 25% drawdown, 15% fallback and ≥15% target gates; no promotion is authorized here.
- **Uncertainty:** deterministic circular block bootstrap over decision-day order with 20-session blocks, 1,000 resamples, seed `20261226`, for primary 20-session all-opportunity mean differences and execution-missed-winner mean outcomes; intervals are descriptive given overlap and repeated names. Benchmarks/alpha/reporting contract remain owned by #592/backtest reporting; no benchmark outperformance claim is made here.

## Acceptance and delivery gates

- Tests-first writer with RED/GREEN focused tests covering: unfilled-state partition and reconciliation; new-versus-addition split; missed-winner/winner classification, censoring and above-limit handling; next-10 selection-missed counting; T1/C1 causality (future prices cannot affect earlier fills), veto/limit/missing handling, equal/common exits, costs and paired subset; T_EXTENSION_PAUSE/C_SMA20_CONFIRMATION trailing-window block rules, missing-history handling, merged context blocked dates and full-account delta/gate formatting; deterministic bootstrap; artifact/CSV/source-fingerprint provenance validation; and real retained-artifact contract checks.
- Re-run corrected Nifty 500 real computation once, including both full-account arm replays at both costs, render tracked JSON/Markdown/CSV evidence, confirm deterministic repeatable summary checks, reconcile baseline hashes/metrics and retained #568 selection/order/monthly counters, and report arm metrics/gates explicitly.
- Static checks (`ruff format --check`, `ruff check`, `git diff --check`, shell syntax if any) and focused tests; full relevant test suites; hosted Quality CI on exact candidate; two fresh independent exact-candidate reviews (functional/domain and security/privacy/provenance); merge; exact-tree main CI; private OCI verification/publication; closeout update. Preserve `#561`/G09 `#332` OPEN, PR `#577` untouched, no closing keywords near `#561`. No private values in Git/logs/stdout/CI.
- Expected limits: exploratory reconstructed history with incomplete membership/identity/actions/calendar; static October 2026 Industry proxy; no point-in-time or unseen walk-forward validation; normalized counterfactuals do not model cash/replacements/taxes/portfolio compounding; partial 2026 isolated; no promotion, no scheduled/broker/live or baseline change.

## Verification record

Pending real computation and release gates.
