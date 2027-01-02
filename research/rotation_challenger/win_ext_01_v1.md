# WIN-EXT-01 — conditional winner extension (Issue #638)

**Status: `TESTED_REJECTED` (REJECTED); `promotion: none`; research-only exploratory in-sample evidence.**

- Date: 2027-01-02 IST
- Baseline revision: `35954ad33f27872d164c31bbe388198ad8409e00`
- Pre-registration commit: `0a76451ebabac5200da6c44e92abd0aa2ac627b9` (`docs/prd/2027-01-02-milestone-c-winner-extension-preregistration-prd.md`)
- Panel/window: corrected_nifty500, 2015-01-01..2026-12-14, 2961 sessions, ₹1,000,000
- Control: `GATE_RANK_NOVOL_PLUS_RETAIN` / `NOVOL25_RETAIN`
- Arm: `WIN-EXT-01` (winner-extension-rule@v1, rule spec SHA-256 `91465ece377a88bdb3fda261cda3626cd5abe4bc25c655ce1195b06e6185bbb5`)
- Payload SHA-256: `9dbf9941d5e35849bc7c5efc5233865230bfe6604dc7c09f36e84867db927e62`

## Plain-English summary

This experiment gave a held stock that the unchanged control review wanted to sell one more chance: if the position was a mature trend winner (peak adjusted close gain since entry at least +25%, current adjusted close still above the entry price, and close above its 100-session average) in a sideways or rally market, the rule kept it and skipped buying the lowest-ranked new target instead, at the same weight. The control, all other weights, target count, target sum, cash, limits and costs were unchanged. The rule never adds cash, leverage or symbols and never overrides mandatory exits.

Pre-registered outcome: **REJECTED** — failed gates: `G3_DRAWDOWN_CEILING`, `G4_MATERIAL_IMPROVEMENT`, `G6_SPLITS`.

## Exact frozen rule

- After the unchanged `NOVOL25_RETAIN` review at decision close `t`, consider only symbols already held in the reviewed sleeve (`book[s] > 0`) that are absent from the control target `B` (control is dropping them); symbols control keeps are untouched.
- Only regimes `sideways` and `rally` apply; `bear`, `unknown`, missing or other regime returns `B` unchanged.
- Mandatory-event symbols (`actions`, `locks`, `blocked`, `announced`, either side of `transfers`) on `t` are ineligible; malformed event containers fail the day closed.
- Entry anchor `A_s` is the adjusted open on the first `BUY` fill of an uninterrupted ownership episode after tracked quantity was zero; episodes reset on zero position or either side of transfers; missing/misaligned/non-finite/non-positive anchor, adjusted close/high, or unresolved corporate-action uncertainty day fails closed.
- Require entry-anchored peak adjusted close gain `MFE = max(close[entry_day..t]) / A_s - 1 >= +0.25` exact, positive open return `u = close_t / A_s - 1 > 0` strictly, and `close_t > SMA100(t-99..t)` strictly over 100 aligned valid closes.
- At most one extension per review: highest `MFE`, ties by earlier entry session then lexicographic symbol. Displace the lowest-ranked new target (largest rank index in frozen `_novol25_rankings`), append the retained symbol at the displaced target's exact weight, and leave all other weights/symbols/order unchanged. No sparse-slot insertion; no new target means no extension; missing rank fails closed; the 2-per-industry cap (result count <= max(2, control count)) must be preserved.
- Target count and target weight sum equal control on every review; max weight <= control <= 0.10 sleeve; no leverage; mandatory exits/risk controls/liquidity/cash limits/delivery fees and next-open execution remain frozen engine behavior.

## Control parity

- Passed: **True**
- Context SHA-256: `70522dcaf25aea93d9b230417a3ecaf5aad59f100aad188c2d8a92e2889cc57e`
- Context data SHA-256: `23c9b89862a36d0675daec2a194874b65a1f38ad975327341d8089ce835f1e1f`

| Cost | NAV expected | NAV observed | Fills expected | Fills observed | Pass |
|---|---|---|---|---|---|
| 25 | `1f23f68574c31c74bf017b873342175f70c8241fa6cc182b25d68b93ef67f7b4` | `1f23f68574c31c74bf017b873342175f70c8241fa6cc182b25d68b93ef67f7b4` | `9e63e2e70f5b96a33f325ae05f4901a8814dd3068b7e8b15fef5952d649a88a4` | `9e63e2e70f5b96a33f325ae05f4901a8814dd3068b7e8b15fef5952d649a88a4` | yes |
| 50 | `843d8751b389526036ab868bd0ee8264215e431d5f652bb696e036f7a0283434` | `843d8751b389526036ab868bd0ee8264215e431d5f652bb696e036f7a0283434` | `1475a5a763917efe12b2ed1aaa67f16172d9c7daecbe9a350368cf4b0ef6c71b` | `1475a5a763917efe12b2ed1aaa67f16172d9c7daecbe9a350368cf4b0ef6c71b` | yes |

## Results (`control` vs `WIN-EXT-01` arm)

| Metric | 25 bps control | 25 bps arm | 25 delta | 50 bps control | 50 bps arm | 50 delta |
|---|---:|---:|---:|---:|---:|---:|
| Net CAGR % | 16.1770 | 16.4509 | 0.2738 | 14.2132 | 14.4610 | 0.2478 |
| Win rate % | 46.7410 | 46.6186 | -0.1224 | 44.9313 | 44.9599 | 0.0286 |
| Max DD % | 26.0717 | 26.1433 | 0.0716 | 27.3383 | 27.1924 | -0.1459 |
| Total return % | 500.3608 | 517.4957 | n/a | 389.6750 | 402.5286 | n/a |
| Expectancy ₹ | 3,410.9158 | 3,643.8230 | 232.9072 | 2,641.7376 | 2,856.0934 | 214.3558 |
| Profit factor | 1.6217 | 1.6524 | 0.0307 | 1.5422 | 1.5827 | 0.0404 |
| Sharpe (rf=0) | 0.9335 | 0.9441 | 0.0106 | 0.8391 | 0.8487 | 0.0095 |
| Sortino (rf=0) | 1.2821 | 1.2982 | 0.0161 | 1.1480 | 1.1616 | 0.0135 |
| Calmar | 0.6205 | 0.6293 | 0.0088 | 0.5199 | 0.5318 | 0.0119 |
| Fees ₹ | 846,527.5653 | 829,669.3299 | -16,858.2354 | 1,244,243.0272 | 1,226,773.8524 | -17,469.1748 |
| Turnover ₹ | 435,438,337.4900 | 428,072,310.5200 | -7,366,026.9700 | 375,650,704.2200 | 371,916,772.7500 | -3,733,931.4700 |
| Fills | 12,016 | 11,751 | -265.0000 | 11,989 | 11,672 | -317.0000 |
| Closed trades | 1,166 | 1,109 | -57.0000 | 1,164 | 1,121 | -43.0000 |
| Mean exposure % | 71.5737 | 71.8177 | 0.2440 | 71.5004 | 71.7534 | 0.2530 |
| Median exposure % | 80.6749 | 80.7277 | 0.0528 | 80.3991 | 80.9485 | 0.5494 |
| Max exposure % | 99.9128 | 99.9379 | n/a | 99.9183 | 99.9386 | n/a |
| Worst day % | -9.5673 | -9.5889 | -0.0215 | -9.5456 | -9.6071 | -0.0615 |
| CVaR-95 daily % | -2.8030 | -2.8039 | -0.0009 | -2.8035 | -2.8100 | -0.0065 |
| Largest losing trade ₹ | -193,286.6342 | -200,892.2884 | -7,605.6542 | -164,353.0040 | -170,838.6851 | -6,485.6811 |
| Largest winning trade ₹ | 372,373.4962 | 402,055.6562 | 29,682.1600 | 299,824.5472 | 352,945.1384 | 53,120.5912 |
| Recovery sessions | 413 | 413 | n/a | 426 | 581 | n/a |

### Split net CAGR % (arm minus control pp)

| Split | 25 bps control | 25 bps arm | 25 delta pp | 50 bps control | 50 bps arm | 50 delta pp |
|---|---:|---:|---:|---:|---:|---:|
| 2015_2020 | 8.5306 | 9.0758 | 0.5452 | 6.4718 | 6.9665 | 0.4947 |
| 2021_2026 | 24.4323 | 24.3920 | -0.0403 | 22.5886 | 22.5493 | -0.0393 |
| ex_2021 | 11.8578 | 12.3959 | 0.5381 | 10.0842 | 10.4089 | 0.3248 |

### Exposure-matched scaled control diagnostic (not tradeable)

| Cost | Scale k | Control CAGR % | Scaled control CAGR % | Arm CAGR % | Arm minus scaled pp | Arm minus control pp |
|---|---:|---:|---:|---:|---:|---:|
| 25 | 1.003409 | 16.1770 | 16.2299 | 16.4509 | +0.2210 | +0.2738 |
| 50 | 1.003539 | 14.2132 | 14.2603 | 14.4610 | +0.2007 | +0.2478 |

### Matched exit-event secondary diagnostic (not a gate)

| Cost | Horizon | Valid/total events | Skipped | Mean retained % | Mean displaced % | Mean retained-minus-displaced pp |
|---|---:|---:|---:|---:|---:|---:|
| 25 | 20 | 392/397 | 5 | 3.5282 | 1.5651 | 1.9631 |
| 25 | 60 | 381/397 | 16 | 7.6161 | 5.6950 | 1.9211 |
| 50 | 20 | 398/404 | 6 | 3.7653 | 1.6416 | 2.1237 |
| 50 | 60 | 387/404 | 17 | 8.2112 | 6.0793 | 2.1319 |

### Changed-path accounting

| Cost | Changed review days | Retained events | Distinct retained issuers | Extra/ missing fills | Modified fill keys | Changed fill days | Incremental buy ₹ | Incremental sell ₹ | Incremental fees ₹ |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 25 | 397 | 397 | 50 | 8591/8856 | 7393 | 2374 | -3,644,014.01 | -3,722,012.96 | -16,858.24 |
| 50 | 404 | 404 | 51 | 7367/7684 | 6329 | 2149 | -1,836,249.24 | -1,897,682.23 | -17,469.17 |

Rule counters (25 bps): {"anchor_unavailable": 0, "changed_days_2015_2020": 114, "changed_days_2021_2026": 283, "changed_days_by_year": {"2015": 1, "2016": 6, "2017": 32, "2018": 6, "2019": 2, "2020": 67, "2021": 71, "2022": 57, "2023": 50, "2024": 75, "2025": 13, "2026": 17}, "changed_days_sha256": "4293cfe7901a581fa878f71b376186663d5ddc52da8339a6bc774fba4f84d2c5", "changed_review_days": 397, "consumed_fills_by_sleeve": {"0": 2889, "10": 2918, "15": 3024, "5": 2909}, "deferred_full_exit_events": 397, "displaced_events": 397, "displaced_symbol_days": 397, "distinct_displaced_symbols": 161, "distinct_retained_issuers": 50, "distinct_retained_symbols": 50, "episode_history_unavailable": 84, "held_dropped_symbol_days": 3947, "industry_cap_blocked": 39, "invalid_control_weight": 0, "mfe_failed": 2315, "missing_rank": 0, "multi_qualified_days": 54, "no_new_target": 0, "open_return_failed": 21, "processed_transfer_days_by_sleeve": {"0": 14, "10": 14, "15": 14, "5": 14}, "qualified_symbol_days": 497, "retained_events": 397, "retained_symbol_days": 397, "retained_weight_sum": 38.400000000000276, "reviews": 2961, "selected_extension_days": 397, "skipped_bear": 735, "skipped_event_malformed": 0, "skipped_event_symbol": 919, "skipped_malformed_context": 0, "skipped_other_regime": 0, "skipped_sector_malformed": 0, "skipped_unknown_day": 0, "skipped_unknown_regime": 0, "sma100_unavailable": 44, "sma_trend_failed": 67, "symbol_count_violations": 0, "transform_invariant_checks": 2961, "transform_violations": 0, "weight_sum_checks": 2961, "weight_sum_violations": 0, "weight_violations": 0}

Rule counters (50 bps): {"anchor_unavailable": 0, "changed_days_2015_2020": 112, "changed_days_2021_2026": 292, "changed_days_by_year": {"2015": 1, "2016": 6, "2017": 32, "2018": 6, "2019": 2, "2020": 65, "2021": 67, "2022": 57, "2023": 55, "2024": 83, "2025": 13, "2026": 17}, "changed_days_sha256": "63d016cd9b03f036df2652c9fb13fd0ccc9bbd8a3da96fce33bd240b8743654d", "changed_review_days": 404, "consumed_fills_by_sleeve": {"0": 2841, "10": 2933, "15": 2990, "5": 2897}, "deferred_full_exit_events": 404, "displaced_events": 404, "displaced_symbol_days": 404, "distinct_displaced_symbols": 156, "distinct_retained_issuers": 51, "distinct_retained_symbols": 51, "episode_history_unavailable": 83, "held_dropped_symbol_days": 3954, "industry_cap_blocked": 40, "invalid_control_weight": 0, "mfe_failed": 2314, "missing_rank": 0, "multi_qualified_days": 58, "no_new_target": 0, "open_return_failed": 22, "processed_transfer_days_by_sleeve": {"0": 14, "10": 14, "15": 14, "5": 14}, "qualified_symbol_days": 509, "retained_events": 404, "retained_symbol_days": 404, "retained_weight_sum": 39.100000000000286, "reviews": 2961, "selected_extension_days": 404, "skipped_bear": 735, "skipped_event_malformed": 0, "skipped_event_symbol": 917, "skipped_malformed_context": 0, "skipped_other_regime": 0, "skipped_sector_malformed": 0, "skipped_unknown_day": 0, "skipped_unknown_regime": 0, "sma100_unavailable": 43, "sma_trend_failed": 66, "symbol_count_violations": 0, "transform_invariant_checks": 2961, "transform_violations": 0, "weight_sum_checks": 2961, "weight_sum_violations": 0, "weight_violations": 0}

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

- Invariants by cost: `{"25": {"downstream_target_symbol_set_differences": 913, "max_target_names": 10, "max_target_weight": 0.1, "maximum_invested_pct": 99.93790359481162, "minimum_cash_inr": 3652.1316854298802, "passed": true, "review_rows_checked": 2961, "transform_invariant_checks": 2961, "violations": [], "weight_sum_checks": 2961}, "50": {"downstream_target_symbol_set_differences": 837, "max_target_names": 10, "max_target_weight": 0.1, "maximum_invested_pct": 99.93857092644043, "minimum_cash_inr": 2240.9837638976132, "passed": true, "review_rows_checked": 2961, "transform_invariant_checks": 2961, "violations": [], "weight_sum_checks": 2961}}`
- Causality probe: `{"decision": {"A": 0.1}, "future_perturbation_invariance": true, "prefix_invariance": true}`
- Read-only: `{"sentinel_before_sha256_present": false, "sentinel_present": false, "sentinel_unchanged": true, "wrote_to_data_root": false}`

## Honesty, multiplicity and caveats

- Multiplicity: `{"cumulative_track3_attempts_including_this": 3, "grid_searches": 0, "new_arms_this_preregistration": 1, "note": "single pre-registered arm, thresholds fixed a priori; no multiple-testing correction can turn an in-sample result into promotion", "p_values_claimed": false, "prior_track3_winner_holding_arms": ["WIN-HOLD-01", "WIN-PYR-01"], "secondary_sensitivity_arms": 0}`
- exploratory in-sample reconstructed 2015-2026 corrected Nifty 500 panel; partial 2026 through December 14
- incomplete point-in-time membership and static October 2026 industry labels; partial retained corporate-action/lock evidence
- no walk-forward/out-of-sample or forward-paper validation; no cash-yield overlay (idle cash earns 0%)
- no leverage, derivatives, shorting or new symbols; actual invested exposure stays <=100% and cash >=0
- one-for-one target swap at same weight keeps target count and target sum equal to control; no sparse-slot insertion
- entry-anchored episode tracking uses fills through decision close t open and aligned adjusted bars through t only

No promotion, default, scheduled-paper, shadow-tracker, broker, order, GTT or live change is authorized by this result. Any future promotion requires fresh out-of-sample/walk-forward or forward-paper validation, independent functional/domain and security/privacy/provenance reviews, and explicit owner approval.
