# Plan 99: Swing-growth-v4 — bear sit-out fork of v3 (PR follow-up)

Status: **FROZEN 2026-12-13 by owner direction** ("fork v3 to v4, do not update/fix v3; compare v3 vs v4 over longer periods with different regimes"; robustness principle: prefer genuinely multi-regime performance over a favourable-window spike)
Date: 2026-12-13
Base: `origin/main` @ `6726c5e` (PR #557 merged); branch `feat/swing-growth-v4`
Governing: PRD §2.2 STRICT ADOPTION + §4.1 concept screening; mandatory instructions § Independent research logic (as amended 2026-12-13, PR #553)
Risk tier: **R3** (offline evaluator profile; dual independent review still applied)

## 1. Problem (measured, bhavcopy, current main code)

`swing-growth-v3` profile (pure_pa_smc_20d_pb, 3R target, low15 trail, slots 8, risk 1.5%, bull gate bm20>0):
- 2021–2026: **+283.5% (~25% CAGR), DD −19.3%, PF 1.74** — the headline.
- 2015–2020 standalone: **−26.1% (−4.9%/yr), DD −50.8%, PF 0.94**.
- 2015–2026 combined: **+134.3% (~7.4% CAGR), DD −50.8%, PF 1.29**.
Ablations already run (read-only CLI): strict default-profile gating is worse long-window (−25%); dynamic scaling halves DD (−28%) but also halves return; v3-active ≈ v3. Owner principle adopted: prefer demonstrated multi-regime robustness (~18–20% CAGR *if honestly achievable both eras* — recognised as aspirational; see §4 bars) over a favourable-window spike.

## 2. Frozen v4 design (one hypothesis, no tuning loop)

V4 = **V3 profile byte-for-byte, plus one bear sit-out gate**:
- New profile `swing-growth-v4`: identical to `swing-growth-v3` (target 3R, hold 35, trail low15, breakeven None, slots 8, risk 1.5%, sector cap 3, correlation None, heat 15%, bull_trend on, cash cap on, position cap 20%, min-stop 1%, strategies = pure_pa_smc_20d_pb) **plus** `"bear_sitout_regime": True`. V3 profile and code paths unchanged when the flag is off.
- Gate (in `_regime_for_bar`, before the bull branch): if `bear_sitout_regime` and `pct50_by_date[date] is not None and pct50 < 50` → return `("WEAK_OR_DETERIORATING", False)` (sit out: no healthy/bull admission that session). Rationale frozen ex ante: a majority of stocks below their 50-day average is the bear/chop condition where v3 measured losses concentrate; bm20 sign alone is already handled by the bull branch (bm20 ≤ 0 is weak there), so the discriminating sit-out condition is the breadth majority only — one structural threshold (50 = majority), no tuned parameters. Missing pct50 ⇒ no sit-out (legacy behaviour preserved).
- CLI: `--bear-sitout-regime` store-true flag resolved like bull (`args flag or profile cfg`), so ablations can toggle the gate on identical v3 params.
- Assumption reporting: execution assumptions gain `bear_sitout_regime` so report JSON self-describes the variant.
- **One-shot rule:** the gate threshold (pct50<50 majority) is frozen in this plan. If v4 misses the §4 bars, we report it honestly; any threshold change is a *new* hypothesis under a new plan, never iterated against the test eras.

## 3. Scope / file ownership

Edit: `historical_evaluation/walkforward_eval.py` (profile + `_regime_for_bar` + threading through `_staged_confirmation`, `_collect_staged_trades`, `_collect_strategy_trades_with_counts`, `run_walkforward_evaluation`, `_execution_assumptions`, CLI parser/main resolution), `tests/historical_evaluation/test_walkforward_eval.py` (unit + profile tests), this plan, `docs/agent-usage.md` (profile row note if a profiles table exists), runtime-identity manifests (digest fixpoint — walkforward_eval + cli are bound).
Out: v3 profile/behaviour when flag off (byte-identical results required — regression-checked), live scan/pass-report behaviour, new strategies, data changes.

## 4. Pre-registered bars (measured on 2015-01-01..2026-12-11, bhavcopy, 1% capital base via profile risk)

Pass requires ALL of: full-cycle CAGR ≥ 12% (stretch 15%); maxDD ≥ −25%; no era (2015–20, 2021–22, 2023–26 standalone windows) total return < −10%; signal PF ≥ 1.15 per era. V3 reference: CAGR ~7.4%, DD −50.8%, 2015–20 −26.1% → fails bars 1–3 today. Bars are acceptance targets for the *experiment report*, not guarantees; missing them = hypothesis rejected as-is (recorded, no retuning).

## 5. Evidence plan (in PR)

Same-code CLI runs (bhavcopy, risk per profile): v3 vs v4 on full 2015–2026 + standalone eras 2015–2020, 2021–2022, 2023–2026. Report per-era CAGR/DD/PF/taken + bars verdict. Focused tests incl. v3-regression (flag off ⇒ identical regime labels on synthetic series).

## 6. Adversarial tests-first matrix

| Case | Expected |
|---|---|
| sitout on, bm20>0, pct50=40, bull on | WEAK_OR_DETERIORATING/False (bull overridden by breadth majority) |
| sitout on, bm20<0, pct50=40, bull on | WEAK_OR_DETERIORATING/False |
| sitout on, bm20>0, pct50=60, bull on | bull branch unchanged (BULL_TREND_POSITIVE) |
| sitout on, bm20 None, pct50=40, bull off | WEAK_OR_DETERIORATING/False (sit-out precedes legacy label too) |
| sitout on, pct50 missing | legacy/bull branch unchanged (no sit-out on missing data) |
| sitout off (default) | identical labels to today for all inputs |
| v4 profile assumptions | slots 8, risk 1.5, target 3.0, bear_sitout_regime true; v3 assumptions unchanged (no sit-out key/flase) |
| CLI `--profile swing-growth-v4` | runs pure_pa_smc_20d_pb only, exits 0 |

## 7. Evidence (measured pre-merge, same-code CLI runs, bhavcopy)

V3 vs V4 (pure_pa_smc_20d_pb; standalone windows reset capital at window start):

| Window | V3 ret / CAGR / DD / PF | V4 ret / CAGR / DD / PF |
|---|---|---|
| Full 2015–2026 | +134.29% / ~7.4% / −50.84% / 1.29 (709 taken) | +142.83% / ~7.7% / −44.95% / 1.23 (638) |
| 2015–2020 | −26.09% / −4.9% / −50.84% / 0.94 (336) | −12.96% / −2.3% / −44.95% / 0.96 (300) |
| 2021–2022 | +80.38% / ~34.3% / −19.27% / 1.95 (139) | +48.26% / ~21.8% / −18.39% / 1.57 (127) |
| 2023–2026 | +104.05% / ~19.8% / −13.72% / 1.59 (249) | +102.04% / ~19.5% / −13.66% / 1.52 (229) |

**Bars verdict: FAIL.** Full CAGR 7.7% < 12%; DD −45% < −25% bound; 2015–20 era −13.0% breaches the −10% floor; era PF 2015–20 = 0.96 < 1.15. Directional effect as hypothesised (bear-era loss halved; bull era unchanged) at a recovery-era cost (2021–22 +80% → +48%). Per the one-shot rule there is **no threshold iteration under this plan**: any stronger gate (e.g. adding benchmark-200DMA confirmation) is a new hypothesis under a new plan, validated both era directions + paper-forward before any live consideration. V4 remains an evaluator-only profile; v3 is untouched.
