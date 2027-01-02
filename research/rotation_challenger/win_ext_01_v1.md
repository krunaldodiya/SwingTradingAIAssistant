# WIN-EXT-01 — conditional winner extension (Issue #638)

**Status: `TESTED_REJECTED` (REJECTED); `promotion: none`; research-only exploratory in-sample evidence.**

- Date: 2027-01-02 IST
- Baseline revision: `35954ad33f27872d164c31bbe388198ad8409e00`
- Pre-registration commit: `0a76451ebabac5200da6c44e92abd0aa2ac627b9` (`docs/prd/2027-01-02-milestone-c-winner-extension-preregistration-prd.md`)
- Panel/window: corrected_nifty500, 2015-01-01..2026-12-14, 2961 sessions, ₹1,000,000
- Control: `GATE_RANK_NOVOL_PLUS_RETAIN` / `NOVOL25_RETAIN`
- Arm: `WIN-EXT-01` (winner-extension-rule@v1, rule spec SHA-256 `91465ece377a88bdb3fda261cda3626cd5abe4bc25c655ce1195b06e6185bbb5`)
- Payload SHA-256: `b66fb49f82a3ad08784ef3378115c6267088f0a073fbbb11f18295a34e266f11`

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
| Net CAGR % | 16.1770 | 16.2190 | 0.0420 | 14.2132 | 14.3337 | 0.1206 |
| Win rate % | 46.7410 | 46.5035 | -0.2375 | 44.9313 | 45.6866 | 0.7553 |
| Max DD % | 26.0717 | 26.0939 | 0.0222 | 27.3383 | 27.1671 | -0.1712 |
| Total return % | 500.3608 | 502.9594 | n/a | 389.6750 | 395.8900 | n/a |
| Expectancy ₹ | 3,410.9158 | 3,421.9542 | 11.0384 | 2,641.7376 | 2,772.1623 | 130.4247 |
| Profit factor | 1.6217 | 1.6271 | 0.0054 | 1.5422 | 1.5686 | 0.0264 |
| Sharpe (rf=0) | 0.9335 | 0.9325 | -0.0011 | 0.8391 | 0.8411 | 0.0020 |
| Sortino (rf=0) | 1.2821 | 1.2799 | -0.0022 | 1.1480 | 1.1502 | 0.0022 |
| Calmar | 0.6205 | 0.6216 | 0.0011 | 0.5199 | 0.5276 | 0.0077 |
| Fees ₹ | 846,527.5653 | 831,863.3803 | -14,664.1850 | 1,244,243.0272 | 1,230,384.3211 | -13,858.7060 |
| Turnover ₹ | 435,438,337.4900 | 425,446,261.1800 | -9,992,076.3100 | 375,650,704.2200 | 371,428,211.4500 | -4,222,492.7700 |
| Fills | 12,016 | 11,901 | -115.0000 | 11,989 | 11,836 | -153.0000 |
| Closed trades | 1,166 | 1,144 | -22.0000 | 1,164 | 1,136 | -28.0000 |
| Mean exposure % | 71.5737 | 71.7543 | 0.1806 | 71.5004 | 71.6901 | 0.1897 |
| Median exposure % | 80.6749 | 80.6949 | 0.0200 | 80.3991 | 80.6173 | 0.2182 |
| Max exposure % | 99.9128 | 99.9253 | n/a | 99.9183 | 99.9115 | n/a |
| Worst day % | -9.5673 | -9.5949 | -0.0276 | -9.5456 | -9.6332 | -0.0877 |
| CVaR-95 daily % | -2.8030 | -2.8131 | -0.0101 | -2.8035 | -2.8225 | -0.0190 |
| Largest losing trade ₹ | -193,286.6342 | -193,247.3421 | 39.2921 | -164,353.0040 | -165,874.7447 | -1,521.7408 |
| Largest winning trade ₹ | 372,373.4962 | 383,000.2273 | 10,626.7312 | 299,824.5472 | 330,413.1653 | 30,588.6181 |
| Recovery sessions | 413 | 413 | n/a | 426 | 577 | n/a |

### Split net CAGR % (arm minus control pp)

| Split | 25 bps control | 25 bps arm | 25 delta pp | 50 bps control | 50 bps arm | 50 delta pp |
|---|---:|---:|---:|---:|---:|---:|
| 2015_2020 | 8.5306 | 8.6632 | 0.1326 | 6.4718 | 6.8375 | 0.3657 |
| 2021_2026 | 24.4323 | 24.3694 | -0.0629 | 22.5886 | 22.4247 | -0.1639 |
| ex_2021 | 11.8578 | 12.1048 | 0.2469 | 10.0842 | 10.2761 | 0.1919 |

### Exposure-matched scaled control diagnostic (not tradeable)

| Cost | Scale k | Control CAGR % | Scaled control CAGR % | Arm CAGR % | Arm minus scaled pp | Arm minus control pp |
|---|---:|---:|---:|---:|---:|---:|
| 25 | 1.002523 | 16.1770 | 16.2162 | 16.2190 | +0.0028 | +0.0420 |
| 50 | 1.002653 | 14.2132 | 14.2485 | 14.3337 | +0.0852 | +0.1206 |

### Matched exit-event secondary diagnostic (not a gate)

| Cost | Horizon | Valid/total events | Skipped | Mean retained % | Mean displaced % | Mean retained-minus-displaced pp |
|---|---:|---:|---:|---:|---:|---:|
| 25 | 20 | 183/187 | 4 | 3.4821 | 2.1026 | 1.3795 |
| 25 | 60 | 178/187 | 9 | 9.8423 | 4.8712 | 4.9711 |
| 50 | 20 | 182/186 | 4 | 3.3430 | 1.9199 | 1.4230 |
| 50 | 60 | 177/186 | 9 | 9.5505 | 5.7762 | 3.7743 |

### Changed-path accounting

| Cost | Changed review days | Retained events | Distinct retained issuers | Extra/ missing fills | Modified fill keys | Changed fill days | Incremental buy ₹ | Incremental sell ₹ | Incremental fees ₹ |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 25 | 187 | 187 | 38 | 5293/5408 | 4622 | 1544 | -4,947,640.93 | -5,044,435.38 | -14,664.19 |
| 50 | 186 | 186 | 38 | 4430/4583 | 3851 | 1297 | -2,070,535.92 | -2,151,956.85 | -13,858.71 |

Rule counters (25 bps): {"anchor_unavailable": 1414, "changed_days_2015_2020": 50, "changed_days_2021_2026": 137, "changed_days_by_year": {"2015": 1, "2016": 3, "2017": 22, "2018": 5, "2019": 1, "2020": 18, "2021": 24, "2022": 28, "2023": 29, "2024": 42, "2025": 6, "2026": 8}, "changed_days_sha256": "08f9373bdb0fa61ea4f971dec9f3750808145328518872bcd3ee2e856e1c4354", "changed_review_days": 187, "deferred_full_exit_events": 187, "displaced_events": 187, "displaced_symbol_days": 187, "distinct_displaced_symbols": 105, "distinct_retained_issuers": 38, "distinct_retained_symbols": 38, "episode_history_unavailable": 43, "held_dropped_symbol_days": 3851, "industry_cap_blocked": 25, "invalid_control_weight": 0, "mfe_failed": 1152, "missing_rank": 0, "multi_qualified_days": 32, "no_new_target": 0, "open_return_failed": 12, "qualified_symbol_days": 247, "retained_events": 187, "retained_symbol_days": 187, "retained_weight_sum": 18.149999999999995, "reviews": 2961, "selected_extension_days": 187, "skipped_bear": 735, "skipped_event_malformed": 0, "skipped_event_symbol": 927, "skipped_malformed_context": 0, "skipped_other_regime": 0, "skipped_sector_malformed": 0, "skipped_unknown_day": 0, "skipped_unknown_regime": 0, "sma100_unavailable": 26, "sma_trend_failed": 30, "symbol_count_violations": 0, "transform_invariant_checks": 2961, "transform_violations": 0, "weight_sum_checks": 2961, "weight_sum_violations": 0, "weight_violations": 0}

Rule counters (50 bps): {"anchor_unavailable": 1408, "changed_days_2015_2020": 50, "changed_days_2021_2026": 136, "changed_days_by_year": {"2015": 1, "2016": 3, "2017": 22, "2018": 5, "2019": 1, "2020": 18, "2021": 24, "2022": 28, "2023": 30, "2024": 41, "2025": 6, "2026": 7}, "changed_days_sha256": "76ccc43ea274f17b58717db41bd0235a023a0b2b0133f0eaa71d35fdec795bf0", "changed_review_days": 186, "deferred_full_exit_events": 186, "displaced_events": 186, "displaced_symbol_days": 186, "distinct_displaced_symbols": 105, "distinct_retained_issuers": 38, "distinct_retained_symbols": 38, "episode_history_unavailable": 43, "held_dropped_symbol_days": 3839, "industry_cap_blocked": 25, "invalid_control_weight": 0, "mfe_failed": 1149, "missing_rank": 0, "multi_qualified_days": 34, "no_new_target": 0, "open_return_failed": 12, "qualified_symbol_days": 248, "retained_events": 186, "retained_symbol_days": 186, "retained_weight_sum": 18.049999999999994, "reviews": 2961, "selected_extension_days": 186, "skipped_bear": 735, "skipped_event_malformed": 0, "skipped_event_symbol": 926, "skipped_malformed_context": 0, "skipped_other_regime": 0, "skipped_sector_malformed": 0, "skipped_unknown_day": 0, "skipped_unknown_regime": 0, "sma100_unavailable": 25, "sma_trend_failed": 28, "symbol_count_violations": 0, "transform_invariant_checks": 2961, "transform_violations": 0, "weight_sum_checks": 2961, "weight_sum_violations": 0, "weight_violations": 0}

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

- Invariants by cost: `{"25": {"downstream_target_symbol_set_differences": 455, "max_target_names": 10, "max_target_weight": 0.1, "maximum_invested_pct": 99.92532687326735, "minimum_cash_inr": 2206.9557895067683, "passed": true, "review_rows_checked": 2961, "transform_invariant_checks": 2961, "violations": [], "weight_sum_checks": 2961}, "50": {"downstream_target_symbol_set_differences": 401, "max_target_names": 10, "max_target_weight": 0.1, "maximum_invested_pct": 99.91149200338653, "minimum_cash_inr": 4112.171284135818, "passed": true, "review_rows_checked": 2961, "transform_invariant_checks": 2961, "violations": [], "weight_sum_checks": 2961}}`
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

