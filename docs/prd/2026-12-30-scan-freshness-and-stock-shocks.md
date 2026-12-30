# Scan freshness and sudden losses in highly ranked stocks

Date: 2026-12-30 IST
Status: **future-work PRD**, governed by open issue [#667](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/667). Docs-only: this document authorizes no implementation, default change, tracker edit, private-data access, or worker dispatch. Each future slice needs its own bounded change, reproducible evidence, independent review, and owner approval.

## 1. Scope and existing-issue check first

#667 defines two sequential future slices: **(1) prove scan/research freshness end to end**, then **(2) preregister and test a stock-relative shock diagnostic**. Check live issues, merged code, and existing guards before any slice; do not repeat closed work or duplicate an open issue.

| Issue | Existing scope | Relationship to #667 |
|---|---|---|
| [#636](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/636) (open) | Prospective free-data collector: delivery %, announcements, VIX, FII/DII, macro | Reuse time-stamped evidence only when genuinely available; defer unsupported signals to #636; no duplicate collector work. |
| [#638](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/638) (open) | Beyond-16% CAGR research track | Keep separate higher-alpha hypotheses there; the #667 shock diagnostic is not a duplicate trend/quality proxy. |
| [#654](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/654) (open) | Churn audit and structural arms; existing METHOD-02 work | Keep METHOD-02 and every #654 arm strictly separate; do not rerun, fold in, or reuse its scratch evidence here. |
| [#567](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/567) (closed) | Weakening-signal monitoring, missed rebounds, negative results | Reuse reviewed findings; do not repeat its rejected proxies or static-classification claims. |
| [#571](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/571) (closed) | Company events, news, market conditions | Reuse valid point-in-time evidence; unsupported signals defer to #636; keep stock, market, and sector attribution separate. |
| [#413](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/413), [#466](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/466) (closed) | Stalled provider and insufficient scan budget | Prove existing freshness, timeout, and guard behavior first; no duplicate incident fix. |
| [#561](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/561) (closed) | Portfolio verification and privacy | No private records, quantities, paths, or account values in public files, logs, or synthetic fixtures. |
| [#644](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/644) (closed) | Research-default ranking promotion | Defaults stay unchanged; #667 grants no promotion authority. |
| [#651](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/651), [#653](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/653), [#655](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/655) (closed); [#320](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/320), [#497](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/497), [#519](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/519) (closed) | Provenance/parity, quality, risk controls, rejected experiments | Keep frozen controls and historical evidence intact; use point-in-time facts only and do not reopen or repackage rejected work. |

## 2. Slice 1 — freshness end to end, first

### Separate diagnostic cases

These are sanitized diagnostic cases, not proof of a specific cause until reproduced:

1. **2026-12-29 missing scheduled scan / morning unavailable.** Reproduce the missing-scan and blocked-morning states separately with expected vs actual session/profile and explicit unavailable reasons.
2. **2026-12-30 research-default missing inputs.** Reproduce a research default with missing required inputs; verify explicit missing-input/failed/partial status. Do not infer that another input, profile, or cached result is a safe substitute.
3. **Distinct valid Rotation-4 review ranking.** Reproduce a separately valid reviewed ranking as its own passing artifact. It must not mask cases 1–2; freshness, scan, research-default, and review status are evaluated per artifact, profile, and session.

### Required behavior

For closed, morning, and on-demand views, reproduce **failed, stale, partial, mismatched, and recovered** runs using sanitized fixtures and public manifests only. Show expected vs actual session and profile, and distinguish historical/reference output from current eligibility. Block dependent fresh entries on missing or mismatched evidence; never silently substitute another session, universe, profile, staging, or reference result. Do not assert any fallback is safe: any fallback needs separate proof and owner approval. Alert once per distinct failure, record dedupe evidence, and verify recovery clearing. Prove existing guards with discriminating tests before adding code. Keep all evidence privacy-safe.

## 3. Slice 2 — stock-shock preregistration

Freeze this diagnostic before reading outcomes; this section preregisters definitions only and makes no claims of findings. Use completed sessions only and a single verified, corporate-action-consistent price basis; unresolved actions, mixed raw/adjusted data, stale bars, or missing identity invalidate the affected observation.

- **Quarantine:** 2026-12-24 through 2026-12-30 inclusive is already inspected and quarantined; it supports no tuning, validation, or finding/effect claim.
- **Signal:** for session `t`, `r_t = (close_t - open_t) / open_t` on the verified aligned basis. Require `r_t < 0` and `r_t` at or below the **3rd-smallest** (5% of 60, inclusive) `r` from the stock's own **previous 60 valid completed sessions excluding `t`**. Those 60 prior observations must be consecutive aligned sessions on the same verified basis; a missing, stale, or unresolved prior session makes the observation **insufficient evidence/unknown**, not no shock. Fewer than 60 valid prior observations also means **insufficient evidence/unknown**, not no shock; no imputation. Ties all qualify; any deterministic ordering uses original rank then ISIN. Handle verified splits/bonuses consistently, exclude unresolved corporate-action windows, and never create a shock from an open/close gap or missing session.
- **Separate persistent-decline diagnostic:** Independent of the single-day shock and never combined with it or used to qualify a shock. Preregister a negative 10-session corporate-action-adjusted close return ending at `t` that falls in the bottom decile of the current eligible peer universe on the same aligned basis, with at least 6 lower closes across the same 10 close-to-close transitions. Evaluate it alone. Distinguish overnight gaps from intraday movement by reporting overnight-gap and intraday components separately; an overnight gap alone is not evidence of persistent decline. Require a trace of each score date's adjusted input and issuer, raw versus peer rank, current eligibility, and the last 20 sessions skipped under the slow-rank versus fast-rank sensitivity comparison, with no profile substitution.
- **Warning:** after close of `t`, the warning applies to the **next two eligible sessions** (`t+1`, `t+2`) and expires; a repeat qualifying shock refreshes expiry without stacking actions or double-counting the same issuer-session. No action at `t` close. First possible action is the next executable price (`t+1` open or later), respecting spread, ticks, participation/liquidity, settlement, and correlated-holding constraints. Record missed rebounds and unavailable executions; never use hindsight protection on the shock day.
- **Single-change arms:** test independently against the same frozen control: warning-only observation, new-entry deferral, add restriction, reduced sizing, and partial trims. No stacking. Incremental confirmation/combination may follow only with one declared added change and control parity. Separate recent relative weakness, unusual selling volume, and liquidity eligibility; reuse dated sector/disclosure/market evidence where available and defer unsupported inputs to #636. Keep stock, market, and sector attribution separate.
- **Evaluation:** reproduce exact control hashes/metrics before any arm result; fail on any unexplained parity delta. Report **25 and 50 bps** costs separately, both halves, adverse periods, missed rebounds, turnover, exposure, and incremental value over existing risk controls. Predeclare an embargo separating design/validation and a prospective forward validation window; **no tuning on 2026-12-29/30 or any date influenced by them**. Minimum sample floor: at least **100 distinct warning issuer-evenings**, at least **30 in each half**, and at least **20 distinct issuers**; below floor is `INSUFFICIENT_SAMPLE`, not a pass.
- **Rejection criteria:** reject or defer any arm that fails control parity or provenance, misses the sample floor, exceeds the **25% maximum-drawdown ceiling at either cost**, regresses net CAGR or win rate by at least **1 percentage point** at either cost, lacks material net benefit after costs, loses to missed rebounds/opportunity cost, worsens tail risk, or depends on lookahead, static classifications, corporate-action/gap leakage, concentration, or unstable half/regime results. Failed and deferred arms remain recorded. No promotion or default change; any change requires independent review and separate owner approval.

## 4. Non-goals

No implementation or worker dispatch from this PRD, no edits to #636/#638/#654 or METHOD-02, no private files or data, no fundamentals, no broker writes, no live/default/schedule changes, and no tuning on the motivating dates. Future work stays strictly under #667 and its separately authorized slices.
