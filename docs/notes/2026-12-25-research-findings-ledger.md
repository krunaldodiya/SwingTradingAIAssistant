# Research findings ledger · 25 December 2026

Purpose: keep cross-milestone findings, rejected ideas, verified comparisons and candidate experiments in one tracked place so later sessions do not lose or re-litigate them. This is an evidence index, not a strategy-promotion document. External claims remain candidates until our own causal, after-cost, walk-forward tests pass.

## 1. Phase 2 historical reliability status

- **Phase 2.3a released.** PR #591 merged as `e98ca109831a33d44b9995e7a5152e0f461f1381`, tree `0a56aeec763a8a3abd425b740ef2ebd4182e4c71`; reviewed candidate `a78272d3`. Both independent reviews approved; hosted Quality CI, main CI and private OCI passed. #561 remains OPEN / In Progress; retained PR #577 untouched.
- **Phase 2.3a evidence.** 17 official v2 captures (7 Nifty 500, 10 Nifty 200); ledger v2 on 3,836 provisional observed sessions: Nifty 500 9 proven / 116 retrospective-only / 3,711 unknown; Nifty 200 26 proven / 6 retrospective-only / 1,385 third-party-only / 2,419 unknown; 39 validated captures (3 pre-open excluded); 186 expected complete months, 80 missing. `all_sessions_proven=false`. 2010 capture validated but no 2010 session grid in the retained root. Summary JSON SHA-256 `62770182fa797ea9e8d97b027316cf5e01d6db2c9aa89f4484e39d9073eccb5d`.
- **Phase 2.3b in progress.** Scoped PRD `b7c58eaa` in worktree `SwingTradingAIAssistant-phase2-notices`, branch `feature/phase2-notice-recovery` (official notice recovery/extraction). Official NiftyIndices press-release index probe: 1,378 listed releases for 2010–2026 (115 in 2010–2014, 1,263 in 2015–2026). Raw text probe found target-index mentions in 56 valid releases for 2010–2014 and 138 for 2015–2026; these are provisional pre-parser counts. Several listings currently return HTML/404 rather than PDF (e.g. 2012-03-02; nine 2015–2026 listings); invalid responses must be sanitized failures, never stored releases.
- **Pre-2015 identity gap.** Nifty 500 captures at 2010-01-02 and 2014-07-09 share only 334 ISINs / 355 symbols / 340 company names; many changes are company renames or symbol changes rather than index membership changes. Official 2010–2014 notices often omit symbols. Pre-2015 membership reconciliation therefore depends on Phase 2.4–2.6 identity/succession resolution and fail-closed company-name/ISIN mapping, not guessed symbols.
- **2010–2026 backtest gate.** Current defensible baseline remains 2015–2026 exploratory reconstructed history. A 2010–2026 Nifty 500 backtest is blocked until Phase 2.3b notice recovery plus Phase 2.4–2.6 identity/actions/delistings/calendar/sector reconciliation, Phase 2.7–2.8 price/breadth/liquidity/benchmark backfill and frozen-baseline reproduction, and Phase 2.9 walk-forward qualification. Earliest defensible start may be 2013-04 or 2015 if official pre-2013 evidence cannot be proven; do not assume 2010 is achievable.

## 2. Trader-vs-backtest comparison (private; redacted in public repo)

- Owner supplied a private verified broker P&L comparison from a named trader for an approximately 12-month window. Identifiers, link, supplied capital, exact gross/net rupee P&L, daily counts and cost breakdown are intentionally omitted from this public repository; full details remain only in the private workspace copy outside version control.
- Anonymized finding: in that one window the trader's reported net return materially exceeded our frozen baseline under both standard and stress modeled costs and the rejected full-target variant. Risk-adjusted verdict remains unavailable because the private source was realised-only (no capital curve, unrealised P&L or drawdown). No strategy/policy change follows from one window; comparisons should use net percentage return, not raw rupee P&L across different capital.
- Publication of identifying details requires explicit owner/trader consent before adding them to public docs.

## 3. Cost-model finding (why modelled fees look high) — anonymized summary

- The private broker statement's reported charges were far below a full delivery statutory tariff (delivery STT alone would be several times the reported charges), consistent with intraday-like activity or a partial charge basis; the public API alone cannot distinguish which. Do not lower our delivery tariff assumptions to match that reported charge rate.
- **Our baseline window fees:** turnover ₹6.37Cr, 1,065 fills, 512 sell scrip-days; modelled fees **₹1,07,012.63** = 16.8 bps turnover / 33.6 bps round-trip = 2.56% of average NAV and **28.2% of net profit**. Components: STT ₹63,684.79 (59.5%), brokerage ₹20,464.24 (19.1%), DP/demat ₹10,240.00 (9.6%), GST ₹5,890.15 (5.5%), stamp ₹4,714.64 (4.4%), exchange ₹1,955.06 (1.8%), SEBI/IPFT ₹63.74 (0.1%). Reconciles to paise with fill ledger.
- **Decision:** do not lower delivery cost assumptions; later research may study cost-aware turnover/order consolidation without silently weakening the tariff. Pre-cost return was ~11.45% vs 8.94% net at standard costs.

## 4. Strategy concepts evaluated or nominated

### ETF swing trading (owner question)

- **View:** ETFs can add opportunities, but only as a separately tested sleeve; not automatically better than stock selection. Broad-index ETFs lower dispersion and mostly add market beta; sector/thematic ETFs fit sector rotation/momentum better but Indian ETF liquidity, bid-ask spreads, premium/discount to NAV, tracking difference and overlap with held stocks are significant.
- **Candidate:** liquid sector/index ETF satellite sleeve with point-in-time listed-ETF universe, AUM/turnover/spread/iNAV filters, see-through sector/issuer limits, same delivery-cost discipline, compared standalone and combined with the stock sleeve. Gold/international/debt ETFs need separate regime/currency logics; leveraged/inverse products are out of scope.

### YouTube VCP/ETF setup review

- **Source:** “ETF Investing: The One Chart Setup That Helped Me Make 30% in 7 months” — Retirement Funda, `https://www.youtube.com/watch?v=Vr65bhmnGiU` (8m37s). Teaches Minervini-style Volatility Contraction Pattern: prior rally → progressively shallower pullbacks / volatility contraction → breakout. Examples: TVS Motor, Zen Technologies, BEML, Pharma BeES (claimed ~30% in 7 months), HealthI ETF.
- **Assessment:** anecdotal/cherry-picked examples; no deterministic criteria, sample universe, entry/stop/exit/sizing, costs, liquidity or OOS test. Useful as hypothesis source only.
- **Already implemented/evaluated in repo:** `vcp_tight_20d` (extension ≤1.5 ATR, 5-day range contraction ≤0.90 ATR20) and `vcp_stage2_vol` (adds Stage-2 trend, volume dry-up/surge). In Plan 93 2023-01-02–2026-12-10 NSE Bhavcopy A/B (survivorship-biased window, 25 bps, 10 slots, 1% risk): `vcp_tight_20d` **+3.10% return / −29.00% max DD / 138 trades**; `vcp_stage2_vol` **−8.68% / −18.90% DD / 75 trades** (staged lifecycle +15.79% / −10.63% was the standout). Not promoted; far from video's 30%-in-7-months claim. See `docs/plans/93-stage2-sector-staged-reconcile.md`.
- **Untested narrow idea:** `research/rotation_challenger/newtrading_swing_review.md` notes pre-breakout stock-level compression is not isolated. Proposed objective diagnostic: 20-session Bollinger envelope width (4 population std dev / positive mean) in lowest quartile of previous 120 widths, measured only through prior session, before a 20-session-high breakout; compare compressed vs ordinary breakouts on matched evenings/next-open-to-20-session returns after costs, equal evening weight, across regimes/years; then test as a soft ranking preference before any hard gate.
- **Other negative entry evidence:** prior pullback/reclaim study reduced CAGR 16.03% → 3.03%; volume confirmation 14.83% → 3.20% with worse drawdown; Turtle 20-session breakout entry 13.66% → 8.69%; high-proximity etc also regressed. Any new hard gate must beat these failure modes and avoid `OVER_FILTERED_LOW_N`.

## 5. Persistent candidate research pipeline

| ID | Concept/source | Status | Evidence so far | Next test / gate |
|---|---|---|---|---|
| P3-COMP-01 | Pre-breakout price compression as breakouts filter/ranking | Candidate; not yet tested on main portfolio | Only objective proxy proposed in `newtrading_swing_review.md`; no matched portfolio result | Freeze Bollinger-width/contraction definition; equal-evening event study then soft preference in frozen strategy; 25/50 bps; check missed winners and filter retention |
| P3-ETF-01 | Liquid sector/index ETF momentum sleeve | Candidate | Conceptual analysis above; video cites Pharma BeES / HealthI ETF anecdotally | Point-in-time ETF universe + spread/premium/AUM filters; separate account vs stock-only and combined; look-through overlap and drawdown check |
| P3-VCP-01 | Minervini VCP/tight-base hard gate | Rejected as current hard gate on tested window | `vcp_tight_20d` +3.10%/−29% DD; `vcp_stage2_vol` −8.68%/−18.9% DD in 2023–2026 plan 93 | Re-test only with reliable longer window and pre-registration; no promotion from video |
| P3-RISK-01 | Turnover/fixed-cost reduction (avoid tiny fragmented orders, DP/brokerage drag) | Observation | Baseline fees 28.2% of window net profit; DP + brokerage ≈28.7% of fees; STT ~60% | Study consolidation/order-sizing and turnover without weakening tariff or changing frozen baseline; measure net CAGR/DD and capacity |
| P3-RISK-02 | Volatility-scaled sizing / exposure throttles / correlation & sector caps | Existing research area; mixed/rejected pieces | Many prior risk overlays tested; see roadmap/PRD; strict 25% DD ceiling still unmet | Only test one-at-a-time overlays with after-cost matched controls; report CAGR/win/DD/recovery |
| P3-FUND-01 | Fundamental/event/quality context | Future; separate governed scope | No point-in-time fundamentals/event coverage yet | Requires dated causal evidence and separate PRD; no price-only backfill leakage |

## 6. Research persistence rules

- Every candidate: freeze exact rule, data, costs, baseline and pass/fail before viewing scored outcomes; use 25/50 bps, 25% max-drawdown ceiling, one-point practical-tie rule, and 5-year development / 1-year validation / ≥10 scored-year walk-forward target where data permits.
- Record rejected ideas with numbers and why; never silently reuse a failed variant or cherry-pick a favourable window.
- Separate **verified** evidence (our deterministic retained-data checks), **exploratory** reconstructed history, and **external claims/videos**. “Proven” means passed our own causal, after-cost, walk-forward gates—not a YouTube/backtest screenshot.
- Full evidence stays in linked PRDs/plans/research artifacts; this ledger only indexes it. Update this file as findings change.
