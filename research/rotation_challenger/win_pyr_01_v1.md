# WIN-PYR-01 — asymmetric staged winner scaling (Issue #638)

**Status: `TESTED_REJECTED` (REJECTED); `promotion: none`; research-only exploratory in-sample evidence.**

- Date: 2027-01-02 IST
- Baseline revision: `35954ad33f27872d164c31bbe388198ad8409e00`
- Pre-registration commit: `2791297e04ec4033bc504e2eaf3d5487350da56c` (`docs/prd/2027-01-02-milestone-c-winner-holding-preregistration-prd.md`)
- Panel/window: corrected_nifty500, 2015-01-01..2026-12-14, 2961 sessions, ₹1,000,000
- Control: `GATE_RANK_NOVOL_PLUS_RETAIN` / `NOVOL25_RETAIN`
- Arm: `WIN-PYR-01` (winner-pyramid-rule@v1, rule spec SHA-256 `79f680ba11f87f99efa117cf3302c90b56f4ff33ceee4798116071ce58eb8ee6`)
- Payload SHA-256: `fb3ca005c0086c61f61f39342038e5fc3f84a5689ddd517ea608a5f89459264d`

## Plain-English summary

This experiment gave proven trend winners already held in the engine a modestly larger target weight (+25%, capped at 12.5% of sleeve equity) while their 60-session momentum (+20% or more) and 50-session trend stay intact, using only available sleeve cash and never borrowing or selling to fund the add-on. The control was unchanged.

Pre-registered outcome: **REJECTED** — failed gates: `G3_DRAWDOWN_CEILING`, `G4_MATERIAL_IMPROVEMENT`, `G6_SPLITS`.

## Exact frozen rule

- Only already-held symbols present in the unchanged `NOVOL25_RETAIN` target are considered; no symbol is added or removed.
- Regimes `sideways` and `rally` only; `bear`, `unknown`, missing or other regimes return the control target unchanged.
- Require 61 aligned causal adjusted closes through decision close `t`, positive finite closes, matching sessions and no unresolved corporate-action uncertainty across the span; otherwise fall back to the control weight (no imputation).
- Require `r60 = close_t / close_{t-60} - 1 >= +0.20` and `close_t > SMA50(close_{t-49..t})`.
- Scaled weight `min(1.25 * control_weight, 0.125)`; scaled winners are ordered first in the original control order for frozen buy-cash priority, then all remaining control names in original order.
- Mandatory events (actions, locks, blocked, announced exits, transfers) on `t` fail closed for that symbol; all mandatory exits, risk reductions, liquidity/capacity limits and delivery fees remain frozen engine behavior.
- Buys are funded solely from decision-close sleeve cash by the frozen planner; no leverage, no selling to fund, whole shares and next-open execution unchanged.

## Control parity

- Passed: **True**
- Context SHA-256: `70522dcaf25aea93d9b230417a3ecaf5aad59f100aad188c2d8a92e2889cc57e`
- Context data SHA-256: `23c9b89862a36d0675daec2a194874b65a1f38ad975327341d8089ce835f1e1f`

| Cost | NAV expected | NAV observed | Fills expected | Fills observed | Pass |
|---|---|---|---|---|---|
| 25 | `1f23f68574c31c74bf017b873342175f70c8241fa6cc182b25d68b93ef67f7b4` | `1f23f68574c31c74bf017b873342175f70c8241fa6cc182b25d68b93ef67f7b4` | `9e63e2e70f5b96a33f325ae05f4901a8814dd3068b7e8b15fef5952d649a88a4` | `9e63e2e70f5b96a33f325ae05f4901a8814dd3068b7e8b15fef5952d649a88a4` | yes |
| 50 | `843d8751b389526036ab868bd0ee8264215e431d5f652bb696e036f7a0283434` | `843d8751b389526036ab868bd0ee8264215e431d5f652bb696e036f7a0283434` | `1475a5a763917efe12b2ed1aaa67f16172d9c7daecbe9a350368cf4b0ef6c71b` | `1475a5a763917efe12b2ed1aaa67f16172d9c7daecbe9a350368cf4b0ef6c71b` | yes |

## Results (`control` vs `WIN-PYR-01` arm)

| Metric | 25 bps control | 25 bps arm | 25 delta | 50 bps control | 50 bps arm | 50 delta |
|---|---:|---:|---:|---:|---:|---:|
| Net CAGR % | 16.1770 | 16.5884 | 0.4114 | 14.2132 | 14.3086 | 0.0954 |
| Win rate % | 46.7410 | 47.3346 | 0.5936 | 44.9313 | 45.0782 | 0.1469 |
| Max DD % | 26.0717 | 26.8285 | 0.7568 | 27.3383 | 28.3872 | 1.0489 |
| Total return % | 500.3608 | 526.2697 | n/a | 389.6750 | 394.5887 | n/a |
| Expectancy ₹ | 3,410.9158 | 3,832.8245 | 421.9087 | 2,641.7376 | 2,843.9786 | 202.2410 |
| Profit factor | 1.6217 | 1.6360 | 0.0143 | 1.5422 | 1.5194 | -0.0228 |
| Sharpe (rf=0) | 0.9335 | 0.9300 | n/a | 0.8391 | 0.8225 | n/a |
| Sortino (rf=0) | 1.2821 | 1.2813 | n/a | 1.1480 | 1.1279 | n/a |
| Calmar | 0.6205 | 0.6183 | n/a | 0.5199 | 0.5041 | n/a |
| Fees ₹ | 846,527.5653 | 875,440.5862 | 28,913.0209 | 1,244,243.0272 | 1,297,384.3307 | 53,141.3035 |
| Turnover ₹ | 435,438,337.4900 | 457,279,291.5500 | 21,840,954.0600 | 375,650,704.2200 | 395,323,569.2500 | 19,672,865.0300 |
| Fills | 12,016 | 12,827 | n/a | 11,989 | 12,853 | n/a |
| Mean exposure % | 71.5737 | 72.1931 | 0.6194 | 71.5004 | 72.1365 | 0.6361 |
| Median exposure % | 80.6749 | 80.6536 | n/a | 80.3991 | 80.7956 | n/a |
| Max exposure % | 99.9128 | 99.9569 | n/a | 99.9183 | 99.9829 | n/a |
| Worst day % | -9.5673 | -10.0232 | n/a | -9.5456 | -9.6544 | n/a |
| CVaR-95 daily % | -2.8030 | -2.8699 | n/a | -2.8035 | -2.8880 | n/a |
| Largest losing trade ₹ | -193,286.6342 | -186,989.3493 | n/a | -164,353.0040 | -163,232.8654 | n/a |
| Recovery sessions | 413 | 423 | n/a | 426 | 653 | n/a |

### Split net CAGR % (arm minus control pp)

| Split | 25 bps control | 25 bps arm | 25 delta pp | 50 bps control | 50 bps arm | 50 delta pp |
|---|---:|---:|---:|---:|---:|---:|
| 2015_2020 | 8.5306 | 8.9694 | 0.4388 | 6.4718 | 6.9193 | 0.4476 |
| 2021_2026 | 24.4323 | 24.8099 | 0.3776 | 22.5886 | 22.2762 | -0.3124 |
| ex_2021 | 11.8578 | 11.5889 | -0.2689 | 10.0842 | 9.2510 | -0.8331 |

### Exposure-matched scaled control diagnostic (not tradeable)

| Cost | Scale k | Control CAGR % | Scaled control CAGR % | Arm CAGR % | Arm minus scaled pp | Arm minus control pp |
|---|---:|---:|---:|---:|---:|---:|
| 25 | 1.008653 | 16.1770 | 16.3112 | 16.5884 | +0.2772 | +0.4114 |
| 50 | 1.008897 | 14.2132 | 14.3315 | 14.3086 | -0.0229 | +0.0954 |

### Changed-path accounting

| Cost | Changed review days | Scaled symbol-days | Distinct issuers | Extra/ missing fills | Modified fill keys | Changed fill days | Incremental buy ₹ | Incremental sell ₹ | Incremental fees ₹ |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 25 | 2056 | 7937 | 282 | 10566/9755 | 7384 | 2600 | 10,993,712.43 | 10,847,241.63 | 28,913.02 |
| 50 | 2063 | 7940 | 277 | 10794/9930 | 7664 | 2630 | 9,920,349.17 | 9,752,515.86 | 53,141.30 |

Rule counters (25 bps): {"changed_days_2015_2020": 967, "changed_days_2021_2026": 1089, "changed_days_by_year": {"2015": 115, "2016": 163, "2017": 219, "2018": 114, "2019": 158, "2020": 198, "2021": 202, "2022": 162, "2023": 204, "2024": 203, "2025": 159, "2026": 159}, "changed_days_sha256": "3e03cf97d4757bf6d1e776b0706b86009904d27a0fc5a595e4c577e31db19047", "changed_review_days": 2056, "distinct_scaled_symbols": 282, "momentum_failed": 8178, "not_held": 4963, "proven_winner_triggers": 7937, "reviews": 2961, "scaled_increment_weight_sum": 187.0875000000221, "scaled_symbol_days": 7937, "scaled_weight_sum": 935.4375, "skipped_bear": 735, "skipped_event_malformed": 0, "skipped_event_symbol": 10, "skipped_other_regime": 0, "skipped_unknown_regime": 0, "symbol_set_unchanged_checks": 2961, "symbol_set_violations": 0, "trend_failed": 692, "unavailable_history": 477, "weight_violations": 0}

Rule counters (50 bps): {"changed_days_2015_2020": 968, "changed_days_2021_2026": 1095, "changed_days_by_year": {"2015": 115, "2016": 162, "2017": 221, "2018": 114, "2019": 158, "2020": 198, "2021": 206, "2022": 162, "2023": 204, "2024": 205, "2025": 159, "2026": 159}, "changed_days_sha256": "37e33925769c133d10aeb6a1d343afc357a22e4b5dfab1855b64206dffeff747", "changed_review_days": 2063, "distinct_scaled_symbols": 277, "momentum_failed": 8173, "not_held": 4964, "proven_winner_triggers": 7940, "reviews": 2961, "scaled_increment_weight_sum": 187.3000000000222, "scaled_symbol_days": 7940, "scaled_weight_sum": 936.5, "skipped_bear": 735, "skipped_event_malformed": 0, "skipped_event_symbol": 10, "skipped_other_regime": 0, "skipped_unknown_regime": 0, "symbol_set_unchanged_checks": 2961, "symbol_set_violations": 0, "trend_failed": 691, "unavailable_history": 479, "weight_violations": 0}

## Pre-registered gates

| Gate | Pass |
|---|---|
| `G0_CONTROL_PARITY` | yes |
| `G1_SAMPLE_FLOOR` | yes |
| `G2_NO_LEVERAGE_INVARIANTS` | yes |
| `G3_DRAWDOWN_CEILING` | no |
| `G4_MATERIAL_IMPROVEMENT` | no |
| `G5_NO_MATERIAL_REGRESSION` | yes |
| `G6_SPLITS` | no |
| `G7_EXPECTANCY_AND_TAIL` | yes |
| `G8_TURNOVER_FEE_STRESS` | yes |
| `G9_CAUSALITY_PROVENANCE` | yes |

Failed gates: G3_DRAWDOWN_CEILING, G4_MATERIAL_IMPROVEMENT, G6_SPLITS.

## Invariants, causality and read-only evidence

- Invariants by cost: `{"25": {"downstream_target_symbol_set_differences": 714, "max_target_names": 10, "max_target_weight": 0.125, "maximum_invested_pct": 99.95687183570608, "minimum_cash_inr": 1716.305751628549, "passed": true, "review_rows_checked": 2961, "transform_symbol_set_unchanged_checks": 2961, "violations": []}, "50": {"downstream_target_symbol_set_differences": 623, "max_target_names": 10, "max_target_weight": 0.125, "maximum_invested_pct": 99.98286878527765, "minimum_cash_inr": 753.7158210872769, "passed": true, "review_rows_checked": 2961, "transform_symbol_set_unchanged_checks": 2961, "violations": []}}`
- Causality probe: `{"decision": {"A": 0.125}, "future_perturbation_invariance": true, "prefix_invariance": true}`
- Read-only: `{"sentinel_before_sha256_present": false, "sentinel_present": false, "sentinel_unchanged": true, "wrote_to_data_root": false}`

## Honesty, multiplicity and caveats

- Multiplicity: `{"cumulative_family_attempts_including_this": 2, "grid_searches": 0, "new_arms_this_preregistration": 1, "note": "single pre-registered arm, thresholds fixed a priori; no multiple-testing correction can turn an in-sample result into promotion", "p_values_claimed": false, "prior_winner_holding_family_arms": ["WIN-HOLD-01"], "secondary_sensitivity_arms": 0}`
- exploratory in-sample reconstructed 2015-2026 corrected Nifty 500 panel; partial 2026 through December 14
- incomplete point-in-time membership and static October 2026 industry labels; partial retained corporate-action/lock evidence
- no walk-forward/out-of-sample or forward-paper validation; no cash-yield overlay (idle cash earns 0%)
- no leverage, derivatives, shorting or new symbols; actual invested exposure stays <=100% and cash >=0
- proven-winner add-on buys funded only by available sleeve cash under frozen planner and delivery execution

No promotion, default, scheduled-paper, shadow-tracker, broker, order, GTT or live change is authorized by this result. Any future promotion requires fresh out-of-sample/walk-forward or forward-paper validation, independent functional/domain and security/privacy/provenance reviews, and explicit owner approval.

