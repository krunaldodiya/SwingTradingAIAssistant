# Plan 100: Swing-growth-v5 — recovery-aware sit-out (slope condition)

Status: **FROZEN 2026-12-13 by owner direction** ("increase profit while decrease loss; currently decreasing loss but as well as profit — fix that in v5"; v3/v4 remain untouched forks for comparison)
Date: 2026-12-13
Base: `origin/main` @ `0f2983e` (PR #559 merged); branch `feat/swing-growth-v5`
Governing: Plan 99 (v4 gate, bars, one-shot rule); PRD §2.2 STRICT ADOPTION + §4.1 concept screening
Risk tier: **R3** (offline evaluator profile; dual independent review still applied)

## 1. Problem (measured, Plan 99 §7)

V4's binary sit-out (`pct50 < 50` ⇒ no trade) halved the 2015–2020 bear-era loss (−26.1% → −13.0%) but cost ~40% of the 2021–2022 recovery return (+80.4% → +48.3%): at recoveries, breadth lags price — stocks break out while pct50 is still below 50, and the binary gate blocks exactly those early-recovery leadership trades. Full-cycle v4 remained slightly ahead of v3 (+142.8% vs +134.3%, DD −44.9% vs −50.8%) but missed every pre-registered robustness bar.

## 2. Frozen v5 design (one hypothesis, no tuning loop)

V5 = **V4 profile byte-for-byte, plus a slope (re-entry) condition on the sit-out gate**:
- New profile `swing-growth-v5`: identical to `swing-growth-v4` (target 3R, hold 35, trail low15, breakeven None, slots 8, risk 1.5%, sector cap 3, correlation None, heat 15%, bull on, cash cap on, position cap 20%, min-stop 1%, strategies = pure_pa_smc_20d_pb, `bear_sitout_regime: True`) **plus** `"bear_sitout_slope_regime": True`.
- Gate (`_regime_for_bar`, only when both flags on): sit out (`WEAK_OR_DETERIORATING`, False) iff `pct50 < 50` **and** breadth is still falling, i.e. `pct50 < pct50[date_idx-20]` (strict). If pct50 ≥ its 20-session-ago value (flat/rising breadth = recovery turn), the gate does **not** fire and legacy/bull admission proceeds. Missing pct50, or `date_idx < 20` (no prior breadth), ⇒ no sit-out (legacy behaviour, fail-open to the pre-existing branches only — never to a new admission).
- With slope flag off (v4/v3), behaviour is exactly as today. V4 profile/code paths unchanged.
- CLI: `--bear-sitout-slope-regime` store-true, resolved like bull/sit-out (explicit flag or profile cfg). Execution assumptions report `bear_sitout_slope_regime`.
- **One-shot rule (inherited):** thresholds (50 majority, 20-session slope window, strict inequalities) frozen here. If v5 misses §4 bars, record honestly; any further gate variant is a new plan/hypothesis, never iterated against the test eras.

## 3. Scope / file ownership

Edit: `historical_evaluation/walkforward_eval.py` (profile, `_regime_for_bar` slope branch, threading alongside `bear_sitout_regime` through collect/evaluate/run/validate/assumptions/CLI), `tests/historical_evaluation/test_walkforward_eval.py`, this plan, manifests if bound (audit). Out: v3/v4 profiles and flag-off behaviour (byte-identical regression required), live scan behaviour, data changes.

## 4. Pre-registered bars (unchanged from Plan 99 §4)

Measured on 2015-01-01..2026-12-11 bhavcopy, standalone eras 2015–20 / 2021–22 / 2023–26: full-cycle CAGR ≥ 12% (stretch 15%); maxDD ≥ −25%; no era total < −10%; per-era PF ≥ 1.15. V4 reference: CAGR ~7.7%, DD −44.9%, 2015–20 −13.0%, era PF 0.96 → FAIL. Success for v5 = material improvement toward bars (esp. recovering 2021–22 return toward v3 while keeping ≥ half the bear-era loss reduction); bars themselves are not retuned.

## 5. Evidence plan (in PR)

Same-code CLI runs from this branch: v3, v4, v5 on full 2015–2026 + standalone eras 2015–2020, 2021–2022, 2023–2026. Report per-era CAGR/DD/PF/taken + bars verdict in §7 of this plan. Focused tests incl. flag-off regression (v4 behaviour identical with slope off).

## 6. Adversarial tests-first matrix

| Case | Expected |
|---|---|
| sitout+slope on, pct50=40 falling (prev-20 = 60), bull on | WEAK/False (sit out) |
| sitout+slope on, pct50=40 rising (prev-20 = 30), bull on, bm20>0 | BULL_TREND_POSITIVE/True (re-entry) |
| sitout+slope on, pct50=40 flat (prev-20 = 40) | no sit-out (strict <) |
| sitout+slope on, pct50=60 falling | no sit-out (majority intact) |
| sitout on, slope **off**, pct50=40 rising | WEAK/False (v4 behaviour preserved) |
| sitout+slope on, date_idx<20 (no prev) | legacy/bull branch unchanged |
| sitout+slope on, pct50 missing at target date | legacy/bull branch unchanged |
| both flags off | identical labels to today (all inputs) |
| v5 profile assumptions | bear_sitout + bear_sitout_slope true; v4 slope false; v3 both false |

## 7. Evidence (measured pre-merge, same-code CLI runs, bhavcopy)

V3 vs V4 vs V5 (pure_pa_smc_20d_pb; standalone windows reset capital at window start):

| Window | V3 ret / CAGR / DD / PF | V4 ret / CAGR / DD / PF | V5 ret / CAGR / DD / PF |
|---|---|---|---|
| Full 2015–2026 | +134.29% / ~7.4% / −50.84% / 1.29 (709) | +142.83% / ~7.7% / −44.95% / 1.23 (638) | +131.84% / ~7.3% / −47.45% / 1.27 (700) |
| 2015–2020 | −26.09% / −4.9% / −50.84% / 0.94 (336) | −12.96% / −2.3% / −44.95% / 0.96 (300) | −19.19% / −3.5% / −47.45% / 0.97 (337) |
| 2021–2022 | +80.38% / ~34.3% / −19.27% / 1.95 (139) | +48.26% / ~21.8% / −18.39% / 1.57 (127) | +62.92% / ~27.6% / −19.43% / 1.72 (135) |
| 2023–2026 | +104.05% / ~19.8% / −13.72% / 1.59 (249) | +102.04% / ~19.5% / −13.66% / 1.52 (229) | +99.19% / ~19.1% / −13.72% / 1.58 (247) |

**Bars verdict: FAIL** (same bars as Plan 99 §4: full CAGR 7.3% < 12%; DD −47% breaches −25% bound; 2015–20 era −19.2% breaches −10% floor; era PF 0.97 < 1.15). Directional effect as hoped but insufficient: slope re-entry recovers roughly half the v4 recovery-era cost (+48.3% → +62.9% in 2021–22) while giving back roughly half the bear-era protection (−13.0% → −19.2%); full-cycle result lands between v3 and v4 on both return and drawdown. Per the one-shot rule there is **no further iteration under this plan**: gate-only tweaks on this signal family top out near ~7–8% full-cycle CAGR with −45..−51% drawdown (v3/v4/v5 frontier; dynamic scaling halves DD and return). V5 remains an evaluator-only profile; v3/v4 untouched. Any qualitatively different protection (e.g. benchmark-200DMA sit-out, mean-reversion sleeve) is a new hypothesis under a new plan.
