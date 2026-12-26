# Phase 3.6–3.8 risk-aware sizing, matched pooled deployment, financial boundary and V5 gate

**Status: exploratory reconstructed-history research only (26 December 2026 IST). No promotion, default switch, scheduled paper, broker or live change; no baseline/strategy/policy change.**

Window 2015-01-01–2026-12-14 (2,961 sessions, corrected Nifty 500, Rotation-4 Selective Sizing, ₹10,00,000, 25/50 bps; partial 2026 isolated).

## 3.6 Risk-aware sizing arm (`RISK_VOL_TARGET_20`)

Only a post-review target-weight transform is applied on the frozen engine: each baseline target weight is scaled by `min(1, 0.20 / trailing 20-session annualized adjusted-close volatility)`; weights never increase, no target is added/removed and freed cash stays idle. Missing/aligned/uncertain history leaves the target unchanged and is counted.

| Account | Cost | Ending equity ₹ | Net CAGR % | Win % | Max DD % | Recovery sessions | Mean exp % | Median exp % | 95–100% sessions | Fees ₹ | Turnover ₹ | Closed trips | Status |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| BASELINE_R4 | 25 | 5,223,817.0607 | 14.8326 | 46.6914 | 26.1853 | 651 | 70.3182 | 78.0891 | 5.9439 | 881,095.3693 | 437,725,111.9900 | 1,345 | baseline |
| BASELINE_R4 | 50 | 4,056,376.8485 | 12.4283 | 44.7094 | 28.7967 | 700 | 70.2482 | 78.0419 | 5.9102 | 1,264,040.2315 | 371,086,676.8200 | 1,342 | baseline |
| RISK_VOL_TARGET_20 | 25 | 2,296,885.5891 | 7.2043 | 47.5895 | 18.7235 | 728 | 43.0696 | 43.9745 | 0.1013 | 587,980.8609 | 200,118,899.1600 | 1,452 | rejected_for_this_milestone; ΔCAGR=-7.6283pp ΔWin=0.8981pp ΔDD=7.4618pp |
| RISK_VOL_TARGET_20 | 50 | 1,840,466.3653 | 5.2357 | 45.9310 | 21.8245 | 757 | 42.8876 | 43.8507 | 0.1013 | 767,783.4547 | 176,821,671.4600 | 1,450 | rejected_for_this_milestone; ΔCAGR=-7.1925pp ΔWin=1.2216pp ΔDD=6.9722pp |

- 25 bps transform: reviews=2961, triggers=27995, changed_days=2941, unavailable=200, zero_volatility=0; failed gates=["25:cagr_below_15pct", "25:cagr_regressed_1pp", "50:cagr_below_15pct", "50:cagr_regressed_1pp", "25:no_material_improvement"]; promotion=none; continuation requires separate pre-registered validation.
- 50 bps transform: reviews=2961, triggers=27995, changed_days=2941, unavailable=200, zero_volatility=0; failed gates=["25:cagr_below_15pct", "25:cagr_regressed_1pp", "50:cagr_below_15pct", "50:cagr_regressed_1pp", "25:no_material_improvement"]; promotion=none; continuation requires separate pre-registered validation.

## 3.7 Matched pooled deployment comparison (validated retained corrected full-account evidence)

Reuses the retained corrected 3-notice Nifty 500 pooled and rotating full-account measurements (not a new pooled replay) on identical dates, capital, marks, ranks, caps, tariffs and cost stress; actual exposure is reported, not forcibly equalized.

| Cost | Account | Ending equity ₹ | Net CAGR % | Win % | Max DD % | Mean exp % | Median exp % | Fees ₹ | Turnover ₹ | Closed trips | Recovery sessions |
|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 25 | rotating | 5,223,817.0607 | 14.8326 | 46.6914 | 26.1853 | 70.3182 | 78.0891 | 881,095.3693 | 437,725,111.9900 | 1,345 | 651 |
| 25 | pooled | 4,373,106.3852 | 13.1376 | 44.8376 | 34.9687 | 74.1316 | 87.3234 | 1,028,351.9748 | 732,159,686.3200 | 2,063 | 723 |
| 50 | rotating | 4,056,376.8485 | 12.4283 | 44.7094 | 28.7967 | 70.2482 | 78.0419 | 1,264,040.2315 | 371,086,676.8200 | 1,342 | 700 |
| 50 | pooled | 2,709,698.6745 | 8.6969 | 41.5459 | 42.0854 | 74.0609 | 87.2389 | 1,462,196.7455 | 529,182,294.8400 | 2,070 | 1,473 |

Pooled gate disposition: `rejected_for_this_milestone`; failed gates=["25:cagr_below_15pct", "25:drawdown_above_25pct", "25:cagr_regressed_1pp", "25:win_regressed_1pp", "50:cagr_below_15pct", "50:drawdown_above_25pct", "50:cagr_regressed_1pp", "50:win_regressed_1pp", "25:no_material_improvement"]; promotion=none; continuation requires separate pre-registered validation.

## 3.8 Company financial evidence boundary and V5 gate

Company financial evidence remains separate from active swing scoring; no financial scoring or ranking arm is run. Retained coverage evidence status is `INSUFFICIENT_POINT_IN_TIME_COVERAGE` at every nonempty rank; V5 `#560` is not revisited because its failed validation remains unresolved and the issue remains open.

| Artifact | Scope | Status | Momentum opportunities | Quality opportunities | Triple available | Blocked rank dates | SHA-256 |
|---|---|---|---:|---:|---:|---:|---|
| nifty500_quality_opportunity_audit.json | NIFTY_500 | INSUFFICIENT_POINT_IN_TIME_COVERAGE | 123,930 | 0 | 0 | 1,184 | `fea53240644af9cf65dad43364b6cd90dbedfcc8401a091cd00b14d5d0653d5d` |
| nifty500_quality_triple_trace.json | NIFTY_500 | INSUFFICIENT_POINT_IN_TIME_COVERAGE | 123,930 | 0 | 0 | 1,184 | `6c7c2792942d218c465cb8a3a5d8c4dd24182f22fcd386f6890552b6d186bfb3` |
| nifty500_quality_pdf_replay.json | NIFTY_500 | INSUFFICIENT_POINT_IN_TIME_COVERAGE | 123,930 | 302 | 302 | 1,184 | `1b04e2ac7927cd20f510dd547447959352a3ac6daf873369c6dbdc099d8bc4ae` |

## Limitations

- Exploratory reconstructed corrected Nifty 500 history; incomplete point-in-time membership/identity/actions/calendar and static October 2026 Industry proxy; no unseen walk-forward validation.
- Risk-aware sizing uses only amended feature-panel adjusted closes with complete aligned 21-session spans and fail-closed uncertain/ corporate-action handling; no redistribution, no leverage and no promotion.
- Pooled comparison reuses retained verified corrected full-account evidence with matched inputs/costs; actual exposure differs and is reported, not equalized; no new daily-curve bootstrap is claimed for the retained comparison.
- Company financial coverage is insufficient for point-in-time active scoring; V5 `#560` remains gated/unresolved. No benchmark alpha claim; `#592` owns benchmark reporting.
- No promotion; every arm requires separate future validation even if a gate were met. No scheduled paper, broker, order/GTT or live change.

## Evidence files

- `phase3_risk_arm_summary.csv` — SHA-256 `07d48c60d69bd65876b8c8bf417a78404705b4604a3c77a197904ade4428dc7e`
- `phase3_pooled_comparison.csv` — SHA-256 `4f4a41d5423d6b08575e78019249c3bab098d7aa01f7476e3f4adad039bdeb87`
- `phase3_financial_evidence_boundary.csv` — SHA-256 `26868fa6c83b074c5d4369ed7b27ed4d9207c4d4bca652cc01d690e0bcd6275b`
