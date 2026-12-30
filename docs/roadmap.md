# Swing research product roadmap

## Delivery roadmap

Owner direction · 23 December 2026. Work on **1 milestone at a time**. Start each with a scoped PRD and acceptance evidence. Update this map with the decision, limits and issue link as each milestone closes. Group related fixes, obtain independent review, then verify required hosted checks, merge and any required OCI publication before moving on. GitHub Project owns live status. The dated checkpoints below preserve earlier decisions.

**Current priority — synchronized 30 December 2026 IST (`main` `4977e095`).** The single ten-milestone status and acceptance-check snapshot is the [beyond-16% roadmap PRD](prd/2026-12-29-beyond-16pct-cagr-roadmap-prd.md#current-ten-milestone-status-and-acceptance-checks). Open issues: [#636](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/636), [#637](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/637), [#638](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/638), [#654](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/654) and [#661](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/661). Latest merged work includes market-data conflict hardening ([#664](https://github.com/krunaldodiya/SwingTradingAIAssistant/pull/664)/[#663](https://github.com/krunaldodiya/SwingTradingAIAssistant/pull/663)/[#659](https://github.com/krunaldodiya/SwingTradingAIAssistant/pull/659)), exact Python-control parity ([#657](https://github.com/krunaldodiya/SwingTradingAIAssistant/pull/657)), and the isolated local-engine envelope/worker ([#658](https://github.com/krunaldodiya/SwingTradingAIAssistant/pull/658)); remediation issues #651/#652/#653/#655 are closed completed, #654 remains open with scratch-only results and data-blocked arms, and [PR #662](https://github.com/krunaldodiya/SwingTradingAIAssistant/pull/662) is closed unmerged. Local permission drift is resolved on the current machine only; docs sync is this documentation-only PR. Local engine execution stays disabled by default pending Docker packaging and benchmark verification under #637. CI and Publish verified OCI image are green on `4977e095` (`52717786382`, `52717860587`).

### 30 December 2026 · Scan freshness and stock shocks

Future two-slice scope for #667: [scan freshness and stock shocks PRD](prd/2026-12-30-scan-freshness-and-stock-shocks.md). No implementation or default change.

### 30 December 2026 · Ten-milestone status synchronization

Documentation-only checkpoint aligning PRDs, README, web README, roadmap and agent handoff with `main` `4977e095` and live GitHub. No code, broker, market capture, timer, strategy, issue-closure or default change. See the [ten-milestone status and acceptance checks](prd/2026-12-29-beyond-16pct-cagr-roadmap-prd.md#current-ten-milestone-status-and-acceptance-checks) for statuses, acceptance checks, scratch-vs-reproducible evidence, rejected/stopped/inconclusive arm distinctions, and outstanding portfolio asymmetry and broker cost capture.

**Historical priority snapshot (pre-30 December 2026, retained for context)** — Phase 3 research. Canonical `backtest-performance@v1` reporting metrics, benchmark analytics and report consistency delivered as PR #613 (merged as `581b20c30dcd016cd11b1a2746b6154372969f81`, tree `c0dc95b8e16e736a9ed5ff9f1a13ee3642b0a0ab`; final functional/domain and security/privacy/provenance reviews approved; Quality CI `51982996937`, main CI `52042823320` and private OCI `52042849688` passed; [PRD](prd/2026-12-25-backtest-simulator-metrics-and-benchmark-analytics.md)); reporting-only, no strategy/baseline/default/policy change. Phase 3.6–3.8 risk-aware sizing, matched pooled deployment comparison, company-financial evidence boundary and V5 gate are delivered as PR #611 (merged as `7b4c92182ff46ce4d8dfbfa771e80194299f35a9`; risk arm `RISK_VOL_TARGET_20` rejected; pooled comparison rejected; no active financial scoring arm and V5 `#560` not revisited; Quality CI `51934349836`, main CI `51942255309` and private OCI `51942283754` passed; [Phase 3.6–3.8 PRD](prd/2026-12-26-phase3-risk-pooled-financial-boundary.md)). Phase 3.3–3.5 exit, profit-trim, loss-exit, retention/replacement and losing-month attribution full-account backtests are delivered as PR #609 (merged as `afe1b18e97ce4593bdbd37d4dca737a673c83061`; all three pre-registered arms rejected for this milestone; Quality CI `51921305460`, main CI `51926693656` and private OCI `51926727018` passed; [Phase 3.3–3.5 PRD](prd/2026-12-26-phase3-exit-retention-attribution.md)). Phase 3.1–3.2 selection/entry-timing/confirmation diagnostics and full-account pre-registered arm backtests are delivered as PR #607 (merged as `d98090db0cdac4d46bd434f8e284ad8327bce83d`; both candidate arms rejected for this milestone; Quality CI `51906295481`, main CI `51911162924` and private OCI `51911189853` passed; [PRD](prd/2026-12-26-phase3-selection-entry-diagnostics.md)). Daily scheduled Rotation-4 review from the verified private ledger was delivered as PR #605 (merge `a4d7a47353e815b49be19523c915748d796206d7`; first live scheduled pass expected `2026-12-28` remains time-gated). Remaining Phase 2.6–2.9 historical-reliability/backtest work is fast-forwarded/skipped for now per owner direction (2015–2026 is sufficient). Phase 2.2 delivered the deterministic membership evidence ledger; Phase 2.3a added bounded official archived-capture recovery (17 v2 official captures: 7 Nifty 500 and 10 Nifty 200); Phase 2.3b official notice recovery/extraction is delivered as PR #594 (merge `c17ad2cba48a82814973bc3fd6a8fb7430419dac`): 1,348 official releases retained, 2,704 target notice rows parsed, combined 2,174-row notice ledger, and ledger v3 on the 3,836-session provisional observed grid classifies Nifty 500 as 43 decision-time-proven / 115 retrospective-only / 3,678 unknown and Nifty 200 as 109 proven / 6 retrospective-only / 1,385 third-party-only / 2,336 unknown ([Phase 2.3b PRD](prd/2026-12-25-historical-membership-notice-recovery.md)). One contradicted 2022-05-04 archived capture is explicitly excluded under ledger v3; one 2021 revocation dependency gap and 80 complete monthly-report months remain missing. Phase 2.4 identity/succession evidence ledger is delivered as PR #598 (merge `afef77cb8da56a0bfc55a27c0403cbf9df5dcd21`; Quality CI `51786708274`, main CI `51794266317`, OCI `51794298541` passed; 3,845 Bhavcopy sessions; 13/24 pre-2015 notice names resolved retrospectively, 2 ambiguous, 9 unresolved; Dixon explicit ISIN-change link verified; 4,290 transition/conflict rows; no inferred successions) ([Phase 2.4 PRD](prd/2026-12-25-historical-security-identity-succession.md)). Phase 2.5 corporate-action, entitlement and terminal-event evidence ledger is delivered as PR #601 (merge `4b83f864041dc457c8b0bcf3a007760d1d7fa7a5`; Quality CI `51804238346`, main CI `51809604831`, OCI `51809638526` passed) in [Phase 2.5 PRD](prd/2026-12-25-historical-corporate-action-entitlements.md) over 75 digest-valid 2013–2026 NSE annual action snapshots (160,144 raw rows, 30,354 full-field records merging to 30,341 canonical events after 13 snapshot faceVal observation merges; 28,911 EQ; 939 admitted split/bonus retrospective unit factors; 1 residual same-series date-term conflict group / 2 variants; 0 same-date factor conflicts, 0 terminal events, 0 publication timestamps; 17 gap keys) with retrospective-only labels and no entitlement booking. Owner scope decisions 25 December 2026 keep the active historical window **2015–2026**, defer 2010–2012 recovery for now, and narrow the active universe to **Nifty 500 only** (Nifty 200 active reconciliation/benchmark/comparison work is deferred; existing Nifty 200 artifacts remain preserved read-only). **Owner direction · 25 December 2026:** because past backtest work is not needed and 2015–2026 is sufficient for now, remaining Phase 2.6–2.9 historical-reliability/backtest work may be fast-forwarded or skipped; existing Phase 2 artifacts and Phase 2.5 evidence remain preserved, no further Phase 2.6–2.9 work is active unless later requested. Phase 2.6 calendar and Nifty 500 industry classification reconciliation is scoped in [Phase 2.6 PRD](prd/2026-12-25-historical-calendar-industry-evidence.md) but fast-forwarded/skipped for current needs; Phase 2.3a and 2.2 reports remain retained. Phase 1 code milestones are delivered. Phase 1.2 statement/`getRMS` binding automates verified dated RMS amounts and reports exact unresolved statement inputs without guessing blanks, payouts or dispositions. Its proof is synthetic; verification against a real dated account statement and the other #561 external evidence remain pending. Phase 1.3 separated external manual trades/lots and added confirmed dedicated-account transition provenance (merged PR #579, synthetic proof; real ledger initialization and transition remain external owner actions). Phase 1.4 (GTT status/commitments, pending order and settlement reconciliation, ambiguous fills) merged as PR #580 with synthetic proof (GTT/order writes stay disabled; real GTT/settlement evidence and ledger syncs remain external owner actions). Phase 1.5 corporate-action coverage (dated authoritative source contract, revisions, cancellations and event-free dates) is implemented with synthetic proof; real dated authoritative source contract/releases remain an external owner dependency. Phase 1.6 recovers 253 verified historical reference closes and 252 returns from manifest-verified Daily control captures and reproduces every causal rolling volatility decision without future data (historical proof; Phase 1.6b adds explicit owner-authorized `--admit-recovered-reference` readiness admission with provenance and default fail-closed behavior; live 253-session reference receipts remain time-dependent). Phase 1.7 decision-time quote validation requires current-session fresh last-trade/quoted/retrieved timestamps, enforces trading-status/circuit/original-limit gates and verifies 0.5% participation using displayed open bid/ask and 20-session median value; Phase 1.7b verifies provider trading availability using exchange-wide Upstox status with the existing token/User-Agent (`NORMAL_OPEN`; no new token needed) plus fresh public NSE BOD/suspended catalogs with exact `NSE_EQ`/`EQ` identity and fail-closed checks (real 2026-12-24 open observation: all 10 symbols `ACTIVE`, 9 quotes `VERIFIED`/1 legitimately blocked by `QUOTE_ABOVE_ORIGINAL_LIMIT`, `QUOTE_TRADING_STATUS_BLOCKED` cleared; daily/selective-refresh catalog caveat, participation/sizing and suspended/non-open/error paths verified synthetically). Phase 1.2c adds the owner-attested simplified cash mode (live `availablecash`/`net`, configurable 5% reserve/95% deployment, guarded zero treatment for five blank RMS fields, warning-only action acceptance, owner-confirmed blank-GTT terminal mapping) and has been verified on the real candidate: after-close review returned `OWNER_ATTESTED_REVIEW` with zero blockers and generated 10 manual-entry quantities in the private cache after one-time ledger initialization (no orders submitted). Phase 1.9 captured real 2026-12-24 pre-open, open-session and after-close Q11 observations while closed-day and following pre-open windows remain time-gated; Phase 1.10 produced owner-attested quantities while strict broker-document verified mode retains external dependencies. #561 stays open for these time-gated and strict external-document limitations. The web platform decision is recorded now; building the web app is a later milestone.

### 25 December 2026 · Daily scheduled Rotation-4 review rewire

Owner directed rewiring the scheduled after-close job to source validated quantities only from the verified Phase 1 Rotation-4 readiness review and its private ledger under owner-attested settings (current `cash_reserve_bps=500`, i.e. 5% reserve / 95% deployment, four ledger cash allocations, custody reconciliation), enforcing reserve/allocation/custody checks fail-closed and retiring the legacy scheduled paper-simulation outputs and null/BLOCKED placeholders. Premarket keeps only its factual brief. Scope and acceptance contract: [Daily scheduled Rotation-4 review PRD](prd/2026-12-25-daily-scan-rotation4-review.md). Released as PR #605 (merge `a4d7a47353e815b49be19523c915748d796206d7`; reviewed candidate `7ec0ad3b42fa8370fccd782e0dc87e1da0786083`, tree `0a82623ab9e50bebd0fb5998b20b423f653c8ca7`; Quality CI `51886698230`, main CI `51891656407` and OCI `51891685724` passed; OCI digest `ghcr.io/krunaldodiya/swingtradingaiassistant@sha256:35139a044e9189f7fe2525d57711d96315b11b97d3316bfa07dbcb5ed996c17b`). Installed host units were refreshed atomically with `scripts/install_research_schedule.sh --refresh` and verified with `--check`; timers were not manually triggered and the first live scheduled pass remains prospective for `2026-12-28`. No live trading approval or broker/order/GTT mutation.

### 26 December 2026 · Phase 3.1–3.2 selection, entry timing and confirmation backtests

Owner clarified Phase 3 must measure candidate improvements with past full-portfolio backtests, not only diagnostics. Pre-registered and measured on frozen corrected Nifty 500 Rotation-4 (2,961 sessions, 25/50 bps, baseline hashes/parity validated) the new full-account arms and diagnostics: **`T_EXTENSION_PAUSE`** (block next-open purchases when decision close > 20-session mean + 2 population std) rejected at 25/50 bps (CAGR 14.0031%/11.6298% vs baseline 14.8326%/12.4283%; win 47.5610%/45.1637% vs 46.6914%/44.7094%; max DD 25.5594%/28.0758% vs 26.1853%/28.7967%; still >25% ceiling and CAGR <15%); **`C_SMA20_CONFIRMATION`** (block purchases when decision close ≤ 20-SMA) rejected (CAGR 12.7503%/10.7722%; win 44.4850%/43.2849%; max DD 23.2872%/25.0566%; lower DD but material return/win regression and 50 bps DD still >25%). No promotion. Diagnostics also recorded 1,924/1,913 unfunded, 126/126 reserved-unfilled and 980/955 positive 20-session execution-missed winner rows, selection-missed next-10 counts, and matched-order T1/C1 deltas. Scope/acceptance contract and verification: [Phase 3.1–3.2 PRD](prd/2026-12-26-phase3-selection-entry-diagnostics.md). Released as PR #607 (merge `d98090db0cdac4d46bd434f8e284ad8327bce83d`; reviewed candidate `5541653ca40913b3822b1717ea0d1854b168e991`, tree `f5340a9b2cb07855dd664a7cd82170a1fd47e8d0`; Quality CI `51906295481`, main CI `51911162924`, OCI `51911189853` passed; OCI digest `ghcr.io/krunaldodiya/swingtradingaiassistant@sha256:8498ff03ba493a238f09526e1296be01c3aa84e423e2272088adc0baf7e5e6e5`). No baseline, scheduled paper, broker or live change.

### 26 December 2026 · Phase 3.3–3.5 exits, profit taking, trims, retention, replacements and losing-month attribution

Measured on the frozen corrected Nifty 500 Rotation-4 Selective Sizing baseline (2,961 sessions, 25/50 bps; baseline hashes/equity matched retained #568 evidence; 83 runtime source fingerprints) three pre-registered single-change review-target arms; all completed at both costs, none was BLOCKED, and **all three were rejected for this milestone** (no promotion). **`PROFIT_TRIM_TRAIL20_15`** (cap held target at 5% after ≥+15% trailing 20-session adjusted return; 2,827/2,822 triggers across 1,370/1,365 days; 127/127 unavailable) at 25/50 bps: net CAGR **12.9939%/9.9721%** vs baseline 14.8326%/12.4283% (−1.84/−2.46 pp), win **47.7110%/45.3830%** vs 46.6914%/44.7094% (+1.02/+0.67 pp), max DD **24.4765%/27.6565%** vs 26.1853%/28.7967% (1.71/1.14 pp lower; 25 bps under 25%, 50 bps above). **`EXIT_TRAIL20_LOSS_10`** (remove held target after ≤−10% trailing 20-session return; 1,856/1,855 triggers across 1,123/1,120 days; 146/146 unavailable) at 25/50 bps: net CAGR **13.8866%/10.9618%** (−0.95/−1.47 pp), win **42.2561%/39.9390%** (−4.44/−4.77 pp), max DD **25.3513%/28.5758%** (0.83/0.22 pp lower but >25%), fees ₹10.46L/₹14.52L vs baseline ₹8.81L/₹12.64L, 1,640 trips. **`RETAIN_TOP20_REPLACEMENT`** (swap lowest-ranked new target for highest-ranked held raw rank 11–20 incumbent at same weight; 1,175/1,182 triggers, no-candidate 1,786/1,779) at 25/50 bps: net CAGR **15.3715%/13.1578%** (+0.54/+0.73 pp), win **46.2979%/45.1031%** (−0.39/+0.39 pp), max DD **26.0948%/27.0901%** (0.09/1.71 pp lower but >25%), fewer trips 1,175/1,164 and lower fees ₹8.11L/₹11.81L; no material regression but no ≥1 pp improvement at 25 bps and drawdown ceiling missed at both costs. Losing-month attribution including open holdings reconciled all 144 months per account/cost within ₹0.000000002 max residual; baseline 25/50 bps 65/67 losing months, open-holdings unrealized −₹39.81L/−₹33.85L, recovery median/mean/max 26/75.54/483 and 34/93.63/558 sessions, average/max month-end open positions 13/20 and 12.93/19, average month-end invested ₹13.28L/₹11.37L; all arms' splits/open-position/recovery details are in the artifact/CSV. Scope, pre-registration and full verification: [Phase 3.3–3.5 PRD](prd/2026-12-26-phase3-exit-retention-attribution.md). Artifacts: `research/rotation_challenger/phase3_exit_retention_v1.json` SHA-256 `6e1a4894fb57b0f28970a0212cdf3cb99023def02e47978c2b93097a85049698`, Markdown, `phase3_exit_arm_summary.csv`, `phase3_exit_transform_stats.csv`, `phase3_losing_month_attribution.csv`; 56 focused and retained tests passed; static checks clean. Delivered as PR #609 (merged as `afe1b18e97ce4593bdbd37d4dca737a673c83061`; reviewed candidate `375d078aa31158a9c85fe34d12231c2dc05db684`, merged tree `002108148a0d8b796d091d539c6ec6662c516226`; two fresh independent exact-candidate reviews approved after a docs-only correction re-review; Quality CI `51921305460`, exact-tree main CI `51926693656` and private OCI `51926727018` passed with digest `ghcr.io/krunaldodiya/swingtradingaiassistant@sha256:3fd9ecf5541cfb3b7321e3c213389ed7bda0a2caa8173a69cbc468b9567f316d`; pre-publication billing readback confirmed GitHub Free, Actions/Packages `$0.00/$0.00` budgets at 100% Usage blocked and included storage billed `$0.00`). No baseline, default, scheduled paper, broker, order/GTT, ledger or live change; no host-unit refresh needed; `#561`/G09 `#332` remain OPEN and PR `#577` untouched.

### 26 December 2026 · Phase 3.6–3.8 risk-aware sizing, matched pooled deployment, financial boundary and V5 gate

Measured on the frozen corrected Nifty 500 Rotation-4 Selective Sizing baseline (2,961 sessions, 25/50 bps; baseline hashes/equity matched retained #568 evidence; 83 runtime source fingerprints): **`RISK_VOL_TARGET_20` rejected** (post-review `min(1, 20%/trailing 20-session annualized adjusted-close volatility)` weight scaling, no increases/redistribution; 27,995/27,995 symbol-weight reductions over 2,941/2,941 changed days, 200/200 unavailable, 0 zero-volatility) at 25/50 bps net CAGR **7.2043%/5.2357%** vs baseline 14.8326%/12.4283% (−7.63/−7.19 pp), win **47.5895%/45.9310%**, max DD **18.7235%/21.8245%** (7.46/6.97 pp lower, below 25%; mean exposure 43.07%/42.89%, fees ₹5.88L/₹7.68L, turnover ₹20.01 Cr/₹17.68 Cr, 1,452/1,450 trips). **Matched pooled deployment rejected** (validated retained corrected `selective_sizing_corrected_comparison_v1.json`; no new pooled replay; rotating controls matched retained hashes/metrics): pooled vs rotating at 25/50 bps CAGR **13.1376%/8.6969%** vs **14.8326%/12.4283%** (−1.70/−3.73 pp), win **44.8376%/41.5459%** vs **46.6914%/44.7094%**, max DD **34.9687%/42.0854%** vs **26.1853%/28.7967%** (+8.78/+13.29 pp worse), mean exposure 74.13%/74.06% vs 70.32%/70.25%, fees ₹10.28L/₹14.62L vs ₹8.81L/₹12.64L, turnover ₹73.22 Cr/₹52.92 Cr vs ₹43.77 Cr/₹37.11 Cr, 2,063/2,070 trips vs 1,345/1,342. **3.8 financial boundary:** retained quality coverage artifacts show `INSUFFICIENT_POINT_IN_TIME_COVERAGE` (123,930 momentum opportunities; 0/0/302 quality opportunities; 1,184 blocked rank dates each); company financial evidence kept separate with no active swing-scoring arm; V5 `#560` remains gated/not revisited because failed validation is unresolved. Artifacts: `research/rotation_challenger/phase3_risk_pooled_financial_v1.{json,md}` (JSON SHA-256 `ca851e0f0bc392b32a5bfbd64868803d9b2754291cc6c2ae872a7ef6de98c6b9`) and three CSVs; 64 focused and retained tests passed (8 new risk/artifact plus 56 prior Phase 3/selection); static checks clean. Scope and full verification: [Phase 3.6–3.8 PRD](prd/2026-12-26-phase3-risk-pooled-financial-boundary.md). Delivered as PR #611 (merged as `7b4c92182ff46ce4d8dfbfa771e80194299f35a9`; reviewed candidate `019824458c8bd63e87f0d9292469bc29710dbc0c`, merged tree `6abd4acdc7bcdd9f1270d680895dea7227b50348`; two fresh independent exact-candidate reviews approved; Quality CI `51934349836` passed in 1h11m23s with GitGuardian pass, exact-tree main CI `51942255309` passed in 11s, private OCI `51942283754` passed in 10m59s with digest `ghcr.io/krunaldodiya/swingtradingaiassistant@sha256:8d458b37080b67b15a57ab1957a706ba924b9a43608190631a6194ac70159614`; billing readback confirmed GitHub Free, Actions/Packages `$0.00/$0.00` budgets at 100% Usage blocked and included storage billed `$0.00`). No baseline, default, scheduled paper, broker, order/GTT, ledger or live change; no host-unit refresh needed; `#561`/G09 `#332` remain OPEN and PR `#577` untouched.

### 26 December 2026 · Canonical backtest performance metrics, benchmark analytics and report consistency (#592)

Implemented the additive, engine-owned `backtest-performance@v1` contract for ACCOUNT and STRATEGY_TRADES_ONLY scopes with explicit null/reason semantics, daily series, period returns, research context and benchmark-relative alpha/beta/capture diagnostics. Integrated across walk-forward summaries/portfolios (reporting-only exact-close daily series; no change to fills, sizing, exits, fees or legacy metrics/hashes), rotation allocations/resets/gross rows and JSON/CSV/Markdown/HTML/dashboard reports, historical comparison accounts and `profile_backtest`/`research-profiles`. Official locally retained Nifty 500 TRI resolves only exact-session coverage with total-return/price-only basis disclosure; Nifty 200 stays unavailable with explicit reason. Frozen artifacts are not rewritten; historical artifact tests retain every legacy hash/fingerprint and allow only three additive reporting-only adapters to differ. Read-only real verification matched corrected Nifty 500 Rotation-4 baseline 25/50 bps parity (CAGR 14.8326%/12.4283%, signed max drawdown −26.1853%/−28.7967%, Sharpe 0.8747/0.7553, Sortino 1.1997/1.0319, Calmar 0.5664/0.4316, profit factor 1.6294/1.5077; alpha 6.0623%/3.9110%, beta 0.7279/0.7273) and historical profile symmetric-panel parity (CAGR 14.9749%, signed max drawdown −27.0216%, alpha 6.3695%, beta 0.7089). Sanitized verification artifacts `research/rotation_challenger/backtest_performance_verification_v1.json` (payload SHA-256 `070fe95b10aa64f21afbdc15b3b6612b8c2516cf171185fbcb0dda758592d74d`) and `backtest_performance_profile_verification_v1.json` (`20a4325c0f8fb5ddb29619e1a318045ed4bef818d23d2d0eadd2a4f443e78bc3`); 19 core fixtures and full `tests/historical_evaluation` suite (1,238 passed) plus retained `tests/portfolio` suite (3,694 passed) and static checks passed. Docs: [PRD](prd/2026-12-25-backtest-simulator-metrics-and-benchmark-analytics.md), [audit](notes/2026-12-25-backtest-performance-metrics-audit.md), [workflow](workflows/research-profiles.md). Delivered as PR #613 (merged as `581b20c30dcd016cd11b1a2746b6154372969f81`, tree `c0dc95b8e16e736a9ed5ff9f1a13ee3642b0a0ab`; reviewed candidate `67cbb8b1e235de4a71f9ae1d90c66af5cab91496`; final fresh functional/domain and security/privacy/provenance reviews approved; Quality CI `51982996937` passed in `1h1m26s` with `14,430 passed, 24 skipped`, `87.05%` coverage and GitGuardian success; exact-tree main CI `52042823320` passed in `9s`; private OCI `52042849688` passed in `5m36s` with digest `ghcr.io/krunaldodiya/swingtradingaiassistant@sha256:c268615d1c5e4ed2ce7aab4f9fb9e63e3020c36fd1a8315c74af6276751477dd`, `source_dirty=false`); issue #592 closed COMPLETED. Reporting-only; no strategy, baseline, default, scheduled-paper, broker/order/GTT/ledger or promotion change; `#561`/G09 `#332`/V5 `#560` remain OPEN and PR `#577` untouched.

### 27 December 2026 · Phase 7A authenticated retained research browser (#615)

Delivered the first private swing research web slice as PR #617 (merged as `accbb4e7998824d3717b8fb2d33ccb3ca788debe`, tree `2c0a5e5e9682014270dcf12ec9381ccd75f8b97e`; base `d7c419b153b062cc2720c34453553e9eae42729b`; reviewed candidate `11eba02acb2d32212637bfd639b6d027020f509b`, tree `2c0a5e5e9682014270dcf12ec9381ccd75f8b97e`). Added isolated `web/` Django 5.2 + PostgreSQL 17 + Gunicorn/WhiteNoise + React 19 + Inertia 3 + Vite 8 + Tailwind 4 application with bundled fonts, owner-only provisioning (interactive or `--password-stdin`, Django validators, cross-field duplicate/ambiguity rejection and advisory-lock concurrent creation), username/unambiguous-email login with generic failures, HMAC throttle markers, CSRF, session rotation/flush, POST-only logout, HttpOnly/SameSite cookies, explicit hosts, private `no-store`/CSP/security headers, encrypted Inertia history with logout/401 key clearing and back/forward server revalidation, and a fail-closed read-only loader for accepted `scan-decision-evidence-envelope@v1`/`swing-trade-scan@v3` retained scans (newest-entry no-fallback, symlink/non-regular/oversize/non-finite/schema rejection, storage-root omission, generic multi-universe provenance including two-source `NIFTY_200`, and explicit `SANITIZED_SYNTHETIC_FIXTURE` fixture). UI provides session IST timestamps/counts/regime, candidate and leadership watchlist tables with rank-preserving search/industry/setup filters, stock detail with candidate summary, safety/policy ledgers and watchlist/other-stock guidance, explicit `Unavailable · not retained` values, provenance panel and wide/narrow editorial layout. Docker Compose runs only `web` + internal `db` on localhost with non-root/read-only/cap-drop/no-new-privileges web runtime, read-only research bind, hashed requirements and DB-password Compose secret; no Docker socket, broker credentials or private data root. Hosted Quality CI adds PostgreSQL service, pinned Node setup with no cache/artifact upload and web backend tests/Pyright/frontend lint,typecheck,Vitest, production build and public-asset audit alongside the single quality-exact admission job. Two initial exact-candidate reviews requested changes (five blockers); all were corrected and both fresh bounded correction re-reviews approved. Local evidence: web backend 32 passed, frontend 8 passed/build audit, root ruff/pyright/vulture/CI contract tests 99 passed, `git diff --check`, 0644 modes, clean Docker Compose/browser proof (encrypted history, logout/back/expiry invalidation, restart persistence, email login, localhost-only requests, zero console errors, DB secret isolation). Hosted receipts: Quality CI `52054312834` passed in `56m9s` (`14,431 passed, 24 skipped`, `87.05%` branch coverage, GitGuardian success; tested merge `d3f7fd242a38c884fff25ff520bdb10932523ef7`, wheel `eaa147266ef56b1025a18dd39c69575bb61eefa5636529f8931849b15dfc613b`, requirements `04fcc498a40f141db3afac2d51500045c4975cf3dcc6f779b3ed9bc440526030`, `source_dirty=false`); exact-tree main CI `52060106833` passed in `28s` with PR admission from run `52054312834/1`; private OCI publication `52060163926` passed in `7m29s` with image `ghcr.io/krunaldodiya/swingtradingaiassistant@sha256:6475fabf3120452f1b1db98efb038cdd60651cfe1d8e8b12d789464e2ae6b274`, tag `0.1.0-accbb4e7998824d3717b8fb2d33ccb3ca788debe`, image ID `sha256:f3c288d062fee4c367863a09f1348121dfacd970ab6d8ce34a18d8ca9cba1bd8`, private pre-push/post-pull gates passed, `source_dirty=false`; repository visibility `public/private=false`, standard `ubuntu-24.04` runner, Actions caches/artifacts `0`; same-day earlier billing readback recorded GitHub Free budgets at `$0.00`/Usage blocked/storage `$0.00`, with no fresh interactive billing-UI readback because token scopes lacked `user`/`read:packages`. Issue #615 closed COMPLETED / Project Done; Phase 7A only, no engine/provider/broker/order/GTT/ledger/portfolio/paper/backtest change; `#561`, G09 `#332`, V5 `#560` remain OPEN and PR `#577` untouched. [Phase 7A PRD](prd/2026-12-27-phase7a-authenticated-research-browser.md).

### Phase 1 — Verified daily portfolio review

[Portfolio assessments #561](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/561) · [Readiness PRD](prd/2026-12-21-rotation4-portfolio-readiness.md) · [Quantity acceptance cases](prd/2026-12-20-verified-portfolio-quantities.md)

| Step | Outcome and evidence | State |
|---|---|---|
| 1.1 | Reconcile headline, withdrawable and settled own funds. Reject ambiguous payouts and stale rechecks. | Synthetic tests passed, #575 merged |
| 1.2 | Automate supported statement inputs and show precisely which private evidence remains necessary. Verify against a dated account statement. | Statement/RMS binding implemented (synthetic proof, [readiness PRD](prd/2026-12-21-rotation4-portfolio-readiness.md#phase-12-statement-input-automation-and-unresolved-funds-evidence--23-december-2026-ist)); Phase 1.2c adds owner-attested simplified cash mode (live `availablecash`/`net`, configurable 5% reserve, guarded blank-RMS zero policy, warning-only action acceptance, owner-confirmed terminal blank-GTT mapping; real candidate `OWNER_ATTESTED_REVIEW`, zero blockers, [PRD](prd/2026-12-21-rotation4-portfolio-readiness.md#phase-12c-owner-attested-usable-cash-5-reserve-and-simplified-readiness-mode--24-december-2026-ist)); strict dated statement verification remains pending external owner statement |
| 1.3 | Separate manual lots and instructions from strategy fills. Support transition to a dedicated account with a confirmed opening inventory. | Snapshot-bound external trade reconcile into external-only lots, bidirectional trade ownership exclusivity, review trade classification (`UNRECONCILED_MANUAL_TRADES_PRESENT`/`TRADE_OWNERSHIP_CONFLICT`) and `DEDICATED` opening/transition provenance with clean-source gates implemented (synthetic proof, [readiness PRD](prd/2026-12-21-rotation4-portfolio-readiness.md#phase-13-ownership-separation-and-dedicated-account-transition--23-december-2026-ist)); real ledger initialization and account transition pending external owner action under #561; GTT/settlement lifecycle in 1.4 |
| 1.4 | Reconcile GTT status, commitments, pending orders and settlement, including ambiguous fills. | GTT lifecycle/commitment reconciliation and event-sourced `sync-external-gtts`, real `manual_strategy_trade` pending-order reconciliation and `reconcile-order-status`, evidence-bound T+1 buy/sale settlement (`rotation4-settlement-evidence@v1` or fresh snapshot buy headroom, never sale cash from snapshot alone) and `unresolved_activity`/`reconcile-strategy-trade` ambiguity resolution path implemented (synthetic proof, [readiness PRD](prd/2026-12-21-rotation4-portfolio-readiness.md#phase-14-gtt-commitment-pending-order-settlement-and-ambiguous-fill-reconciliation--23-december-2026-ist)); real GTT/settlement evidence and real ledger syncs remain external owner dependencies under #561 |
| 1.5 | Prove corporate-action coverage including revisions, cancellations and event-free dates. | Dated authoritative source contract and hash-linked snapshot/delta release-chain verification with event-sourced `NEW`/`AMENDMENT`/`CANCELLATION` fold, strict watermark/cutoff/license/interval checks, packer (`pack-action-coverage`), verifier (`verify-action-coverage`) and read-only fail-closed `review --action-coverage` wiring (`KNOWN_CORPORATE_ACTION`/`ACTION_UNSUPPORTED_TERMS`/`ACTION_CONFLICTING_EVENTS` vetoes, warning preservation and recheck bundle-swap detection) implemented (synthetic proof, [readiness PRD](prd/2026-12-21-rotation4-portfolio-readiness.md#phase-15-corporate-action-coverage-dated-source-contract-revisions-cancellations-and-event-free-dates--23-december-2026-ist)); real dated authoritative source contract and verified releases remain external owner dependencies under #561 |
| 1.6 | Recover 253 verified reference closes for 252 returns. Reproduce volatility decisions without future data. | Read-only manifest-verified recovery of 253 closes and 252 returns for both modeled cost profiles from retained 2-notice Daily control captures, with strict private-capture validation, causal rolling volatility reproduction against the batch classifier, sanitized CLI summary and explicit `live_readiness_admitted=False` (historical proof, [readiness PRD](prd/2026-12-21-rotation4-portfolio-readiness.md#phase-16-reference-close-recovery-and-causal-volatility-reproduction--24-december-2026-ist)); Phase 1.6b adds explicit owner-authorized opt-in readiness admission (`--admit-recovered-reference`) preserving provenance and default fail-closed behavior ([Phase 1.6b](prd/2026-12-21-rotation4-portfolio-readiness.md#phase-16b-owner-authorized-recovered-reference-history-admission--24-december-2026-ist)); live 253-session receipt history remains time-dependent |
| 1.7 | Verify fresh quotes, trading status, limits and participation at decision time. | Decision-time quote validation implemented: required current-session last-trade timestamp mapped from Upstox milliseconds, 15-minute fresh quoted/retrieved/last-trade boundaries, pre-open/ordering/rollback rejection, strict trading-status/circuit/price validation, original price ceiling and 0.5% 20-session participation using open bid/ask verified synthetically; Phase 1.7b verifies provider availability using documented exchange-wide Upstox status (existing token/User-Agent returns `NORMAL_OPEN`; no new token) and fresh public NSE BOD/suspended catalogs with exact `NSE_EQ`/`EQ` identity, 24-hour freshness and fail-closed handling; real 2026-12-24 open-session observation classified all 10 shortlist symbols `ACTIVE`, cleared `QUOTE_TRADING_STATUS_BLOCKED`, and left 9 quotes `VERIFIED`/1 legitimately blocked by `QUOTE_ABOVE_ORIGINAL_LIMIT`, with allocation/participation quantities withheld pending remaining external evidence ([readiness PRD](prd/2026-12-21-rotation4-portfolio-readiness.md#phase-17b-provider-availability-trading-status-verification-and-403-correction--24-december-2026-ist)); public catalogs refresh daily/selectively, so they are availability evidence rather than an intraday per-symbol halt feed |
| 1.8 | Initialize the persistent ledger once with 100% of verified delivery cash in 4 equal allocations. Rotate 1 per eligible session from any start day. Reconcile deposits and withdrawals once. | Implementation and synthetic proof pass in full portfolio suite (100% verified-cash four-way split, start-day rotation, once-only deposits/withdrawals); private ledger initialized once on 2026-12-24 under owner attestation with 500 bps reserve and confirmed opening inventory (details remain private cache only; real manual review loaded it successfully); strict broker-document-only initialization remains an alternative external path |
| 1.9 | Complete Q11 close, next pre-open, open and closed-day observations. The blocked open observation is partial evidence. | Partial: 2026-12-24 real pre-open (14 blockers), open-session and after-close observations captured (post-1.7b open: 10 quotes, all statuses `ACTIVE`, 9 `VERIFIED`/1 `BLOCKED` by `QUOTE_ABOVE_ORIGINAL_LIMIT`, `QUOTE_TRADING_STATUS_BLOCKED` cleared); after-close owner-attested review on initialized ledger returned `OWNER_ATTESTED_REVIEW` with zero blockers, 10 manual-entry quantities in private cache, zero orders; closed-day and following pre-open windows remain time-gated and strict broker-verified calculation remains external-evidence-gated |
| 1.10 | Review all holdings and candidates on demand using the latest completed scan. Show buy, add, hold, trim or exit, quantities, resulting positions, expiry and reasons. Keep unverified quantities unavailable. | Implementation and synthetic blockers pass; real pre-open/open reports earlier returned explicit BLOCKED results with unverified quantities null and no fabricated rows; after owner-attested mode + ledger initialization, real 2026-12-24 after-close review returned `OWNER_ATTESTED_REVIEW` with zero blockers, allocation plan and 10 manual-entry quantities (private cache only; no orders); strict broker-document verified mode remains externally gated |

### Phase 2 — Historical reliability

[Historical audit](../research/rotation_challenger/HISTORICAL_DATA_FEASIBILITY_AUDIT_2026-12-21.md) · [Long-horizon PRD](prd/2026-12-15-long-horizon-swing-research-prd.md) · [Membership evidence ledger PRD](prd/2026-12-24-historical-membership-evidence-ledger.md)

- **2.1 Delivered** — #574 inventoried the archives. The frozen 2015–2026 baseline is exploratory. Reliable 2010–2026 evaluation remains blocked.
- **2.2 Delivered** — The read-only membership evidence ledger classifies all 2,960 baseline sessions per index, with strict notice/member validation, official-capture anchoring/reconciliation and explicit unknown/retrospective/third-party states ([PRD and real verification](prd/2026-12-24-historical-membership-evidence-ledger.md)). Real retained evidence proves only 7 Nifty 500 sessions at decision time (plus 93 retrospective-only), 0 Nifty 200 sessions (1,415 third-party-only), leaves 2,860 Nifty 500 / 1,545 Nifty 200 unknown, and reports 56 missing complete monthly reports and 3 excluded pre-open captures.
- **2.3a Delivered** — Bounded official Wayback recovery added **17 v2 captures** (7 Nifty 500, 10 Nifty 200) under a new data-root subtree without touching Phase 2.2 evidence, and extended the ledger to both indexes and pre-2015 dates ([PRD and real verification](prd/2026-12-25-historical-membership-capture-recovery.md)). On the 3,836-session provisional observed grid (`2011-06-22..2026-12-14`), Nifty 500 had 9 proven/116 retrospective/3,711 unknown and Nifty 200 had 26 proven/6 retrospective/1,385 third-party-only/2,419 unknown; 80 complete monthly-report months remained missing.
- **2.3b Delivered** — PR #594 merged as `c17ad2cba48a82814973bc3fd6a8fb7430419dac` (Quality CI `51760733429`, main CI `51769642209`, OCI `51769675670` passed). Bounded official notice recovery/extraction retained **1,348 releases** (10 unretained links, remaining 0), parsed **2,704 target rows** (2,678 resolved, 26 unresolved, 0 malformed parse failures, one explicit 2021 revocation dependency gap; 11 image-only PDFs), and produced the combined **2,174-row** notice ledger plus **554-row** pre-2015 extraction under the new `universe_snapshots/official-membership-notices-v1` subtree without touching existing data. Read-only ledger v3 (one contradicted 2022-05-04 official capture quarantined; pre-open 3 excluded) on the same 3,836-session grid classifies **Nifty 500 as 43 decision-time-proven / 115 retrospective-only / 3,678 unknown** and **Nifty 200 as 109 proven / 6 retrospective-only / 1,385 third-party-only / 2,336 unknown**; `all_sessions_proven=false`, pre-2015 identity/unresolved symbols, one 2021 revocation dependency gap and 80 complete monthly-report months remain gaps ([Phase 2.3b PRD](prd/2026-12-25-historical-membership-notice-recovery.md)). No baseline/strategy/policy/promotion change; 2010–2026 backtest remains blocked.
- **2.4 Delivered** — PR #598 merged as `afef77cb8da56a0bfc55a27c0403cbf9df5dcd21` (reviewed candidate `41fa219b6bed29b5153c61731d2f18b2aabe0913`, tree `ca0042aacd1128e3df9bf00450e11dc10842e9a1`; Quality CI `51786708274`, main CI `51794266317`, OCI `51794298541` passed) after two fresh independent approvals and one tests-first correction round. [Phase 2.4 PRD and real verification](prd/2026-12-25-historical-security-identity-succession.md): read-only identity ledger over 3,845 Bhavcopy sessions (2011-06-22..2026-12-24), 39 official roster captures and released notices; 13/24 pre-2015 unresolved notice names resolved retrospectively, 2 ambiguous, 9 unresolved; 4,290 transition/conflict rows with `OBSERVED_OFFICIAL_IDENTITY` labels, original conflict text and roster>udiff pair display precedence; single verified Dixon `INE935N01012 -> INE935N01020` 1:5 split link labels 3 rows explicit (dedicated + DIXON symbol/name transitions), while 4,287 remain succession-unresolved (4,270 non-DIXON rows + 17 DIXON name conflicts); no baseline/strategy/policy change. 2.5–2.6 then reconcile corporate actions/entitlements, delistings/terminal proceeds, calendars and sector/industry history; preserve unknowns and dated sources.
- **2.5 Delivered** — [Phase 2.5 PRD and real verification](prd/2026-12-25-historical-corporate-action-entitlements.md): deterministic read-only evidence ledger over 75 digest-valid 2013–2026 NSE annual corporate-action snapshots (160,144 raw rows, 30,354 full-field records, 30,341 canonical events after 13 snapshot faceVal observation merges; 28,911 EQ canonical; 5 multi-series identity groups; 1 residual same-series date-term conflict group / 2 variants; ex-dates 2013-01-03..2026-12-30). Admitted **939** retrospective equity unit factors (460 splits + 479 bonuses) with exact rationals and non-gating face-value observations; preserved dividend/rights/buyback/meeting/restructuring as evidence-only or unresolved, 0 terminal events/proceeds (scan all 30,341) and 0 publication timestamps; all 17 gap keys reported; artifacts summary `1e032d62…` / evidence `90db0c16…` / factors `6b5876c1…` / gaps `70b5e431…`. No baseline/strategy/policy/network/entitlement-booking change. PR #601 merged as `4b83f864041dc457c8b0bcf3a007760d1d7fa7a5` (reviewed candidate `414c6729e65375d428f756be0419ab906186fd3b`, tree `7de4d6cd30d5dd4f0e5121e3d426637264f1e3a6`; Quality CI `51804238346`, main CI `51809604831`, OCI `51809638526` passed).
- **Scope decision · 25 December 2026** — Owner directed leaving 2010–2012 recovery for now, keeping the active historical window **2015–2026**, and using **Nifty 500 only** as the active universe. Nifty 200 active constituent/benchmark/reconciliation and symmetric-comparison work is deferred; existing Nifty 200 artifacts are preserved read-only and are not an acceptance dependency. Preserve pre-2015 gaps in the audit/ledgers; remaining Phase 2 milestones 2.6–2.9 were subsequently fast-forwarded/skipped for current needs per owner direction below, without paid provider purchase or baseline/strategy/policy change.
- **2.6 Scoped; fast-forwarded/skipped for current needs (Nifty 500 only)** — [Phase 2.6 PRD](prd/2026-12-25-historical-calendar-industry-evidence.md): read-only trading-calendar and Nifty 500 industry-classification evidence ledger for active window 2015–2026. Validates 21,786 retained calendar schedule files (99 sessions 2026-08-03..2026-12-24; calendar conflict 2026-11-08), 2,969 raw Bhavcopy sessions 2015–2026, and retained Nifty 500 industry audit/month-end evidence (144 months 2014-12..2026-11: 88 verified retrospective months, 56 missing; 87 active-scope months verified, 56 missing; month-end bindings 87 with 2 exception months/2 unmatched rows; publication timestamps unverified). Emits deterministic calendar/industry rows, summary and gaps; no Nifty 200 active work, baseline/strategy/policy/network/data-root mutation; existing Nifty 200 artifacts preserved.
- **2.7–2.8 (fast-forwarded/skipped for current needs)** — Backfill verified prices, breadth, liquidity and total-return benchmarks with warm-up. Reproduce the frozen baseline before extending all supported profiles, rotation variants and the full-history pooled comparison. Show continuous and independent ₹10 lakh annual resets, monthly P&L, both costs and partial years.
- **2.9 (fast-forwarded/skipped for current needs)** — Require admissible walk-forward evidence with 5 development years, 1 validation year and at least 10 complete scored years, preferably 15. Do not count previously examined history as untouched.

### Phase 3 — Selection, returns and downside

- **3.1–3.2 (delivered; PR #607 merged as `d98090db0cdac4d46bd434f8e284ad8327bce83d`)** — Build on #568 scanner findings. [Phase 3.1–3.2 PRD](prd/2026-12-26-phase3-selection-entry-diagnostics.md). Real corrected Nifty 500 run (2015-01-01–2026-12-14, 2,961 sessions, 25/50 bps, baseline parity hashes validated) carried forward #568 selection arms/matched cells, counted unfilled purchase orders (25/50 bps: 9,079/9,049 requested, 7,027/7,008 filled-full, 126/126 reserved-unfilled, 1,924/1,913 unfunded) and execution/selection missed winners, and tested two pre-registered full-account arms: **`T_EXTENSION_PAUSE` rejected** (25/50 bps CAGR 14.0031%/11.6298% vs baseline 14.8326%/12.4283%; win 47.5610%/45.1637% vs 46.6914%/44.7094%; max DD 25.5594%/28.0758% vs 26.1853%/28.7967%; fails ≥15% CAGR and ≤25% DD); **`C_SMA20_CONFIRMATION` rejected** (CAGR 12.7503%/10.7722%; win 44.4850%/43.2849%; max DD 23.2872%/25.0566%; material return/win regression; 50 bps DD >25%). Matched-order T1/C1 also failed their diagnostic screen. No promotion; #592 owns benchmark reporting. Deferred gate-derived quality ranking remains a separate Phase 3/5 backlog experiment, not active here.
- **3.3–3.5 (delivered as PR #609; all three pre-registered arms rejected for this milestone)** — Test exits, profit taking, trims, retention, replacements, losing years and recovery time, including open holdings in losing-month attribution. Measured 26 December 2026: `PROFIT_TRIM_TRAIL20_15` rejected (25/50 bps CAGR 12.9939%/9.9721%, win 47.7110%/45.3830%, max DD 24.4765%/27.6565%); `EXIT_TRAIL20_LOSS_10` rejected (13.8866%/10.9618%, 42.2561%/39.9390%, 25.3513%/28.5758%); `RETAIN_TOP20_REPLACEMENT` rejected (15.3715%/13.1578%, 46.2979%/45.1031%, 26.0948%/27.0901%). No promotion; [Phase 3.3–3.5 PRD](prd/2026-12-26-phase3-exit-retention-attribution.md).
- **3.6–3.8 (delivered as PR #611; both arms rejected, financial boundary/V5 gate preserved)** — Compare risk-aware sizing and pooled deployment under matched exposure and costs. Keep company financial evidence separate from active swing scoring. Revisit [V5 #560](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/560) only after its failed validation is resolved. Measured 26 December 2026: `RISK_VOL_TARGET_20` rejected (25/50 bps CAGR 7.2043%/5.2357%, win 47.5895%/45.9310%, max DD 18.7235%/21.8245%, mean exposure 43.07%/42.89%); retained corrected pooled vs rotating rejected (CAGR 13.1376%/8.6969% vs 14.8326%/12.4283%, DD 34.9687%/42.0854% vs 26.1853%/28.7967%); financial coverage insufficient and kept separate; V5 not revisited. [Phase 3.6–3.8 PRD](prd/2026-12-26-phase3-risk-pooled-financial-boundary.md).

Research reference, corrected Nifty 500 at standard costs: 14.83% CAGR, 46.69% win rate and 26.19% maximum drawdown. No promotion. Target ≥15% CAGR, meaningful win-rate improvement, ≤25% drawdown and 95–100% actual investment when justified. Count fills, not reservations. Track positive years and 1%, 2% and 5% thresholds. Do not force trades or loosen the risk ceiling. Report stressed costs, benchmarks and uncertainty. **Research-gate rule update (27 Dec 2026, `gate_summary_v2` in `research/rotation_challenger/research_gates_v2.py`):** keep `continuation_candidate` strictly for arms passing every absolute target (`≥15%` CAGR, `≤25%` DD, no `≥1 pp` regression, `≥1 pp` gain at 25 bps at both costs), and add a separate **`beats_baseline_candidate`** tier for arms that strictly beat the frozen baseline on net CAGR and do not worsen max DD at **both** 25 and 50 bps with no `≥1 pp` CAGR/win regression—even when the absolute `≤25%` DD or `≥1 pp` bar is not yet met. Frozen Phase 3 v1 artifacts remain unchanged; under v2, `RETAIN_TOP20_REPLACEMENT` qualifies as a `beats_baseline_candidate` for follow-up research. **Named challenger reference benchmark (27 Dec 2026, exploratory in-sample — pending ablation/ex-2021 validation, `promotion: none`):** compare future selection/ranking/exit experiments against **both** frozen `BASELINE_R4` (`14.83%/12.43%` CAGR, `46.69%/44.71%` win, `26.19%/28.80%` DD) **and** **`GATE_RANK_NOVOL_PLUS_RETAIN`** (top-20 `75%` original rank + `25%` 4-factor no-volume gate score `weekly/CLV/extension/risk` combined with `RETAIN_TOP20_REPLACEMENT`: **`16.18%/14.21%` CAGR, `46.74%/44.93%` win, `26.07%/27.34%` DD, `413/426` recovery, `₹8.47L/₹12.44L` fees**). Production/live defaults remain frozen pending hard `≤25%` DD and out-of-sample / forward-paper validation. **Follow-up defensive contenders (27 Dec 2026, exploratory in-sample, `promotion: none`):** across a 3×3 exact-cash sensitivity grid (`38/40/42%` × `20/25/30%`), `CAP30` passed `beats_baseline_candidate` at every breadth threshold. **`NOVOL15_CLENOW10_BREADTH42_CAP30`** is the first pure-equity contender under `25%` DD at 25 bps (`15.33%/13.57%` CAGR, `11.35%/9.30%` ex-2021, **`24.45%/25.33%` DD**; exact `+5.5%` daily cash: `16.96%/23.34%` DD at 25 bps, `15.17%/24.23%` DD at 50 bps). Earlier `NOVOL15_CLENOW10_BREADTH40_CAP25` (`15.17%/12.72%`, `25.34%/26.53%` DD; exact `+4%` cash: `16.40%/24.50%` DD, `2` neg) remains tracked alongside it. **Low-fee cadence finding (27 Dec 2026):** `WEEKLY5D` + breadth cap regressed (`28.2%–30.5%` DD, delayed cap response), while `NOVOL15_CL10_WEEKLY3D_B42C30` passed `beats_baseline_candidate` on pure equity (`14.96%/13.37%` CAGR, `47.81%/47.14%` win, `25.46%/26.12%` DD, fees cut `~35%` to `₹5.70L/₹8.56L`; exact `+5.5%` cash: `16.60%/24.33%` DD, `2` neg). Removing the 2/industry cap, widening retention beyond top-20, and Sharpe momentum all worsened DD. See [research findings ledger](notes/2026-12-25-research-findings-ledger.md).

### Phase 4 — Market awareness

[News and events #571](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/571) · Future research.
Test company disclosures, news sentiment, global markets, currencies, rates, crude, geopolitical events, institutional flows, market breadth and sector contagion. Distinguish direct exposure from peer effects. Compare overnight, pre-open and intraday evidence at feasible prices. Include existing holdings, contrary evidence, missed rebounds and abstention. No new live signal.

### Phase 5 — Continuous improvement

[Signal monitoring #567](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/567) · Future research.
Retain dated predictions and abstentions, measure false alarms, missed opportunities and deterioration across regimes. Evaluate challengers independently on frozen inputs. Record negative results. Require review and owner approval for a policy change. No automatic promotion.

### Phase 6 — Assisted execution

Future, separately authorized. Verify broker permissions and registered IP, present the exact basket and require explicit approval. Simulate stale prices, duplicates, rejections, partial fills, cancellation, stop controls and restart recovery. Reconcile broker receipts, ownership and final positions before considering real execution. A research review grants no order authority.

### Phase 7 — Authenticated Docker web app

[Web epic #457](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/457) · [Web application PRD](prd/2026-12-23-swing-web-app.md) · [Phase 7A PRD](prd/2026-12-27-phase7a-authenticated-research-browser.md) (Issue #615, closed COMPLETED / Project Done) · **Phase 7A delivered** as PR #617 (merged as `accbb4e7998824d3717b8fb2d33ccb3ca788debe`, tree `2c0a5e5e9682014270dcf12ec9381ccd75f8b97e`; reviewed candidate `11eba02acb2d32212637bfd639b6d027020f509b`; both correction re-reviews approved; Quality CI `52054312834`, exact-tree main CI `52060106833` and private OCI `52060163926` passed with digest `ghcr.io/krunaldodiya/swingtradingaiassistant@sha256:6475fabf3120452f1b1db98efb038cdd60651cfe1d8e8b12d789464e2ae6b274`, `source_dirty=false`). **Phase 7B delivered** as PR #620 (merged as `353ab3d2`, [Phase 7B PRD](prd/2026-12-27-phase7b-daily-workspace.md)): multi-session archive, malformed-session gaps, escaped report reader, company history, session compare, owner-isolated PostgreSQL watchlists, formula-safe CSV/JSON exports, and read-only timer snapshot, followed by hardening fixes for full POSIX/Windows path & key redaction, non-finite JSON rejection, and company-history truncation notice. Phase 7C-1 coverage/query delivered as PR #627, Phase 7C-2 bounded jobs/worker as PR #628, Phase 7D–7F portfolio/evaluation/intelligence as PR #629, simulator UI and canonical reports as PR #641 via #649, and the isolated local-engine worker/validated report envelope as PR #658. The app is local-only and `SWING_WEB_LOCAL_BACKTEST_ENABLED` defaults to `false`; Docker worker packaging/verification and benchmark limits remain open under #637. No live provider/broker/order/GTT/ledger mutation or strategy promotion. Current release state and acceptance checks are tracked in the [ten-milestone status](prd/2026-12-29-beyond-16pct-cagr-roadmap-prd.md#current-ten-milestone-status-and-acceptance-checks).
Start with Django login and a retained research browser using Inertia, React, Vite and Tailwind in Docker Compose. Then add daily research, watchlists, comparison, data coverage and controlled jobs, private portfolio views, paper and backtest reporting, and qualified intelligence. Use Anthropic’s `frontend-design` skill and screenshot review. Keep shared engine, CLI and MCP contracts intact.

**Independent qualification** — [G09 #332](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/332) remains open pending external evidence. Track its required observations separately from the web project.

## Earlier release checkpoints

## Historical first-release priority

Historical scope follows. The [delivery roadmap](#delivery-roadmap) above governs current sequencing.

Accepted owner direction, October 6, 2026: finish a usable swing-research tool for
an admitted point-in-time Nifty 100 selection or an explicitly supplied supported
stock list, then use it, observe its behavior and improve demonstrated gaps.
[The retained owner decision](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/274#issuecomment-6018542831)
and [roadmap delivery Issue #276](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/276)
govern this priority update.

Delivered research facts and causal setup building blocks count as progress.
Further sprints must close a demonstrated gap in that usable workflow rather
than automatically add another descriptive fact or interpretation version.
[Plan 34](plans/34-swing-research-feature-map.md) still requires a concrete unmet
question and the smallest adequate, non-duplicative slice.

### 21 December 2026 research consolidation checkpoint

The long-horizon research stack is consolidated on `main`: the unified
seven-profile research selector and pooled Selective Sizing comparison (#565),
the rotating allocation-count experiment and diagnostics (#566), the
stock-selection Phase 0/1 evaluation and frozen experiments (#568), pooled
whole-account first-batch sizing with its PRD checklist/basket-integration record
(#564), and the read-only Rotation-4 portfolio-readiness CLI/Q11 blocked
observation (#570). All results are exploratory reconstructed history where not
otherwise verified; no strategy promotion, default switch, scheduled-paper,
broker or live-trading change occurred, and trading remains disabled.

For outstanding work see the [delivery roadmap](#delivery-roadmap).

### Finite first-use checklist

Sprint 47 must map each outcome below to delivered contracts, exact evidence and
remaining gaps. This checklist defines what to reconcile; it does not declare
these outcomes finished or approve their unspecified implementation details.

1. **Choose stocks:** support the exact point-in-time default Nifty 100 selection
   and an explicit supported canonical list, preserving order, identity and
   selection provenance. Respect existing processing bounds; any necessary
   orchestration must preserve whole-list semantics. Never silently omit stocks
   or substitute membership for eligibility.
2. **Produce coherent current research:** reuse admitted completed-session data
   and necessary Structure, Price Action, Volume and Relative Strength facts,
   with applicable market/Industry/event context, timing, provenance and explicit
   unsupported or insufficient outcomes. Optional context remains additive.
3. **Identify explainable candidates:** reuse causal detection and delivered
   comparison/continuity/invalidation/age/level facts. Specify only the missing
   generation, confirmation, validity and correction/duplicate semantics needed
   by the chosen working path; facts alone do not establish an active signal.
4. **Meet safety and eligibility requirements:** define the objective versioned
   capability, history, mapping, data-quality, liquidity/turnover, price-integrity
   and event-risk evidence required before actionable suggestions. Mandatory
   failures remain closed. This roadmap invents no threshold or source authority.
5. **Return understandable AI-assisted output:** the external compatible agent
   explains versioned tool facts and gives supported suggestions or NO_TRADE.
   Freeze the required structured response/evidence contract and check unsupported
   claims. The deterministic core continues to own calculations and validation;
   it does not become an LLM or make autonomous trading decisions.
6. **Run a practical end-to-end workflow:** provide a clear entry point and
   first-use instructions for default selection and explicit lists. Demonstrate
   actual success, no-match/no-trade and unknown/failure paths within the declared
   data and acquisition authority; synthetic checks alone do not prove live use.
7. **Qualify the first usable release:** retain independent exact-current reviews,
   every applicable safety/test/coverage/build/installed/private-release gate,
   exact receipts and tracker closeout. Distinguish deterministic correctness,
   real source/workflow qualification and AI interpretation evidence. First use
   cannot carry an unqualified performance claim.
8. **Observe and improve after qualified first use:** establish the smallest
   authorized observation path for versioned research/AI decisions, opportunity
   retention, no-trade behavior and later outcomes. Preserve point-in-time
   knowledge, execution, costs/slippage, out-of-sample and walk-forward rules for
   the claims they support. Broader accepted historical/AI/effectiveness work
   remains explicit; operational correctness is not evidence of profitability.

### Priority order and next sprint

**Sprint 51 is delivered:** [Issue #290](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/290)
and [PR #291](https://github.com/krunaldodiya/SwingTradingAIAssistant/pull/291)
delivered the usable retained observation and comparison workflow under
[Plan 64](plans/64-retained-stock-observation-workflow.md).

**Sprint 52 is delivered:** [Issue #292](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/292)
and [PR #293](https://github.com/krunaldodiya/SwingTradingAIAssistant/pull/293)
delivered the repaired retained-observation decision boundary under
[Plan 66](plans/66-source-bound-supported-decision-repair.md), main
`b1840fab6509e4343958e17e3792bf9e8d586675`. Its `UNKNOWN` eligibility and
`NO_TRADE` decision output preserve the G03/G04 source/policy block.

**Sprint 53 is delivered:** [Issue #294](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/294)
and [PR #295](https://github.com/krunaldodiya/SwingTradingAIAssistant/pull/295)
delivered the offline owner-staged NSE reference-package inspection path under
[Plan 67](plans/67-owner-staged-nse-safety-evidence.md), main
`a826f530e2d9dde7757e7245edbafd3ba90200e2`. It has no automated source
collection, source-authentication, eligibility or actionability claim; a valid
staging report remains `UNKNOWN`.

Sprint 54 established the G03 source-and-criteria admission boundary under
[Plan 68](plans/68-g03-source-and-criteria-admission.md). **Sprint 55 is delivered**
through [Issue #299](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/299),
Milestone 47, and [Plan 70](plans/70-automated-supported-signal-decisions.md)
(PR #300, PR #306, PR #308). It delivered the automated provider-backed G03 24/7
safety eligibility policy, the G04 causal research-candidate decision policy,
G07 analytical family disposition, and G08 live provider qualification across
the Nifty 100 with zero credential or raw payload disclosure.

**Sprint 56 is delivered** through [Issue #309](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/309),
Milestone 48, and [Plan 71](plans/71-automated-scan-and-ai-assistant-briefing.md)
(PR #310). It implemented the installed `signal-decisions scan` CLI with `--nifty100`,
automated causal Break-of-Structure baseline discovery, and the versioned
`swing-trade-brief@v1` contract with bounded AI assistant guidance (closing G06
and the G10 scanner slice).

**Sprint 57 is delivered** through [Issue #311](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/311),
Milestone 49, and [PR #312](https://github.com/krunaldodiya/SwingTradingAIAssistant/pull/312).
It packaged the First Usable Release: end-to-end onboarding, workflow guidance,
AI assistant prompt templates, and release documentation (closing G10).

**Sprint 59 is delivered** through [Issue #316](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/316)
and [Plan 73](plans/73-paper-observation-tracking-registry.md). It implemented the
paper-observation registry and forward candidate monitoring, closing G11 without
real-money execution or a performance claim.

With G01, G02, G03, G04, G05, G06, G07, G08, G10, and G11 delivered, the finite gap ledger
has **2 remaining outcomes (G09, G12)**.
The still-open [Issue #250](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/250)
is a separate hosted-CI recovery obligation; it neither reopens a product outcome
nor permits local-CI fallback.
October7 accepted owner course correction: related tasks belong in usable
delivery groups, with independent work in the same group allowed in parallel.
This reorganizes execution without changing the original gap count or evidence.

| Delivery group | Combined remaining outcomes | Usable result / dependency |
| --- | --- | --- |
| Practical research workflow | G05, G08, descriptive portion of G10 | Record/revisit/compare observations with actual-source qualification and instructions; no actionable claim. Sprint51 is the first working slice. |
| Historical/AI qualification | G09 | Source-bound historical and AI evidence before a decision-support claim. |
| Observation and phase audit | G12 | Complete phase evidence after qualified paper observation. |

These are four delivery groups, not four promised sprints. G10 has intermediate
and final acceptance in two groups and is counted only once. Working-path
design, implementation, tests, instructions and applicable qualification stay
together when they serve one outcome. Preparation alone closes no behavior gap.
Capital/portfolio work and five Future issues remain separately excluded.

**Sprint50 design is delivered:** [Issue288](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/288)
/ [PR289](https://github.com/krunaldodiya/SwingTradingAIAssistant/pull/289) /
main `0bba1769619cad7c6159c986e8c42c690f04d3b7`. Plan63 reconciles the safety
evidence and G05 prerequisites with both complete independent reviews and
lightweight documentation/security delivery. It closes no behavior gap or
runtime qualification; G03–G12 remain ten. Its dated preparation checkpoint
is superseded for status by the live final Issue and retained closeout receipts.

October7: **[Sprint49 G02 is delivered](sprints/sprint-49.md)** through
[Issue285](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/285) /
[PR286](https://github.com/krunaldodiya/SwingTradingAIAssistant/pull/286), code main
`c7f4b77c8e43e7c7e2e05514fbf5f0ee2bcbfe9b`. Exact retained Nifty100 selection
and explicit 1–100-stock research preserve whole-list identity and original G01
reports under [Plan62](plans/62-exact-selection-whole-list-research.md). All twelve
rows, both complete exact reviews, 8,513 tests / 87.88% coverage, installed/native/
prior-wheel/security, main/private publication/fresh pulls and tracker closeout
pass. The finite count decreases11→10. Actual source/AI qualification and the
complete signal/product claim remain open; earlier dated checkpoints retain
their original scope.

**Sprint 47 is delivered** through PR #281 and main
`15c007111b4706d5a4fea2627d15766cde9f0698`; Issue #278 is closed/completed.
[Plan 61](plans/61-first-use-gap-reconciliation.md) reconciles this checklist
and freezes the next working path. The original accepted baseline had **12 distinct open
outcomes**, with dependencies and observable closure evidence: six primarily
before use, four needing owner disposition, two after research use. These are
not 12 promised sprints; planning completion does not close a behavior gap.

**Sprint 48 G01 is delivered:** [Issue #282](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/282)
and [PR #283](https://github.com/krunaldodiya/SwingTradingAIAssistant/pull/283)
join current research and existing causal candidate facts from the same admitted
observations. Both independent exact reviews, GitGuardian, **8453 tests / 87.85%
coverage**, installed SDK/CLI/native Linux qualification, main admission and
private publication/pulls passed. Qualified code main is
`92da97564c11ab956427851154dee94124547b12`; Issue/Project/milestone are closed/Done.
See the [Sprint 48 delivery record](sprints/sprint-48.md) for exact receipts.

The finite ledger now has **10 open outcome gaps (G03–G12)**, down from the
original 12: four primarily before use, four requiring contract disposition,
two after research use. These are outcomes, not 10 promised sprints. G01/G02
are closed; remaining eligibility/safety, policy and actual source/AI workflow
dependencies need their own bounded contracts and evidence. This closeout
freezes no new scope. Real source/workflow, AI interpretation and effectiveness
qualification remain open, as do all eight signal-phase obligations.

| Priority | Outcome | Dependency and completion rule |
| --- | --- | --- |
| 1 | Reconcile the finite first-use checklist and freeze the smallest usable path | Count remaining evidence-backed gaps, not modules or document volume. |
| 2 | Close required selection/safety, candidate/external-AI and lifecycle gaps | Order by actual dependencies; reuse delivered facts and specify persistence only if the path needs it. |
| 3 | Connect and qualify the usable Nifty 100 / explicit-list research and suggestion workflow | Complete working success and negative/unknown paths with all applicable current gates. |
| 4 | Observe use, correct measured gaps and finish applicable research/AI/effectiveness qualification | Keep claim-specific evidence mandatory; observation can add calendar time. |
| Later | Additional analytical facts and risk/capital/read-only portfolio expansion | Separately scope demonstrated needs; preserve existing accepted capabilities. |

All eight [Plan 47 phase outcomes](plans/47-causal-setup-detection.md#signal-phase-completion-baseline-and-ordered-gaps)
remain individually tracked. This order neither marks the signal phase complete
nor silently removes analytical, lifecycle or research obligations. All five
issues marked Future remain excluded. No new provider, threshold, trading
strategy, recommendation rule or persistence model is approved by this map.

Remaining-sprint estimates must come from the reconciled finite gap list and
bounded slice allocation. Completed outcomes reduce that list; additions name
their source and reason. Earlier broad forecasts are historical assumptions,
not a current countdown or a reason to keep the same estimate after delivery.

### Latest verified delivery: Sprint49

[Sprint49](sprints/sprint-49.md) delivers exact retained current-at-retrieval
default Nifty100 and explicit 1–100-stock descriptive research at code main
`c7f4b77c8e43e7c7e2e05514fbf5f0ee2bcbfe9b`.
[Quality37591216597/1](https://github.com/krunaldodiya/SwingTradingAIAssistant/actions/runs/37591216597),
[main admission37597028474/1](https://github.com/krunaldodiya/SwingTradingAIAssistant/actions/runs/37597028474)
and [private publication37597061287/1](https://github.com/krunaldodiya/SwingTradingAIAssistant/actions/runs/37597061287)
all pass, with both exact reviews, 8,513 tests / 87.88% coverage and complete
installed/native/pull/tracker receipts. G01/G02 are closed; G03–G12 remain open.
This is component delivery, not complete source/AI/product qualification.
The immutable qualified image remains labelled with that runtime commit; this
Markdown reconciliation does not create a newly qualified runtime image.

### Earlier verified delivery: Sprint48

[Sprint 48](sprints/sprint-48.md) delivers the descriptive same-observation
SDK/CLI bridge at code main `92da97564c11ab956427851154dee94124547b12`.
Quality run [37562606282](https://github.com/krunaldodiya/SwingTradingAIAssistant/actions/runs/37562606282),
main admission [37569558508](https://github.com/krunaldodiya/SwingTradingAIAssistant/actions/runs/37569558508)
and private publication [37569582049](https://github.com/krunaldodiya/SwingTradingAIAssistant/actions/runs/37569582049)
all pass. At that Sprint48 checkpoint G01 closed and G02–G12 remained open. This is component delivery,
not the complete Nifty 100 suggestion workflow or signal-phase completion.

### Previous verified delivery: Sprint 46

[Issue #274](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/274) /
[Plan 60](plans/60-first-inclusion-close.md) is fully delivered through
[PR #275](https://github.com/krunaldodiya/SwingTradingAIAssistant/pull/275), main
`c7abb3a3128f15f340e080857bbebafc9a14ba4e`. Both independent current reviews,
8400 selected tests / 87.84% aggregate branch coverage, installed/native OCI and
prior-wheel recovery passed. Exact main admission and private publication,
fresh tag/digest pulls, full retained receipts, all 33 acceptance rows,
Issue/Project/milestone closeout and ancestry-safe local main agree. The original
failed run and approved fixture exception remain retained. This completes that
bounded descriptive fact, not the signal phase or the first usable whole tool.

## Historical delivery context

The dated checkpoints and earlier programmes below preserve their original
planning-time evidence, including then-active or pending states. The current
priority and verified delivery above supersede their sequencing/status wording;
live GitHub tracking and accepted scoped contracts remain authoritative.

## Sprint46 current checkpoint (2026-10-06)

[Issue274](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/274)
and [Plan60](plans/60-first-inclusion-close.md) govern one descriptive fact:
ABOVE/AT/BELOW for the final close of the earliest admitted post-event range-
including session against the original broken high; explicit NO_INCLUSION
retains the finite-window boundary. Genuine actual-producer RED then GREEN,
working SDK/CLI and94 focused cases pass. Complete matrix/reviews/hosted release
and closeout remain pending; native Goal active and live tracker governs.
Sprint45 is verified delivered at main `f8dc5a439da0e6c419e6f50e8ce733f947cafe21`
through PR273,8138tests/87.83%, both reviews, quality37448764279,
main37454496636/privatepub37454525025 and Issue272/ProjectDone/milestone37closed.
Preserve prior historical checkpoints. All eight Plan47 outcomes remain distinct
and incomplete; no new trading/expiry/eligibility/provider/Future/money scope.


## Sprint45 current checkpoint (2026-10-06)

[Issue272](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/272)
tracks accepted [Plan59](plans/59-inclusion-aware-setup-interpretation.md): one
coherent six-fact same-pair packet and checked external inclusion/earliest-session
claims. The working path passes; complete matrix, independent review and hosted
release remain pending. Goal active. Live tracking governs this checkpoint.
Sprint44 is delivered at main `5a7c265c4d1d518b387537cdfa61f60f303d5a46`.
All eight Plan47 outcomes remain distinct; signal-phase and product qualification
are incomplete. No expiry, eligibility, confirmation, new source/model, Future
issue or money/risk/capital scope is admitted by this sprint.


## Sprint 44 — earliest completed range inclusion, October 6, 2026

[Sprint44](sprints/sprint-44.md), [Issue270](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/270)
and [Plan58](plans/58-completed-level-range-inclusion.md) govern one optional
bounded descriptive fact: earliest completed post-event range including the
original broken high within the current admitted21-session window. There is no
successful-retest, exact-tick, eligibility, expiry or recommendation policy.
This is a pre-delivery checkpoint; live Issue270 owns reviews/full gates/merge/
main/private publication/tracker/Goal closeout. Preserve historical checkpoints.

Sprint43 is verified complete through PR269/main
`c21ad5c6b4253abc59e3a977f1d06b844fd4be7d`, tree
`415c161a52013c591fc22974b0f95bada19a0fd5`, quality37411919905,
main admission37415365320 and private publication37415383219. Actual7530 tests/
87.78% aggregate branchcoverage, both independent exact reviews, private digest
fresh pulls/logout and full retained receipts passed; Issue268/privateProjectDone/
milestone35closed and localmain agree. Sprint44 preserves all nine prior
installed maps and the exact90-minute compact hosted workflow. Overall signal
phase and product qualification remain incomplete.

## Sprint 43 — coherent range-aware interpretation, October 6, 2026

[Sprint43](sprints/sprint-43.md), [Issue268](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/268)
and [Plan57](plans/57-range-aware-setup-interpretation.md) govern additive v3
same-pair evidence and checked external responses: unchanged continuity,
invalidation, age and close plus the delivered inclusive range relation.
There is no new calculation, retest/confirmation/eligibility policy or signal
phase completion. This is a pre-delivery checkpoint; live Issue268 owns exact
reviews, full gates, normal merge/main/private publication and tracker/Goal
closeout. Earlier checkpoints preserve their original evidence.

Sprint42 is verified complete through PR267, main
`6415ff7e0bf5584458f2e9065f25196245377614`, tree
`e13aeea1e2f7ffd4691af8e80dc23894f1938e19`, quality37401520238,
main admission37406963931 and private publication37406982790;
Issue266/privateProjectDone/milestone34closed0open. Full7,250 tests and87.73%
aggregate branch coverage passed; retained original13/8/12 closeout evidence
remains under the Sprint42 receipt directory. Sprint43 preserves the accepted
90-minute compact CI workflow and eight prior installed maps.

## Sprint 42 — latest completed level range, October 5, 2026

[Sprint42](sprints/sprint-42.md), [Issue266](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/266)
and [Plan56](plans/56-latest-completed-level-range.md) govern one optional
inclusive low/high range fact for the latest completed post-event bar against
the unchanged original broken high. No exact traded tick, successful retest,
confirmation or eligibility policy. Existing contracts remain unchanged; signal
phase incomplete. Pre-delivery checkpoint: live Issue266 owns exact review,
full gates, merge/main/private publication and tracker/Goal closeout.

Sprint41 is live-verified complete through PR265, main
`1605fb0cdb7174b2c4fbdab9d338e55f6112d13d`, tree
`1d7c025cd62e78220dadd5a4e7b64d6fb6a105d8`, quality37321302829,
main admission37326472797 and private publication37326506016;
Issue264/privateProjectDone/milestone33closed0open. Prior checkpoints remain
historical, complete evidence retained.

Requested remaining core-product estimate before starting: provisional20–30
bounded sprints including42, excluding five Future issues. Signal6–10,
risk/read-only portfolio4–6, evaluation/paper5–8, integration/qualification3–5
with overlap; Plan56 records assumptions. Not committed future scope, a fixed
countdown/date or phase percentage; real observations add calendar time.


## Sprint 41 — coherent level-aware interpretation, October 5, 2026

[Sprint41](sprints/sprint-41.md), [Issue264](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/264)
and [Plan55](plans/55-level-aware-setup-interpretation.md) govern additive v2
evidence and checked external responses: continuity, invalidation, age and
original broken-high relation on one exact pair. Existing v1 contracts remain.
No new calculation/confirmation/eligibility policy or signal-phase completion.
This is a pre-delivery checkpoint; live Issue264 owns exact reviews, hosted/
installed gates, normal merge/main/private publication and tracker closeout.

Sprint40 is live-verified complete through PR263, main
`f311eb021b2e76fc97f80d8865d89a0f75fc4056`, reviewed tree
`626a074ed40f0f6e164b191b27ba80b22d1c4c1d`, quality37308263582,
admission37314206882 and private publication37314244191;
Issue262/privateProjectDone/milestone32closed0open. Earlier checkpoints remain
historical; original full receipts are retained.

## Sprint 40 — original broken-high relation, October 5, 2026

[Sprint40](sprints/sprint-40.md), [Issue262](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/262)
and [Plan54](plans/54-candidate-broken-level-relation.md) govern one descriptive
ABOVE/AT/BELOW relation of the latest later completed close to the original
unchanged causally broken high. Complete typed admission precedes prices;
missing/revised/window/replay states remain independent. This is a pre-delivery
checkpoint; the live Issue owns exact reviews, full hosted/installed gates,
normal merge/main admission/private publication and tracker closeout.
No confirmation/eligibility/invalidation policy or overall signal-phase completion.

Sprint39 is live-verified complete: PR261 merged exact main
`5f2eacc2f448c3d3ff5df017ee787a6099e8c075`, reviewed tree
`ef721bd7ba0f944a424b578d3e903f10d9ba31ad`; quality37289207925,
admission37295785690 and private publication37295812875 succeeded;
Issue260/ProjectDone/milestone31closed zeroopen. Earlier records remain history.

## Sprint 39 — checked external interpretation, October 5, 2026

[Sprint39](sprints/sprint-39.md), [Issue260](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/260)
and [Plan53](plans/53-external-setup-interpretation-contract.md) govern one closed
caller response checked against the exact regenerated Plan52 pair. All three
statuses, component identities and descriptive age remain intact; false claims
are terminal. Caller explanation/authorship and market eligibility remain
unassessed. Research-only and caller no-trade are postures, not tool recommendations.
This is the pre-delivery checkpoint; live Issue260 owns exact independent review,
full hosted acceptance, normal merge/main admission/private publication and
tracker closeout. All eight Plan47 obligations and Future exclusions remain.

Sprint38 is live-verified closed: PR259 merged main
`e585f7951abed166a3dbefefe934c3fa6a0e29d8`, reviewed tree
`8c2d1efc37346d511243528d858612acbc521ff1`; admission37283379343 and private
publication37283403489 succeeded; Issue258/ProjectDone/milestone30closed zeroopen.
Its earlier checkpoints remain historical and are not reopened.

## Sprint 38 — coherent candidate evidence, October 5, 2026

[Sprint38](sprints/sprint-38.md), [Issue258](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/258)
and [Plan52](plans/52-coherent-candidate-evidence.md) govern one same-pair
handoff of delivered continuity, invalidation and age facts to an external AI.
Exactly two service calls supply the pair; component identities/rows must agree.
No aggregate active/eligible/tradable verdict or new analytical calculation.
This is the pre-delivery implementation checkpoint; the live Issue owns complete
review, hosted acceptance, normal merge, exact main admission, private publication
and tracker closeout. All eight Plan47 obligations and Future exclusions remain.

Sprint37 is live-verified closed: PR257 merged main
`3c79333f6073017e4d27eadb39bc553369f5d793`, reviewed tree
`5c3e06e3435a9427226979a1a628136a98246881`; admission37273286788 and private
publication37273319244 succeeded; Issue256/ProjectDone/milestone29closed zeroopen.
Its earlier checkpoints remain historical and are not reopened.


## Sprint 37 — candidate completed-session age, October 5, 2026

[Sprint37](sprints/sprint-37.md), [Issue256](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/256)
and [Plan51](plans/51-candidate-completed-session-age.md) govern one descriptive
count of admitted completed sessions after an unchanged original upward BOS.
The event session is excluded; same-session refresh/replay0 and all inconclusive
outcomes stay explicit. Schedule evidence revisions remain visible; incompatible
ordered overlap withholds the count. No expiry threshold or active status.
This is the pre-delivery implementation checkpoint; the live Issue owns exact
review, hosted acceptance, normal merge, publication and tracker closeout.
All eight Plan47 obligations remain distinct; no signal-phase completion.
Future issues, persistence/providers/catalogues, broker and money expansion stay
excluded. Owner direction authorizes the gated full normal delivery lifecycle.

Sprint36 is live-verified complete: PR255 merged as
`f405bbdb3b2e0b003905415098ed3141413e6dd5`, reviewed tree
`deda2a00d9903dd07c5b281c63eabba82890e9b6`; main admission37265623553 and
private publication/fresh pulls37265639697 succeeded; Issue254 and milestone28
closed, zero open issues, private Delivery Project Done. Earlier committed
checkpoint prose remains historical and is not reopened.


## Sprint 36 — evidence-based candidate invalidation, October 5, 2026

[Sprint36](sprints/sprint-36.md), [Issue254](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/254)
and [Plan50](plans/50-evidence-based-candidate-invalidation.md) govern one
later close-confirmed DOWN CHOCH at the original pre-BOS confirmed HL. Only that
anchored contradiction invalidates the fixed upward continuation premise.
Missing/revised/window evidence stays distinct; absence never proves validity.
Implementation is under autonomous Goal execution through required independent
reviews, hosted gates, normal merge, private publication and tracker closeout.
All eight Plan47 outcomes remain; no signal-phase completion is claimed.
Future issues and expiry/persistence/provider/broker/money expansion are excluded.

Sprint35 is live-verified closed: PR253 merged `9da48feb94e172223582503070a9cc4865d68181`,
main admission37259816680 and private publication/pull37259834123 passed;
Issue252/milestone27 closed, Project Done. Older checkpoint prose below is
superseded by this verified closeout and preserves its historical state.


## Sprint 35 — candidate event continuity, October 3, 2026

[Sprint 35](sprints/sprint-35.md), [Issue #252](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/252)
and [Plan 49](plans/49-candidate-event-continuity.md) govern one prior-event
representation check across two admitted observations. An old upward BOS can
remain represented after the latest-bar screen reports NO_MATCH. This is factual
continuity, not validity, expiry, invalidation, eligibility or effectiveness.
All eight Plan 47 baseline outcomes remain visible; every Future issue is
excluded and signal/research precedes money/risk/capital/position expansion.

Sprint 34 is live-verified closed: PR #249 merged 90f6b182; Issue #248 closed,
Project Done, milestone 26 closed. Hosted CI migration PR #251 merged current
main 3ef1c304; main admission 37133286177 and private publication 37133300408
succeeded. #250 follow-ups remain separate. Sprint 35 implementation/review
and hosted acceptance are pending; no automatic merge/new release authority.

## Sprint 34 — candidate comparison, October 3, 2026

[Issue 248](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/248)
and [Plan 48](plans/48-candidate-observation-comparison.md) govern the owner's
selected bounded two-observation candidate comparison. Signal/research work
precedes risk/capital/money management/position sizing. All eight Plan 47 phase
outcomes remain visible; no Future issue supplies scope. Verification and reviews
are pending; this is not signal-phase completion.

Sprint 33 is live-verified closed through PR 247 merge
`9d30fa6083cbed95c1bd96866237dd01ee8c78dc`, successful main admission
37106938993/publication 37106959996, closed Issue 246/milestone 25 and Project Done.
Older checkpoints below preserve their historical state.

## Sprint 33 — Causal Setup Detection, October 3, 2026

[Issue 246](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/246)
and [Plan 47](plans/47-causal-setup-detection.md) freeze one research-candidate
path by projecting existing latest-session upward BOS facts. This section records the implementation checkpoint; the linked Issue and
PR own current review, verification, merge and closeout evidence.
Plan 47 retains the finite signal-phase checklist and ordered gaps. The latest
owner direction excludes every issue marked Future from sprint selection and
indirect scope reuse, superseding older scheduling references below.

Sprint 32 is verified closed through PR 245, merge
`08501889ef7aacab93ac58409209fbe46dfaed10`, successful main admission
37029767889, closed Issue 244/milestone 24 and Project Done. Older checkpoints
below retain their original pre-merge state as history.

## Sprint 32 — frozen scope, October 2, 2026

[Sprint32 / #244](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/244),
milestone24, is implementing [Plan46](plans/46-loss-scenario-assumed-exit.md):
standalone calculatorV3 compares planned-stop loss with loss at one explicitly
assumed worse exit, using the same caller-supplied aggregate costs. This answers
a separate question deferred by Plan45. V1/V2 and researchV6 remain intact;
no V7, fee schedule, sizing, eligibility, provider or execution forecast is added.
Implementation/review/verification are pending; merge/release require separate
owner approval. Older future issues remain Todo without sprint assignment.

## Sprint 31 — verified closeout, October 2, 2026

Issue242 is closed/completed, Project Done and milestone23 closed.
[PR243](https://github.com/krunaldodiya/SwingTradingAIAssistant/pull/243) merged as
`27a21094187a9f1e8ad987468cdb2cc020cd00c6`, reviewed tree
`9191428f3555a9fc9b26f0332f7ae3c83b5b9834`. Full CI36995174740 passed6201 tests
at87.52% branch coverage; main admission37002709158 and existing automatic
private OCI publication37002745720 passed. Live Issue/PR own detailed evidence.
The dated planning checkpoints below remain historical snapshots.

## Sprint 31 — planning complete, October 2, 2026

[Sprint 31 / #242](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/242)
adds one explicit aggregate cost assumption to the hypothetical loss calculator
under [Plan 45](plans/45-loss-scenario-assumed-costs.md). Opt-in V2 answers the
bounded loss-including-assumed-costs question through the existing CLI/SDK.
Implementation and verification are pending. Costs remain unverified assumptions;
fee schedules, slippage, eligibility, signals and V7 integration are deferred.

Sprint30 is closed: #240 Project Done, milestone22 closed, PR241 merged as
`07704641aff54f8b0d56cfa99d0f882dd93422ad`. This live October2 checkpoint supersedes
the earlier local-only lifecycle wording below without rewriting its history.
Sprint31 merge/release authority remains separate.

## Sprint 30 — local implementation, October 2, 2026

[Sprint 30 / #240](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/240)
adds one caller-supplied hypothetical loss scenario to opt-in V6 agent research
under [Plan 44](plans/44-agent-loss-scenario-context.md). Existing calculations,
research readiness and source boundaries remain authoritative. Implementation,
independent review and required gates are separate; no release is authorized.

Current main was verified as `ade1ea4989a922e013c00f1d67c67878878482de`:
Sprint 29 #237/PR238, CI filter #232/PR233 and reconciliation #234/PR239 are
complete. This supersedes earlier pending lifecycle wording below while
preserving those dated checkpoints. Hindsight import, installation, backup
cleanup and key changes remain outside Sprint 30.


## Sprint 29 — accepted October 1, 2026

[Sprint 29 / #237](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/237)
delivers the bounded caller-assumed single-stock loss scenario in
[Plan 43](plans/43-single-stock-loss-scenario.md): supplied entry, stop and
whole-share quantity produce exact gross amounts with explicit excluded costs
and unassessed risk eligibility. This is hypothetical arithmetic, not a market
evidence admission, stop recommendation or maximum-loss guarantee. The owner
authorized implementation and PR/Issue/sprint closure after required gates.
Implementation and review are pending at this planning checkpoint; live #237
owns subsequent lifecycle and exact delivery evidence.

Sprint 28 is closed: #235 is Project Done, milestone 20 closed, and PR #236
merged as `67fe9b70ffa5058f38290817703097eaa941a8ad`, preserving reviewed tree
`64a39197cfbc06fa14bc829d031d9c049815c49c`. Main admission run 36704617592
passed. This supersedes older active-Sprint-28 wording below. Screening #211
is already delivered; a new screen is not a prerequisite. Full risk policy,
provider adoption, public release, and separate #232/PR #233 and #234 remain
outside Sprint 29.


## Sprint 28 — accepted September 30, 2026

The owner accepted [#235](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/235):
integrate delivered Volume and explicit-reference Relative Strength into the
agent research report under [Plan 42](plans/42-agent-volume-relative-strength-context.md).
Opt-in V5 reuses the retained producers, preserves V1–V4 and shows independent
source/date/identity and missing-context states. No strategy, signal, risk rule,
new provider acquisition or historical effectiveness claim is approved. Sprint 28
is In Progress in milestone 20; implementation, reviews and final gates are pending.

Live state checked September 30: Sprint 27 issue #230 and milestone 19 are closed,
Project Done; PR #231 merged at `ff872671d2ce52dd41bd45a6eef73d7f4133b7ea`.
PR #233 remains open and its documentation/CI changes are not active on main.
This checkpoint supersedes older active-Sprint-27 wording without rewriting its
original planning evidence. Memory reconciliation remains separately governed by #234.

## Sprint 27 — accepted September 30, 2026

The owner accepted [#230](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/230):
one retained-only stock-versus-reference-stock Relative Strength fact under
[Plan 41](plans/41-stock-reference-relative-strength.md). The question is whether
each requested stock gained more or lost less than one explicit reference stock
over the same 20 completed daily intervals. The first slice uses comparable
retained Upstox RAW evidence, exact price-change differences and explicit missing
evidence. It excludes official indexes, rankings, signals, new sources/captures,
and agent-dossier or Volume integration. Sprint 27 is complete. [PR #231](https://github.com/krunaldodiya/SwingTradingAIAssistant/pull/231)
is merged; issue #230 and milestone 19 are closed, and the Delivery Project item
is Done. Both independent reviews passed on candidate `3d5f2e6`; the full
self-hosted gate passed 5,826 tests with 87.42% coverage, plus build, installed-wheel
and Linux/Podman distribution checks. Main `ff872671d2ce52dd41bd45a6eef73d7f4133b7ea`
preserves the exact reviewed tree and passed
[admission run 36668719053](https://github.com/krunaldodiya/SwingTradingAIAssistant/actions/runs/36668719053).
This closes the retained-only CLI/SDK slice, without expanding its non-goals.

Sprint 26 / [#226](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/226)
and its CI prerequisite [#228](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/228)
are closed, Project Done, and milestone 18 is closed. PRs #227 and #229 are merged;
main `92cf3d029db69bb297c92c087486c04f68759389` passed admission run36445272816.
Sprint 25 is also closed. This live-tracker reconciliation supersedes earlier
active/pending lifecycle wording below and in frozen implementation checkpoints;
those dated records retain their original evidence and do not approve new scope.


## September 22 planning decision

Parent #172 and all five slices are closed. The next product priority is a
single-stock, evidence-backed research experience through an external AI,
followed by watchlist comparison and only demonstrably needed capabilities.
See the [accepted planning decision and Linux handoff](notes/2026-09-22-next-sprint-and-linux-handoff.md)
for scope, sequencing and the six future issues' intended sprint homes.
This dated checkpoint supersedes older immediate-priority/status wording below;
it does not remove accepted capabilities or authorize implementation. Dates,
sprint numbers and GitHub milestone assignments remain unset.

The owner accepted a [one-completed-session provider-lag fallback for swing
research](notes/2026-09-23-swing-completed-session-fallback.md) on September 23.
Its 21-session window and displayed end date are specified there; implementation
is tracked in [Sprint 23 issue #215](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/215)
as an opt-in `research-run-current --contract-version v2` agent result. The
default `v1` contract still requires the latest officially completed session.

## Current delivery priority

The module outcomes below remain in scope; linked delivery records distinguish
completed behavior from unfinished work. Make the current/live/realtime path
usable first without making independent facts wait for unrelated historical
storage or backtest qualification. Nothing in the accepted roadmap is removed.

The current ordered implementation programme is
[#172](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/172):
the single-stock command (#186), integrated independent results (#187),
independent price context (#188) and bounded refresh (#189) are delivered through
merged PRs #191, #196, #197 and #200. Measured acquisition efficiency (#190) is
the remaining ordered slice. These are working slices, not a new
analytical catalogue. Reuse #183/#184's delivered capture and member isolation.
Historical fixed-cohort storage, validation and stronger claim-specific gates
remain intact; current knowledge is never projected backward.

[Upcoming Sprints Overview](upcoming_sprints_overview.md) maps the remaining
dependencies. A feature's declared requirements, not a universal all-module
chain, govern its admission. Preserve release gates, `NO_TRADE` and exclusions.

## Listed-equity feature boundary and Nifty 100 focus

[Issue #130](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/130)
sets the owner-approved direction. Reusable feature cores consume an explicit
bounded list of canonical listed-equity instruments independently of index
membership. Point-in-time membership, discovery, and universe selection are a
separate policy layer. Product research, source qualification, validation, and
default workflows prioritize the point-in-time Nifty 50 plus Nifty Next 50.

Canonical identity is ISIN and exchange with effective symbol history and
versioned provider mappings. Each feature declares its data-capability profile
and fails with typed unsupported or insufficient evidence when identity,
mapping, schedule, price basis, freshness, corporate-action, sector, news, or
event evidence required by that feature is absent. An explicitly supplied
supported stock outside the Nifty 100 may use the same capability when all of
its required identity and evidence exist, but it is not the primary roadmap or
qualification focus.

Existing `Nifty50*` names, exact-50 contracts, and historical sprint evidence
remain truthful V1 records. They are not described as already generic.
[Plan 23](plans/23-instrument-agnostic-feature-boundary-and-coupling-audit.md)
owns separate future incremental migrations; there is no big-bang refactor,
reinterpretation of historical exact-50 V1 evidence, or reopening of completed
Issues #125/#127/#132.

Sprint 11 / [Issue #116](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/116)
is closed/completed. Its publication dependencies merged first:

1. [Issue #125](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/125)
   and the standalone provider-neutral Upstox-first screen in
   [Plan 21](plans/21-current-supplied-cohort-corporate-action-screen-contract.md)
   merged through [PR #128](https://github.com/krunaldodiya/SwingTradingAIAssistant/pull/128)
   as `cdb9ab1c2796356a3e9f604bdd5aeb404cf7519b`;
2. [Issue #127](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/127)
   and its adjusted-daily MVP merged through
   [PR #129](https://github.com/krunaldodiya/SwingTradingAIAssistant/pull/129)
   as `c530ae3d6dc43714a71c1f874fe81ecb6b4944c6`; and
3. [Issue #132](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/132)
   and its canonical explicit-stock adjusted-close input merged through
   [PR #133](https://github.com/krunaldodiya/SwingTradingAIAssistant/pull/133)
   as `847dfbdf7b6114cb736e00abf9126c995d30e828`.

[PR #124](https://github.com/krunaldodiya/SwingTradingAIAssistant/pull/124)
then delivered Market Regime V2 comparability and merged exact reviewed head
`d56120fb5966dffea32207b59f1edf0673b2e51b` as merge commit
`f03edf3690e34e25a57b58a15450129e3bf9a5e9`. Local evidence was 296 focused
tests, 2,867 full tests, 91.03% coverage, Ruff format/check, Pyright, Vulture
80, build, and sealed no-network and live current-prospective smokes. Hosted
Quality/build and GitGuardian passed.

Sprint 12 / [Issue #117](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/117)
is **closed/completed** under
[Plan 24](plans/24-current-supplied-cohort-sector-analysis-contract.md).
[PR #135](https://github.com/krunaldodiya/SwingTradingAIAssistant/pull/135)
merged exact reviewed head `b8c416709ebae82879c5dceae603b141b0dd1fa8`
as merge commit `4dfa8ecd1854aec4b4b2181cf2d0310072f65b49`.
Independent exact-revision quality review returned **APPROVE** and security
review returned **PASS**. Local gates passed 2,991 tests at 90.82% coverage,
Ruff format/check, Pyright, Vulture 80, and build; hosted Quality/build and
GitGuardian passed. Issue #117 is closed and its Project item is **Done**.

The slice delivers current exact supplied-cohort Industry classification and
aggregate Industry Participation. `Industry` is the literal source field, not
an official `Sector` claim or Industry-to-Sector mapping. Historical
classification, supplied-cohort index membership, live participation,
effectiveness, recommendation, order placement, and raw/member publication
remain explicit nonclaims or deferrals. The official parser smoke admitted the
exact current 100-row, 6,610-byte artifact with SHA-256
`5d9a01187c02ace7837f1e2c9fb636458cf33bae6d39c6a7d815acc06e93ab85`;
it is parser provenance only.

The closeout records the working-feature-first MVP correction and its handbook
revision `93210ed3c28df90fdb971f6b8fd7c96ce71cd240`: separate the first
working slice from later improvements and stop before unplanned scope expansion.
Sprint 13 / [Issue #118](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/118)
is **closed/completed** under
[Plan 25](plans/25-current-supplied-cohort-event-notice-contract.md).
[PR #137](https://github.com/krunaldodiya/SwingTradingAIAssistant/pull/137)
merged independently reviewed head `2b65aa46f3f67552bf600675c6f1a5c09d363e12`
as merge commit `75ca9c3d3302f6d0a46ac772099c7b4d65e041c3`.
Independent functional review returned **APPROVE** and security review returned
**PASS**. Exact committed local gates passed Ruff format/check, Pyright 0/0,
Vulture 80, `uv build`, `git diff --check`, and 3,038 tests at 90.68%
coverage; hosted Quality/build and GitGuardian passed on the reviewed head.
Issue #118 is closed, its Delivery Project item is **Done**, and it is the
Sprint 13 milestone.

The delivered first slice admits one operator-acquired, unfiltered official NSE
Equity `1D` corporate-announcement CSV for attributed owner-private
personal/noncommercial local use. The 2026-08-26 owner amendment additionally
permits one bounded current official acquisition edge, legacy/current
publisher filenames, and exact UTF-8 bytes with or without BOM. Both preserve
exact cohort/provenance, typed failure, immutable archive-owned `known_at`, and
retain-before-return behavior, without polling, systematic history, attachment
fetch, redistribution, sentiment, recommendation, signal, or order. The
historical exact 8,016-byte, 20-row artifact SHA-256
is `a395f454dd39b3befd14ac2f1b3e0dce312c8ba0441098b80e596be172749210`;
production parse/project/real `StorageRootLease` archive-and-retry returned one
`GODREJCP` / `INE102D01028` notice and
`NO_MATCHING_NOTICE_IN_SNAPSHOT` for `TCS` / `INE467B01029`. This is
parser/projection/retention evidence only, not source completeness, live
participation, historical coverage, commercial permission, publisher correction
lineage, recommendation quality, or effectiveness.

Plan-25 event archives remain prospective and unavailable event history remains
explicit. Polling/systematic history, general news, other
providers/types/surfaces, semantic correction graphs, external attestation,
licensed history, and sentiment/ranking remain deferred.

Sprint 14 / [Issue #119](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/119)
is **DELIVERED/CLOSED — PR #140 MERGED; ISSUE #119 CLOSED/COMPLETED; DELIVERY PROJECT ITEM DONE; SPRINT 14 MILESTONE; EXACT REVIEWED HEAD APPROVED/PASSED; ALL REQUIRED CURRENT SMOKES, 852 FOCUSED, 3,400 FULL AT 89.53% COVERAGE, ALL EXACT-CURRENT LOCAL GATES, HOSTED QUALITY/BUILD, AND GITGUARDIAN PASSED** under
[Plan 27](plans/27-current-same-pass-market-regime-contract.md). The owner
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

Current/live Market Regime availability will not depend on prior tool runs. For
one bounded cutoff, the successor resolves the latest 21 completed official
sessions and admits exact approved retained/provider raw bars available now,
retaining the complete grid with truthful current `known_at` and
`CURRENT_SAME_PASS_ONLY`. Equal current inputs produce the same packet after
0/1/7/30 inactive days. Missing prospective envelopes is not a failure and
current acquisition does not backfill historical availability.

During market hours S20 is the prior completed official session; after the
official close it may be today. Optional `PARTIAL_CURRENT_SESSION` price/volume
is provisional and cannot enter completed facts, Market Regime, Industry
direction, historical claims, signals, recommendations, or orders. Only genuine
current capability/evidence failures block the result.

Plan-20 V1/V2 remain frozen/delivered. Plan-26 packet `@v1` is unpublished WIP
superseded before delivery by Packet V2, will not ship, and has no alias. Its
101 focused-test result remains historical WIP/repair evidence only.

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

Plan 21 remains a nonexhaustive provider screen, not authoritative no-break
proof or an adjustment engine. Plan-22 adjusted close remains separate from
Upstox raw OHLCV and does not make yfinance strict point-in-time authority.

## Provider and price-basis overlay

### BharatStock migration direction

**2026-09-10 owner decision — delivered on 2026-09-11 through PR #185.**
[Issue #184](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/184)
owns replacement of every active yfinance daily-acquisition path with the
direct BharatStock API. Use one authorized paid account, no Next.js service,
and no Yahoo/BharatStock missing-row fallback. Upstox's separate raw/current
OHLCV and Plan-21 screen remain unchanged.

Merge `65bec9e6e8256f047a253a76d165e3b51a438692` contains the exact reviewed
source-preserving candidate `b145fa0afc60885aa28211a1648e358dd92eaf80`.
Both #183 and #184 are closed/completed; the
[final delivery receipt](https://github.com/krunaldodiya/SwingTradingAIAssistant/pull/185#issuecomment-5630747666)
records current independent reviews and local, installed-artifact and hosted
evidence. The observations and superseded candidates below retain their original
dates and limits. They do not claim that the separate September 10 source
collection has completed production revision admission.

The owner-authorized direct API check covered the exact 100 canonical members
and nine-session August 27–September 8 window from the failed capture request.
All 100 identities and 900 rows passed the scoped identity, session-grid,
numeric, volume, OHLC-order and close-times-factor checks. The two observations
occurred on September 10: 23 stocks first, then 77 after the reported paid
upgrade. They are not an atomic snapshot, historical availability proof,
independent exchange-price verification, or production capture acceptance.
All returned factors were `1`; corporate-action adjustment methodology and
the supplementary datasets remain unqualified. The aggregate evidence digest
is `829e534bf0fe3db97c101694078c6836a73ede04d7dc0a679252b76760da6a21`;
private row details and credentials are not published here.

The planned single-account operating budget is 2,000 requests/day. One
identity lookup plus one history page per stock required 200 successful
requests across the two batches; pages, other endpoints and attempts add to
that count. This is a capacity forecast, not a remaining-quota observation or
confirmation that the previously reported 10,000/day subscription was changed.

The governed cutover covered these successor and preservation responsibilities:

| Surface | Required successor or preservation |
| --- | --- |
| Generic `equity_data_downloader` API/CLI | New provider/request/schema identity and namespace; not automatic capture-evidence admission. |
| Plans 22 and 27, Industry and Packet consumers | Versioned adjusted-close, mapping and sealed-handoff migration; no downstream provider calls. |
| Plans 30 and 33 | Qualified price/volume basis, bounded direct acquisition, immutable revisions, exact reuse and truthful coverage. |
| Packaging and runtime identities | Remove retired active Yahoo adapters/imports/loaders/dependency bindings only after every caller migrates. |
| Historical evidence | Preserve original Yahoo labels, hashes, known-at times and supported readers; never rewrite old data as BharatStock. |
| Documentation, skills, tracker and memory | Update active instructions with the exact delivered revision/date; supersede rather than rewrite historical decisions or conversations. |

The owner withdrew the project-owned pre-implementation scheduling dependency
on the old #156 follow-up for this bounded work in
[the September 10 correction](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/184#issuecomment-5614112378).
The old review remains **INVALID / NO VERDICT**; Support was stopped without
sending a message. No refused review is retried or relabelled as passed.
Reversible implementation and ordinary correctness checks proceed; missing
independent review and protected release controls are not waived. The scoped
data check still does not establish provider adjustment/correction methodology,
permitted redistribution, historical availability, or production capture.

[Issue #183](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/183)
was separately verified and closed through PR #185: provider replacement alone
would not prove that 99 valid stocks retain usable independent research when
one stock lacks required evidence. Its delivered public-consumer,
aggregate-coverage and recovery behavior is reused by #172. A missing member
must never be silently omitted or a partial list represented as complete.

### BharatStock price and volume qualification hold

**2026-09-10 historical finding — the extra-factor profile failed qualification.**
After the initial unit-factor check, 20 bounded direct-provider requests
covered 1,442 distinct instrument/session rows, including 953 non-unit rows.
A real 1,410-row history traversed two price pages. The 691 overlapping row
observations agreed, but no actual provider correction was observed; this is
not correction qualification, an atomic snapshot, or historical availability
proof.

Ten official NSE boundary rows were independently reconciled across bonus,
combined split/bonus, rights and dividend cases. At the three split/bonus
boundaries, reported OHLC was already scaled relative to exchange-raw prices
and reported volume inversely scaled. Applying the additional declared factor
introduced artificial roughly twofold or fivefold adjusted-price jumps.
The rights case also contained pre-event price/volume scaling despite a
declared factor of one; the dividend control matched the exchange-raw rows.
Passing `adjusted_close == close * adjustment_factor` therefore does not
establish the claimed economic basis, and unchanged provider volume is not
proof of exchange-unadjusted volume.

The owner-private assessment digest is
`03fbbbd87e56b50593e069eab71187d3c980f76b5d1e83d062c3ea2d41c65ed1`.
Raw/member observations, credentials and private paths are not published.
This finding led to a hold requiring provider field/basis clarification or
correction and an independently reconciled profile before dependent activation.
The owner subsequently selected the explicit as-provided operating assumption
below instead of waiting for that clarification. This does not turn the earlier
qualification or exact-candidate review failures into passes, establish that
unchanged provider OHLCV is wrong, or authorize relabelling old evidence.

The September 10 governed capture at 17:14:51 IST retained 100
`EMPTY_HISTORY` outcomes and zero prices. That immutable negative revision
remains unchanged. Neither historical-window qualification nor later source
availability retroactively makes that earlier capture successful.

### Accepted as-provided OHLCV decision and member isolation

**2026-09-10 — ACCEPTED owner direction; source-preserving successor delivered through PR #185.**
The repository owner prioritized finishing the existing BharatStock daily-OHLCV
replacement for owner-private current research, assuming for now that the
provider supplies correctly adjusted OHLCV. The owner explicitly chose not to
wait for further methodology clarification and to revisit the interpretation
if later concrete evidence shows it is incorrect. This is an accepted working
assumption, not independent verification of the provider's adjustment method.

The original processing contract is retained here as history. Its optional-mode
clauses are superseded by the later owner-approved retirement below:

- Default `apply_adjustment=False`: use the supplied `open`, `high`, `low`,
  `close` and `volume` unchanged. Do not silently substitute `adjusted_close`
  for `close` while leaving open/high/low on another basis.
- Explicit `apply_adjustment=True`: apply the reported factor once to the
  original supplied OHLC. Never multiply already-processed output again.
  Enabling this mode does not establish that the reported factor is correct.
- Preserve the original adjustment fields separately from processed prices.
  The API has one `volume` field, not a separate adjusted-volume field; this
  price option does not perform volume adjustment or certify exchange-raw units.
- Bind the processing mode to request/dataset identities and consumer metadata.
  Changing mode produces a distinct result; existing immutable evidence keeps
  its original values, labels, timestamps and interpretation.
- Keep identity, session/date, required-value, storage, shared-failure and
  provenance checks. The accepted assumption does not permit fabricated values,
  source fallback, raw/adjusted mixing or false historical-availability claims.

This decision supersedes waiting for clarification as an implementation
prerequisite for the new as-provided mode. It does not approve the old
extra-factor transformation or erase its retained comparison evidence.
Revisit the selected mode when an actual discrepancy, authoritative field
definition or provider correction invalidates the working assumption; document
the correction and reprocess affected results under a new identity rather than
silently changing earlier results. No new API calls, recurring schedule,
mailbox checks or support outreach are authorized by this decision.

The original Yahoo-era
[Issue #183](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/183)
goal remains mandatory: for 100 requested stocks with sufficient evidence for
97 and insufficient evidence for 3, expose usable independent research for
the 97 plus explicit outcomes/reasons for the 3, with exact 97/100 coverage.
Apply sufficiency per feature; do not erase an independently supported fact
because another calculation lacks history. Withhold only conclusions whose
actual prerequisites are missing, and preserve whole-list aggregate
denominators and coverage limits. A successful 100-stock download alone does
not prove this end-to-end behavior.

The source assumption is not a security verdict, review waiver or completed
merge. Required independent review and protected release controls remain;
issue closure must describe actual delivered behavior. The separate historical
qualification status remains truthful rather than being changed to “passed”.

Candidate `71285807c12b91300b52d5d29ee30aeb5dd61ca3` implemented that original
two-mode contract. It passed 4,511 nonprivate tests at 87.48% coverage, static
checks and clean installed-wheel checks, including the 97/100 independent-fact
case, exact source-decimal retention, credential-free CLI reuse, the original
26-row Yahoo dataset and the retained 100-member negative BharatStock V2
revision. Separate functional/domain reviewers approved those exact bytes.
Hosted quality/build and GitGuardian subsequently passed in
[PR #185](https://github.com/krunaldodiya/SwingTradingAIAssistant/pull/185).
These results describe the pre-retirement candidate, not approval of later
changed bytes or the vendor's newly reported correction.

The earlier unrestricted run recorded 4,509 passes and five failures. One
packet-test mode argument was corrected; four historical checks still require
the absent owner-private `~/SwingTradingAIAssistantData/catalog.duckdb`.
No full-private-suite pass is claimed. That pre-retirement candidate had no
independent security/privacy/provenance approval. The recorded #156 refusal
remains historical `INVALID / NO VERDICT`; it is not retried or bypassed.
Current-candidate reviews are recorded separately in PR #185, not treated as
resumption or completion of that stopped request.

#### Provider reply and accepted optional-mode retirement

The owner supplied a
[BharatStock support reply](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/184#issuecomment-5623631255)
reporting a deployed query-time correction to double-counted
`adjustment_factor` and `adjusted_close`. The vendor says OHLCV was unchanged,
historical prices/volume may already use a restated share basis, and recent
bhavcopy rows are as-traded. It recommends using OHLC directly, not applying
the factor to OHLC or volume, and treating `adjusted_close` separately. It
reports no per-row revision indicator. These are provider statements, not a
post-deployment check performed by this project. The general adjusted-history
description and the stated RELIANCE raw event discontinuity do not establish
uniformly comparable historical full OHLC.

The owner then explicitly
[accepted retiring the option](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/184#issuecomment-5623802210).
Current acquisition and research preserve supplied OHLCV, with no
`apply_adjustment` parameter or `--apply-adjustment` flag and no silent
substitution of `adjusted_close`. Original adjustment fields remain separate.
The optional-mode clauses above are superseded; they do not remain a current
configuration choice. Strict historical readers retain only the arithmetic and
labels required to reproduce their original immutable versions.

The retirement changes current schemas/identities and requires fresh applicable
verification and exact-candidate review. Earlier responses are not updated,
backdated or relabelled after a query-time provider correction. No new provider
request, mailbox access, email, capture admission or release is authorized by
this decision. The source collection for September 10 remains distinct from
unfinished production revision admission and research consumption.

### September 10 source preservation and evening check guidance

**2026-09-10 — source preservation complete; qualified admission still held.**
The separate 19:02 IST observation also returned no September 10 rows.
After the owner reported a publication email, the authorized replacement
observation ran at **19:46:24–19:49:04 IST** and retained all 100 exact-day
history rows plus 100 matching latest-price snapshots. There were no missing,
late or unattempted members. The
[published observation receipt](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/184#issuecomment-5620351912)
records the verified scope, accounting and immutable evidence digest:
`cd9f2d62eb493aadb584f26b14dbbea3d9a5e9ece504f4ebf496dca416512e6f`.

This resolves missing September 10 source data, not the price/volume basis
defect above. The retained observations are unqualified source evidence, not
a Plan-30/33 production revision or approved adjusted research input. Earlier
negative evidence remains intact; no provider first-publication time is inferred.
The waiting 20:00 IST one-shot was cancelled before acquisition and replaced,
not duplicated. No further acquisition remains scheduled or authorized.

**Accepted operational guidance — repository owner, 2026-09-10:** around
**20:00 IST on trading days** is a practical time to check that day's data,
not a guaranteed publication deadline. This follows the observed availability
above and the provider reply supplied by the owner: publication follows
exchange end-of-day reporting, without a promised fixed hour. Verify each
returned record's trading date against the requested session; “latest” alone
does not establish current-day availability. Missing current-day rows remain
explicitly unavailable rather than being replaced with older prices.

This is guidance, not an implemented recurring schedule, a new capture cutoff,
or permission for automatic polling/retries. Any later acquisition requires
its own authorized bounds and truthful observation times. The qualification,
independent-review and protected-release gates remain unchanged.

### Versioned provider behavior

The current source path uses direct `bharatstock-api@v1` acquisition.
It preserves supplied OHLC with `BHARATSTOCK_SOURCE_REPORTED_OHLC` and never
applies the reported factor to current OHLC or volume. Separate adjustment
fields remain evidence, not an instruction to transform the original bars.
Volume is unchanged and labelled `SOURCE_REPORTED`. The owner-retired optional
mode is not a current API or CLI feature. The provider's reported correction
does not independently verify every historical price/volume basis.
No dividend/rights-adjusted total-return or as-published point-in-time
equivalence is claimed. Acquisition uses one account,
at most 2,000 HTTP attempts per client run, at most 40 price pages per member,
no automatic retries, and a sticky stop for shared failures. This per-run
bound does not claim knowledge of the account's remaining daily quota.

Historical Yahoo records and their supported readers retain original provider
and adjustment labels. No executable Yahoo acquisition, cache initialization,
or fallback is retained by the new path. Upstox remains the separate provider
for raw/current OHLCV and the Plan-21 corporate-action screen. Angel One and
supplementary financial/ownership/disclosure datasets remain separately scoped.
Every admitted fact must bind provider,
price basis, source/schema/policy identity, timestamps, and retained
receipt/object identity. No generic silent fallback is permitted.

Existing Upstox raw OHLCV remains separate. A BharatStock or historical Yahoo
adjusted value must never populate an Upstox raw candle. Market Structure uses
one complete raw-OHLC basis or one complete adjusted-OHLC basis, never a mix;
shared deterministic mathematics does not change the evidence's basis.
Historical/backtest studies use only evidence available by the declared cutoff;
unavailable features are explicitly omitted/not applied, never later-backfilled,
and do not block unrelated research whose declared profile does not require
them.

Current/live-first is sequencing only, never scope removal. Sprint 15 /
[Issue #120](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/120)
owns the source-backed fixed-cohort historical daily OHLCV store. Its accepted
first-working slice is [Plan 28](plans/28-fixed-cohort-historical-ohlcv-revision-store-contract.md):
one closed `UPSTOX_RAW` retained-source profile, daily raw OHLCV derived from
verified retained one-minute Upstox partitions, immutable revisions, and exact
`INITIAL`/`APPEND`/`CORRECTION` lineage. It makes no adjustment, corporate-action
continuity, cross-session comparability, provider-download, or inferred
historical-index-membership claim.

### Swing-research timeframe acquisition and retention policy

For the default five-to-ten-session swing horizon, validated daily OHLCV is the
full-history research dataset. Daily evidence is sufficient for end-of-day
Market Regime, Industry Participation, Market Structure, and strategies whose
decision is made after a completed session and whose execution rule uses a
later explicitly available price. Realistic evaluation still requires gaps,
costs, slippage, liquidity, corporate actions, and conservative handling when a
daily bar cannot establish the order of two intraday events.

Lower-timeframe retention is capability-driven rather than universal:

- retain validated daily OHLCV for the full declared cohort and research range;
- acquire or retain 15-minute evidence only for bounded execution-sensitive
  studies, such as resolving same-session stop/target ordering or explicitly
  timed entries and exits;
- acquire or retain one-minute evidence only for bounded recent windows,
  shortlisted entry/exit sessions, current-session monitoring, source-quality
  audits, or separately accepted execution/slippage research; and
- do not treat a one-minute backtest as tick-accurate execution evidence:
  minute candles do not prove within-minute price order, queue position,
  available quantity, or bid/ask fills.

Existing verified retained Upstox one-minute partitions remain valid source
evidence and are not destructively removed or reinterpreted. Plan 28 and the
current/live Market Structure slice may continue deriving complete raw daily
bars from those partitions. Changing future downloader cadence, retention
windows, compaction, or archive policy is a separate bounded optimization: it
must compare acquisition time, stored bytes, daily aggregate equivalence,
auditability, and observable backtest differences before replacing the current
source path. Hourly, five-minute, or other intervals are adopted only when an
accepted study declares why daily or 15-minute evidence is insufficient.

Sprint 16 /
[Issue #122](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/122)
owns capability-aware validation over the supplied cohort and immutable evidence
revisions under
[Plan 29](plans/29-capability-aware-historical-validation-gate-contract.md),
the required availability-ledger checks for each declared study profile, and the
pre-Market-Structure gate. It validates evidence proven available at the
applicable cutoff; it does not construct or acquire missing evidence.

Neither sprint automatically owns point-in-time membership, sector or
classification, news, event, or corporate-action snapshot construction.
Unavailable features remain explicit without fabrication, later backfill,
silent neutralization, or dropped dates. Look-ahead, survivorship, selection,
and data-snooping controls; development, walk-forward, out-of-sample, and
untouched-test separation; forward/paper validation; and realistic costs and
slippage remain required where applicable. Market Structure remains after the
Sprint 16 gate, preserving the locked architecture sequence.

The live tracker has advanced beyond that dependency statement. Sprint 15 /
#120 and Sprint 16 / #122 are closed/completed with Project status **Done**.
Sprint 17 / #147 retained all `4/4` predeclared completed-session captures,
passed unchanged Plan 29 for `OHLCV_ONLY`, and closed/completed through PR #166
with Project status **Done**. That historical result remains separate from
current/live delivery. Sprint 18 / #148 delivered current/live Market Structure through
[Plan 31](plans/31-current-supplied-cohort-market-structure-contract.md) and
merged PR #149; the Issue is closed/completed and its Project item is **Done**.

Sprint 19 / #152 delivered the bounded current supplied-cohort Price Action
first working slice under
[Plan 32](plans/32-current-supplied-cohort-price-action-contract.md).
[PR #153](https://github.com/krunaldodiya/SwingTradingAIAssistant/pull/153)
merged exact reviewed head `aaaade762b1b633cd67fd0ab7c5e8fec55deebac`
as `80efbec7b8af3fad125312ef919a18137840d3df`; the Issue is
closed/completed and its Project item is **Done**.

[Issue #154](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/154)
and [Plan 33](plans/33-efficient-continuous-nifty100-capture-contract.md)
own only the bounded source decision, complete nonpublishing benchmark, and
implementation contract for efficient current Nifty 50 plus Nifty Next 50
adjusted capture. The measured two-cohort, eight-worker acquisition completed
100/100 members over 21 sessions in 25.942 seconds on the fixed-cadence bounded
path. Issue #154 closed through merged PR #157 and its Delivery Project item is
**Done**. It changed no runtime, scheduler, store, provider profile, or
historical qualification.
[Issue #155](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/155)
delivered the reviewed Plan 30 runtime prerequisite. Sprint 17 / Issue #147
subsequently completed its `4/4` temporal captures, passed unchanged Plan 29,
and closed through PR #166. [Issue #156](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/156)
owns the separately bounded Plan 33 implementation.

Owner-prioritized [Issue #145](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/145)
implements the [cross-module internal-error policy](architecture-freeze-v1.md#internal-errors-and-operator-diagnostics):
unexpected implementation failures do not become asserted market-evidence
states, and operators receive bounded diagnostics. It adds no product module,
provider acquisition, or new evidence enum. Its exact review and release
evidence remain tracked in the Issue.

[Plan 34](plans/34-swing-research-feature-map.md) owns the necessary-only future
feature taxonomy. Delivered Market Structure and Price Action remain separate
from possible Volume, Relative Strength, and Liquidity/SMC facts. Named patterns,
levels, breakouts/retests, lines, channels, formations, zones, and SMC labels are
not promised backlog features. A possible fact advances only when a separate
owner-prioritized Issue proves a concrete unmet swing-research, analysis,
scanning, or screening need; establishes distinct practical value beyond
delivered facts; and accepts the smallest deterministic causal working slice.
Otherwise the default decision is not to build it.
Possible analytical facts are additive context by default, not hidden mandatory
filters. Safety and required-evidence failures remain fail-closed, but an
optional neutral, unsupported, or insufficient fact does not become `NO_TRADE`
without an accepted strategy contract. Every proposed hard filter must compare
its marginal benefit with candidate coverage, retained opportunities, no-trade
frequency, and out-of-sample behavior; 100% accuracy on no useful signals is not
an objective.

Future [Issue #139](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/139)
separately owns the broader bounded per-decision-date as-of research snapshot
outcome. It depends on #120 and #122 unless the owner changes the ordering,
requires its own accepted contract, and does not automatically expand either
issue. This clarification does not reinterpret frozen/delivered Plan-20 V1/V2
or the historical non-shipping Plan-26 `@v1` record.

## Phase 0: Foundation

- Freeze product scope and terminology.
- Define measurable success and risk criteria.
- Decide supported trading horizon and data frequency.
- Evaluate market-data sources for adjusted listed-equity OHLCV, corporate
  actions, point-in-time Nifty 50 and Nifty Next 50 membership, and sector
  classification.
- Select the implementation stack only after the data and research requirements
  are clear.

Detailed execution plan:
[Plan 01: Data Foundation and Upstox Ingestion](plans/01-data-foundation-and-upstox-ingestion.md).

## Phase 1: Research platform skeleton

- Define versioned schemas for market data, module facts, validation errors,
  evidence, confidence, freshness, and provenance.
- Separate reusable listed-equity data capabilities, point-in-time validation,
  backtesting, risk, and application contracts from higher-level universe
  selection. A feature core accepts bounded canonical instruments; the default
  product policy selects the point-in-time Nifty 100.
- Build reproducible data ingestion and quality checks.
- Create a backtesting boundary that includes costs, slippage, liquidity,
  corporate actions, and point-in-time universes.
- Establish a deterministic full-history baseline and a separate sampled,
  sealed point-in-time replay boundary for evaluating external AI reasoning.
- Establish unit, property, regression, and no-look-ahead tests.
- Define an agent-neutral boundary without committing prematurely to API, CLI,
  MCP, or another transport.

## Phase 2: First module — Market Regime

Write and approve the Market Regime specification before coding it:

- purpose and supported regime labels;
- required inputs and freshness rules;
- deterministic classification rules;
- confidence or evidence representation;
- edge cases and insufficient-data behavior;
- output contract;
- validation experiments; and
- acceptance criteria.

Implement and validate the module only after that specification is frozen.

Sprint 9 records terminal decision
`BLOCKED / CAPABILITY_EVIDENCE_MISSING`. It is one test-first learning/decision
slice for the point-in-time evidence required by Market Regime Layer B.
[Plan 16](plans/16-market-regime-layer-b-acquisition-decision.md)
extends frozen [Plan 12](plans/12-market-regime-contract.md) and
[Plan 13](plans/13-market-regime-validation-protocol.md) without changing their
facts, labels, cutoffs, reasons, or validation sequence.

Plan 16 replaces caller-authored gate/authorization payloads with one canonical
evidence/authorization manifest sealed in the build. The capability state,
identity, and assessment time are one atomic optional group. The corrected build
seals all three null because no admissible capability
evidence exists; all later evidence, approval, authorization, and
validation-receipt identities are also null. Its required source-controlled
prerequisite assessment instant records when those absences were assessed and
grants no authority.

The incomplete manifest is content-addressed by scope projection identity
`07f235b246e88d30404ddf1574e13907f436c937144e40abf4766c4463cb759e`
and final identity
`53717e75d9e93344d7df55ea2a5e94e48e133ff0ad673f27e38ba040cc91bb2f`.
The canonical blocked report identity is
`dbbc0bdf32cf081d491a119c05571bebf4dbd274bae858dd0e3d418b96bd1408`;
it exposes the sealed manifest identity and null authenticated capability,
receipt, and assessment-time outputs. A literal `None` remains a distinct
fail-closed `SEALED_MANIFEST_MISSING` path. Neither input nor the sealing instant
can supply authority.

The owner authorized one supervised release invocation containing one
credential-free `GET` of the fixed candidate PDF. The consumed invocation
emitted a sanitized historical receipt, but its old worker could attempt another
resolved address. Its one-call/one-attempt counters are unverified; the receipt
is inadmissible as capability evidence and no provider-independent projection
was retained or reconstructed. It was not rerun. HTTP success, media type,
`%PDF-`, or a digest proves no publisher authority, content, history, licence,
or permitted use.

[PR #107](https://github.com/krunaldodiya/SwingTradingAIAssistant/pull/107)
merged the historical implementation to `main` at **2026-08-15T15:40:16Z** as
`c74ee4788aa6d03864eb8c21f111afe7025ad9cc`. Its exact-revision reviews, checks,
and builds remain historical implementation publication evidence; PR #107 did
not contain this corrective seal or closeout. Linear ARK-183, ARK-184, and
ARK-185 remain historically **Done** with PR #107 attached. Those tracker states
grant no technical or decision authority and do not publish the correction.

Commit identity, exact-revision reviews, hosted checks, merge, and publication
for the correction are external lifecycle evidence; this roadmap asserts no
current lifecycle state for them. No source/PIT evidence bundle, terms/use
approval, operational-scope approval, owner full-acquisition authorization, or
trusted authorization-validation receipt exists. Work stops before acquisition,
readiness/admission, Market Regime labels, counts, outcomes, recommendations, or
later execution authority.

The former Sprint 10 R3 readiness proposal remains preserved as historical
**`BLOCKED / CAPABILITY_EVIDENCE_MISSING`** evidence in
[Plan 17](plans/17-market-regime-layer-b-evidence-acquisition.md). Its parent
acquisition goal,
[GitHub Issue #111](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/111),
is closed as not planned after the current-first reprioritization; the associated
planning context remains in
[Issue #112](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/112).
No provider access, acquisition, or historical runtime implementation started.
This historical blocked record grants no authority and is not the active Sprint
10 direction. The current Sprint 10–18 sequence is the one stated at the top of
this roadmap and in the Upcoming Sprints Overview.

## Phase 3: Second module — Sector Analysis

Sprint 8 delivered the first atomic vertical slice inside architecture-locked
Module 2, Sector Analysis, in the corrected 2026-08-13 through 2026-08-19
window. `nifty50-sector-participation@v1` accepts exact verified Market Regime
facts and one already-resolved PIT Nifty 50 snapshot, then derives and consumes
the report/private handoff internally in the same call. It emits deterministic
participation counts by opaque source label or one whole-result insufficiency;
callers have no report or handoff authority.

Label admission rejects any full constituent ISIN case-insensitively and any
constituent symbol matched case-insensitively as a complete
`[A-Z0-9.&_-]` token. Either defect returns whole-result
`SECTOR_CLASSIFICATION_CORRUPT` with no sector rows. A non-identity singleton
group remains allowed solely inside the authenticated nonanonymous owner-private
boundary required by the approved historical specification; no public delivery
surface exists.

Aggregate snapshot construction now revalidates every invariant of all 50 exact
constituents. At the Sector Participation boundary, expected deep-consistency
`TypeError` or `ValueError` failures are translated to the stable bounded
`resolved universe snapshot is inconsistent` structural error; unexpected
exceptions are not swallowed.

[Plan 14](plans/14-sector-participation-contract.md) records the implemented
contract, and [Plan 15](plans/15-sector-participation-validation-protocol.md)
records the focused TDD and validation evidence. The provider-free in-process
core is implemented in
`src/swing_trading_ai_assistant/market_data/universe_snapshot.py`,
`src/swing_trading_ai_assistant/market_regime/observed.py`, and
`src/swing_trading_ai_assistant/sector_analysis/participation.py`; focused
coverage is in `tests/market_data/test_universe_snapshot.py`,
`tests/market_regime/test_observed_reducer.py`, and
`tests/sector_analysis/test_participation.py`. Historical focused evidence
includes the prior **49 passed** two-file run, the **4 passed** identity
regressions, and the subsequent **53 passed** two-file run.

The final combined universe/observed/sector focused gate is **96 passed**, with
Ruff **PASS** and Pyright **0 errors, 0 warnings**. The repository gate is
Ruff/format/Vulture **PASS**, Pyright **0 errors, 0 warnings**, and **2,445
passed** at **92.96%** coverage; documentation evidence is **60 passed**.
Final reviewed head `411b21d4874206563b64d03ce8024953430660d2`
received independent exact-SHA quality **APPROVE** and security **PASS**.
Hosted CI [run 31832620021](https://github.com/krunaldodiya/SwingTradingAIAssistant/actions/runs/31832620021)
and GitGuardian both passed.

[PR #103](https://github.com/krunaldodiya/SwingTradingAIAssistant/pull/103)
merged the slice to `main` at **2026-08-14T19:39:18Z** as
`b6e34d3cdc598e1cd6dc50c50d517481d26e1391`; repository Sprint 8 delivery,
review, and publication are complete. Linear records ARK-175 through ARK-181
as Done; they now remain read-only historical evidence and are not copied into
the active GitHub backlog.

Exact SHA `25d889a` received **REQUEST_CHANGES** for the identity-bearing-label
privacy defect. Exact SHA `d79eecc` received **REQUEST_CHANGES** for the deep
constituent-revalidation defect. Both are superseded and are not approval or
publication evidence. The focused defect reproduction was **2 failing**, and
the direct repaired regression is **2 passed**.
[PR #102](https://github.com/krunaldodiya/SwingTradingAIAssistant/pull/102)
remains immutable historical planning/specification evidence, not implementation
or publication evidence.

The opaque labels are not claimed as an official NSE Sector taxonomy. Official
taxonomy work and Layer B are deferred. This slice adds no provider, acquisition
or retained-data workflow, delivery transport, recommendation, live observed
result, ranking, or effectiveness claim.

Sprint 12 / Issue #117 is closed/completed after PR #135 merged exact reviewed
head `b8c416709ebae82879c5dceae603b141b0dd1fa8` as
`4dfa8ecd1854aec4b4b2181cf2d0310072f65b49`. Quality review returned
**APPROVE**, security review returned **PASS**, local gates passed 2,991 tests
at 90.82% coverage plus Ruff/Pyright/Vulture/build, and hosted Quality/build
and GitGuardian passed.

This delivered current-only slice preserves literal `Industry` semantics and
does not claim official Sector taxonomy, historical classification, supplied
cohort membership, live participation, effectiveness, recommendation, order
placement, or raw/member publication. The 100-row, 6,610-byte official parser
smoke with SHA-256
`5d9a01187c02ace7837f1e2c9fb636458cf33bae6d39c6a7d815acc06e93ab85`
is parser provenance only.

Sprint 13 / Issue #118 is closed/completed under Plan 25 after PR #137 merged
exact independently reviewed head `2b65aa46f3f67552bf600675c6f1a5c09d363e12`
as `75ca9c3d3302f6d0a46ac772099c7b4d65e041c3`. The delivered current/prospective
official NSE Equity corporate-announcement evidence preserves the accepted
owner-private source boundary; historical reconstruction and broader
news/provider work remain deferred.

## Later modules

Proceed in locked pipeline order, integrating and validating one module at a
time. Do not build an LLM implementation in this repository. External AI agents
will consume the deterministic fact contracts after they are dependable.

## Future packaging

[Issue #126](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/126)
is a future **low-priority** standalone packaging outcome. The working PyPI
distribution name is `swing-trading-market-data`, subject to name, licence,
support, release-ownership, and publication review. One authoritative
market-data codebase must produce the standalone wheel/sdist and remain
consumable by the installable full `swing-trading-ai-assistant` distribution;
there is no copied implementation or duplicated provider logic.

The standalone distribution may expose the existing `market-data` CLI and
provider-neutral market-data API without research/AI modules. It must preserve
capability-specific adapters, environment-owned credentials, explicit optional
provider dependencies, isolated wheel/sdist verification, and publication
provenance. It does not add a provider or change a market calculation. It does
not reopen completed Issues #125/#127/#132, Sprint 11, Sprint 12, or Sprint 13,
alter future Plan-23 migrations, or expand the delivered Sprint 14 scope.

## Release gates

Before any result can be treated as decision support, require:

- no known look-ahead or survivorship bias;
- reproducible backtests;
- strategy-specific historical coverage long enough to include materially
  different market regimes; five years is an example, not a universal literal
  minimum, and any selected duration and limitations must be documented;
- a deterministic full-history baseline plus separately identified, sampled
  point-in-time AI-reasoning replay when the AI decision layer is evaluated;
- realistic costs and slippage;
- out-of-sample and walk-forward validation;
- explicit handling of stale or missing data;
- traceable evidence for every recommendation; and
- paper-trading observation before real-money use.

### Delivered Issue #187 current-research successor

The additive V2 current-stock command delivered through PR #196 acquires calendar, mapping and BharatStock
price evidence for a closed question. It does not acquire fresh regime, Industry
or event context; V5 composes only independently validated retained context.
Independent price facts remain available when unrelated context is unavailable.
No refresh redesign, optimization, provider fallback, recommendation or
historical qualification is introduced here.
