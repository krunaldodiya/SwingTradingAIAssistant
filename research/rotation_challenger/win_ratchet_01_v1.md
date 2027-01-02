# WIN-RATCHET-01 — MFE-scaled profit-ratchet exit asymmetry (Issue #638)

**Status: `TESTED_REJECTED` (REJECTED); `promotion: none`; research-only exploratory in-sample evidence.**

- Date: 2027-01-02 IST
- Baseline revision: `0c95565e32635a94c388812380924bc30df1c6cf`
- Pre-registration commit: `78da0399b03dd5003ee4335c8c5581e800412c56` (`docs/prd/2027-01-02-milestone-c-profit-ratchet-preregistration-prd.md`)
- Panel/window: corrected_nifty500, 2015-01-01..2026-12-14, 2961 sessions, ₹1,000,000
- Control: `GATE_RANK_NOVOL_PLUS_RETAIN` / `NOVOL25_RETAIN`
- Arm: `WIN-RATCHET-01` (profit-ratchet-rule@v1, rule spec SHA-256 `c31d2e31693ba365934a3a98cde7e5bc2ed276d27a283918f690adb316fc9695`)
- Payload SHA-256: `68f084d3a4b1c3fd446090008bc86a5c887ef2de2e7a27d40e7f820a9588e3a8`

## Plain-English summary

This experiment tested an asymmetric profit-ratchet exit. For a position that the unchanged control review still wants to hold in a sideways or rally market, once its peak adjusted close gain since entry reached at least +25%, the rule sold the whole target on the next open if the adjusted close fell back to or below half of that peak gain (floor = anchor * (1 + 0.50 * MFE)). Because the trigger is `close <= floor` with no lower bound, a post-peak round-trip loser whose close falls below the entry anchor also triggers once +25% peak gain was reached; positions that never reached +25% peak gain, mandatory exits/risk controls, and all other non-triggered control decisions stayed exactly control. Next-open payoff is not guaranteed because execution may fill at a different price after a gap or limit, or fail to fill. The rule never adds a symbol, never raises a weight, never trims partially, never uses leverage and never overrides mandatory events.

Pre-registered outcome: **REJECTED** — failed gates: `G3_DRAWDOWN_CEILING`, `G4_MATERIAL_IMPROVEMENT`, `G6_SPLITS`.

## Exact frozen rule

- After the unchanged `NOVOL25_RETAIN` review at decision close `t`, consider only symbols with positive control target weight in `B` that are already held in the reviewed sleeve (`book[s] > 0`); symbols not held and symbols control already dropped are untouched.
- Only regimes `sideways` and `rally` apply; `bear`, `unknown`, missing, malformed or other regimes return `B` unchanged.
- Mandatory-event symbols (`actions`, `locks`, `blocked`, `announced`, either side of `transfers`) on `t` are ineligible; malformed event containers fail the day closed.
- Entry anchor `A_s` is the adjusted open on the first `BUY` fill of an uninterrupted ownership episode after tracked quantity was zero; episodes reset on zero position or either side of transfers; per-sleeve sequential fill/transfer clocks preserve multi-sleeve fills and between-review transfer resets; missing/misaligned/non-finite/non-positive bars or unresolved corporate-action uncertainty days fail closed.
- Entry-anchored peak adjusted close gain `MFE = max(close[entry_day..t]) / A_s - 1`; trigger iff `MFE >= +0.25` exact (inclusive) and `close_t <= A_s * (1 + 0.50 * MFE)` exact float comparison (equality triggers, no epsilon).
- Every triggering symbol is removed entirely from `B`; all other weights and order remain unchanged; no additions, no weight increases, no partial trims, no redistribution. Multiple triggers in one review are all removed; missing/unavailable history fails closed to control behavior for that symbol/day.
- Frozen engine next-open execution, limits/cash/liquidity/capacity/transfer/action/lock/gap-mark rules and delivery fees are inherited unchanged.

### Post-review clarification (2027-01-02; rule, thresholds, gates and outcome unchanged)

- Once +25% peak gain occurred, the ratchet floor is at least `anchor * 1.125` at the threshold and rises with the peak, but the trigger comparison `close <= floor` has no lower bound: a later close below the entry anchor (a post-peak round-trip loser) also triggers the full exit (for example, anchor 100, peak 132, MFE 0.32, floor 116, close 90 triggers removal).
- The rule only sets the full-exit decision at decision close `t`; next-open execution may fill at a different price after a gap/limit or fail to fill, so realized payoff is not guaranteed and can be negative.
- This remains distinct from `EXIT_TRAIL20_LOSS_10`: it requires prior entry-anchored MFE `>= +25%`, applies only in `sideways`/`rally` to held control targets, and exits from the rising ratchet floor rather than a 20-session loss-return rule; positions that never reached +25% MFE are unchanged.

## Control parity

- Passed: **True**
- Context SHA-256: `70522dcaf25aea93d9b230417a3ecaf5aad59f100aad188c2d8a92e2889cc57e`
- Context data SHA-256: `23c9b89862a36d0675daec2a194874b65a1f38ad975327341d8089ce835f1e1f`

| Cost | NAV expected | NAV observed | Fills expected | Fills observed | Pass |
|---|---|---|---|---|---|
| 25 | `1f23f68574c31c74bf017b873342175f70c8241fa6cc182b25d68b93ef67f7b4` | `1f23f68574c31c74bf017b873342175f70c8241fa6cc182b25d68b93ef67f7b4` | `9e63e2e70f5b96a33f325ae05f4901a8814dd3068b7e8b15fef5952d649a88a4` | `9e63e2e70f5b96a33f325ae05f4901a8814dd3068b7e8b15fef5952d649a88a4` | yes |
| 50 | `843d8751b389526036ab868bd0ee8264215e431d5f652bb696e036f7a0283434` | `843d8751b389526036ab868bd0ee8264215e431d5f652bb696e036f7a0283434` | `1475a5a763917efe12b2ed1aaa67f16172d9c7daecbe9a350368cf4b0ef6c71b` | `1475a5a763917efe12b2ed1aaa67f16172d9c7daecbe9a350368cf4b0ef6c71b` | yes |

## Results (`control` vs `WIN-RATCHET-01` arm)

| Metric | 25 bps control | 25 bps arm | 25 delta | 50 bps control | 50 bps arm | 50 delta |
|---|---:|---:|---:|---:|---:|---:|
| Net CAGR % | 16.1770 | 15.9159 | -0.2612 | 14.2132 | 14.1433 | -0.0698 |
| Win rate % | 46.7410 | 47.0284 | 0.2874 | 44.9313 | 45.4855 | 0.5542 |
| Max DD % | 26.0717 | 26.1482 | 0.0764 | 27.3383 | 27.4671 | 0.1288 |
| Total return % | 500.3608 | 484.4261 | n/a | 389.6750 | 386.1085 | n/a |
| Expectancy ₹ | 3,410.9158 | 3,320.6873 | -90.2285 | 2,641.7376 | 2,613.9080 | -27.8296 |
| Profit factor | 1.6217 | 1.5988 | -0.0229 | 1.5422 | 1.5357 | -0.0065 |
| Sharpe (rf=0) | 0.9335 | 0.9255 | -0.0081 | 0.8391 | 0.8396 | 0.0005 |
| Sortino (rf=0) | 1.2821 | 1.2710 | -0.0112 | 1.1480 | 1.1503 | 0.0022 |
| Calmar | 0.6205 | 0.6087 | -0.0118 | 0.5199 | 0.5149 | -0.0050 |
| Fees ₹ | 846,527.5653 | 854,963.6663 | 8,436.1010 | 1,244,243.0272 | 1,266,830.6711 | 22,587.6439 |
| Turnover ₹ | 435,438,337.4900 | 438,992,346.0200 | 3,554,008.5300 | 375,650,704.2200 | 382,805,746.1000 | 7,155,041.8800 |
| Fills | 12,016 | 12,137 | 121.0000 | 11,989 | 12,148 | 159.0000 |
| Closed trades | 1,166 | 1,161 | -5.0000 | 1,164 | 1,174 | 10.0000 |
| Mean exposure % | 71.5737 | 71.2777 | -0.2960 | 71.5004 | 71.2513 | -0.2490 |
| Median exposure % | 80.6749 | 80.4186 | -0.2563 | 80.3991 | 80.3646 | -0.0345 |
| Max exposure % | 99.9128 | 99.9083 | n/a | 99.9183 | 99.9069 | n/a |
| Worst day % | -9.5673 | -9.4331 | 0.1343 | -9.5456 | -9.4463 | 0.0993 |
| CVaR-95 daily % | -2.8030 | -2.7966 | 0.0064 | -2.8035 | -2.7858 | 0.0177 |
| Largest losing trade ₹ | -193,286.6342 | -189,121.7120 | 4,164.9222 | -164,353.0040 | -161,602.7211 | 2,750.2829 |
| Largest winning trade ₹ | 372,373.4962 | 371,846.6554 | -526.8407 | 299,824.5472 | 300,695.3537 | 870.8064 |
| Recovery sessions | 413 | 411 | n/a | 426 | 426 | n/a |

### Split net CAGR % (arm minus control pp)

| Split | 25 bps control | 25 bps arm | 25 delta pp | 50 bps control | 50 bps arm | 50 delta pp |
|---|---:|---:|---:|---:|---:|---:|
| 2015_2020 | 8.5306 | 8.5596 | 0.0290 | 6.4718 | 6.3332 | -0.1386 |
| 2021_2026 | 24.4323 | 23.8378 | -0.5945 | 22.5886 | 22.5990 | 0.0104 |
| ex_2021 | 11.8578 | 11.7723 | -0.0855 | 10.0842 | 9.7971 | -0.2871 |

### Exposure-matched scaled control diagnostic (not tradeable)

| Cost | Scale k | Control CAGR % | Scaled control CAGR % | Arm CAGR % | Arm minus scaled pp | Arm minus control pp |
|---|---:|---:|---:|---:|---:|---:|
| 25 | 0.995865 | 16.1770 | 16.1128 | 15.9159 | -0.1970 | -0.2612 |
| 50 | 0.996517 | 14.2132 | 14.1668 | 14.1433 | -0.0234 | -0.0698 |

### Matched exit-event secondary diagnostic (not a gate)

| Cost | Horizon | Valid/total events | Skipped | Mean exited % | Mean peer basket % | Mean exited-minus-peer pp |
|---|---:|---:|---:|---:|---:|---:|
| 25 | 20 | 125/127 | 2 | -1.1433 | 0.8113 | -1.9546 |
| 25 | 60 | 118/127 | 9 | 1.9069 | 3.7709 | -1.8640 |
| 50 | 20 | 123/125 | 2 | -0.7835 | 0.8994 | -1.6829 |
| 50 | 60 | 117/125 | 8 | 2.9289 | 4.5678 | -1.6390 |

### Changed-path accounting

| Cost | Changed review days | Exit events | Distinct exited issuers | Extra/ missing fills | Modified fill keys | Changed fill days | Incremental buy ₹ | Incremental sell ₹ | Incremental fees ₹ |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 25 | 114 | 127 | 50 | 8348/8227 | 7441 | 2406 | 1,778,474.14 | 1,775,534.39 | 8,436.10 |
| 50 | 112 | 125 | 52 | 6725/6566 | 5887 | 2259 | 3,568,990.13 | 3,586,051.75 | 22,587.64 |

Rule counters (25 bps): {"anchor_unavailable": 20, "changed_days_2015_2020": 44, "changed_days_2021_2026": 70, "changed_days_by_year": {"2015": 13, "2016": 5, "2017": 9, "2018": 7, "2019": 5, "2020": 5, "2021": 6, "2022": 11, "2023": 4, "2024": 21, "2025": 10, "2026": 18}, "changed_days_sha256": "a4537a93e8f34da44f8adc4d0a5aca661b5b5254f29a0b1c8bcffd05b6fd0065", "changed_review_days": 114, "consumed_fills_by_sleeve": {"0": 2967, "10": 3032, "15": 3105, "5": 3022}, "distinct_exited_issuers": 50, "distinct_exited_symbols": 50, "episode_history_unavailable": 0, "exit_events": 127, "exited_events_by_half": {"2015_2020": 51, "2021_2026": 76}, "exited_events_by_issuer": {"INE002L01015": 1, "INE020B01018": 1, "INE039A01010": 4, "INE042A01014": 3, "INE049B01025": 4, "INE051B01021": 1, "INE053F01010": 1, "INE066P01011": 2, "INE069I01010": 3, "INE094A01015": 3, "INE095N01015": 2, "INE103A01014": 6, "INE118H01025": 8, "INE127D01025": 3, "INE139A01034": 3, "INE200A01026": 3, "INE205A01025": 4, "INE208A01029": 1, "INE245A01021": 3, "INE248A01017": 4, "INE280A01028": 2, "INE288B01029": 2, "INE290S01011": 4, "INE338I01027": 1, "INE343B01030": 1, "INE371A01025": 1, "INE371P01015": 1, "INE399G01023": 4, "INE424H01027": 1, "INE451A01017": 4, "INE465A01025": 4, "INE498L01015": 1, "INE509F01029": 1, "INE522D01027": 4, "INE531E01026": 4, "INE545A01016": 3, "INE548A01028": 2, "INE646L01027": 2, "INE670A01012": 1, "INE671H01015": 1, "INE732I01013": 3, "INE794A01010": 5, "INE819V01029": 2, "INE871C01038": 2, "INE933S01016": 2, "INE935N01012": 1, "INE944F01028": 3, "INE947Q01028": 2, "INE962Y01021": 2, "INE982J01020": 1}, "exited_events_by_year": {"2015": 15, "2016": 8, "2017": 9, "2018": 9, "2019": 5, "2020": 5, "2021": 6, "2022": 11, "2023": 4, "2024": 25, "2025": 10, "2026": 20}, "exited_symbol_days": 127, "exited_weight_sum": 10.499999999999988, "giveback_failed": 3796, "held_target_symbol_days": 18045, "mfe_failed": 14093, "multi_trigger_days": 11, "order_violations": 0, "processed_transfer_days_by_sleeve": {"0": 14, "10": 14, "15": 14, "5": 14}, "removed_unheld_violations": 0, "reviews": 2961, "skipped_bear": 735, "skipped_event_malformed": 0, "skipped_event_symbol": 9, "skipped_malformed_context": 0, "skipped_other_regime": 0, "skipped_unknown_day": 0, "skipped_unknown_regime": 0, "subset_violations": 0, "symbol_count_violations": 0, "transform_invariant_checks": 2961, "transform_violations": 0, "triggered_symbol_days": 127, "weight_increase_violations": 0, "weight_sum_checks": 2961, "weight_sum_violations": 0, "weight_violations": 0}

Rule counters (50 bps): {"anchor_unavailable": 19, "changed_days_2015_2020": 44, "changed_days_2021_2026": 68, "changed_days_by_year": {"2015": 13, "2016": 5, "2017": 9, "2018": 8, "2019": 4, "2020": 5, "2021": 5, "2022": 11, "2023": 4, "2024": 21, "2025": 10, "2026": 17}, "changed_days_sha256": "142a315379bcc0518d6045b749fa57b8e1ac27bfee6c971840e2b9e0d4cf4723", "changed_review_days": 112, "consumed_fills_by_sleeve": {"0": 2983, "10": 3031, "15": 3118, "5": 3005}, "distinct_exited_issuers": 52, "distinct_exited_symbols": 52, "episode_history_unavailable": 0, "exit_events": 125, "exited_events_by_half": {"2015_2020": 51, "2021_2026": 74}, "exited_events_by_issuer": {"INE020B01018": 1, "INE039A01010": 4, "INE042A01014": 3, "INE049B01025": 4, "INE04I401011": 1, "INE051B01021": 1, "INE053F01010": 1, "INE066P01011": 3, "INE069I01010": 3, "INE094A01015": 3, "INE095N01015": 2, "INE103A01014": 5, "INE118H01025": 8, "INE127D01025": 3, "INE139A01034": 3, "INE200A01026": 3, "INE205A01025": 3, "INE208A01029": 1, "INE245A01021": 2, "INE248A01017": 4, "INE280A01028": 2, "INE288B01029": 2, "INE290S01011": 4, "INE303R01014": 1, "INE338I01027": 1, "INE343B01030": 1, "INE371A01025": 1, "INE371P01015": 1, "INE399G01023": 4, "INE424H01027": 1, "INE451A01017": 3, "INE465A01025": 4, "INE498L01015": 2, "INE509F01029": 1, "INE522D01027": 4, "INE531E01026": 4, "INE545A01016": 3, "INE548A01028": 2, "INE646L01027": 1, "INE670A01012": 1, "INE671H01015": 1, "INE732I01013": 3, "INE749A01030": 1, "INE794A01010": 5, "INE819V01029": 1, "INE871C01038": 2, "INE933S01016": 2, "INE935N01012": 1, "INE944F01028": 3, "INE947Q01028": 2, "INE962Y01021": 2, "INE982J01020": 1}, "exited_events_by_year": {"2015": 15, "2016": 8, "2017": 9, "2018": 10, "2019": 4, "2020": 5, "2021": 5, "2022": 11, "2023": 5, "2024": 24, "2025": 10, "2026": 19}, "exited_symbol_days": 125, "exited_weight_sum": 10.249999999999986, "giveback_failed": 3807, "held_target_symbol_days": 18031, "mfe_failed": 14071, "multi_trigger_days": 11, "order_violations": 0, "processed_transfer_days_by_sleeve": {"0": 14, "10": 14, "15": 14, "5": 14}, "removed_unheld_violations": 0, "reviews": 2961, "skipped_bear": 735, "skipped_event_malformed": 0, "skipped_event_symbol": 9, "skipped_malformed_context": 0, "skipped_other_regime": 0, "skipped_unknown_day": 0, "skipped_unknown_regime": 0, "subset_violations": 0, "symbol_count_violations": 0, "transform_invariant_checks": 2961, "transform_violations": 0, "triggered_symbol_days": 125, "weight_increase_violations": 0, "weight_sum_checks": 2961, "weight_sum_violations": 0, "weight_violations": 0}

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

- Invariants by cost: `{"25": {"downstream_target_symbol_set_differences": 424, "max_target_names": 10, "max_target_weight": 0.1, "maximum_invested_pct": 99.90832796286841, "minimum_cash_inr": 5199.991746764303, "passed": true, "review_rows_checked": 2961, "transform_invariant_checks": 2961, "violations": [], "weight_sum_checks": 2961}, "50": {"downstream_target_symbol_set_differences": 363, "max_target_names": 10, "max_target_weight": 0.1, "maximum_invested_pct": 99.90686272450048, "minimum_cash_inr": 2720.158375005275, "passed": true, "review_rows_checked": 2961, "transform_invariant_checks": 2961, "violations": [], "weight_sum_checks": 2961}}`
- Causality probe: `{"decision": {"B": 0.1}, "future_perturbation_invariance": true, "prefix_invariance": true}`
- Read-only: `{"sentinel_before_sha256_present": false, "sentinel_present": false, "sentinel_unchanged": true, "wrote_to_data_root": false}`

## Honesty, multiplicity and caveats

- Multiplicity: `{"cumulative_track3_attempts_including_this": 4, "grid_searches": 0, "new_arms_this_preregistration": 1, "note": "single pre-registered arm, thresholds fixed a priori; no multiple-testing correction can turn an in-sample result into promotion", "p_values_claimed": false, "prior_track3_winner_holding_arms": ["WIN-HOLD-01", "WIN-PYR-01", "WIN-EXT-01"], "secondary_sensitivity_arms": 0}`
- exploratory in-sample reconstructed 2015-2026 corrected Nifty 500 panel; partial 2026 through December 14
- incomplete point-in-time membership and static October 2026 industry labels; partial retained corporate-action/lock evidence
- no walk-forward/out-of-sample or forward-paper validation; no cash-yield overlay (idle cash earns 0%)
- no leverage, derivatives, shorting or new symbols; actual invested exposure stays <=100% and cash >=0
- full target removal only after entry-anchored MFE >=+25% and at least 50% peak-gain giveback in sideways/rally; remaining weights/order unchanged
- entry-anchored episode tracking uses fills through decision close t open and aligned adjusted bars through t only; exits can change downstream fills indirectly

No promotion, default, scheduled-paper, shadow-tracker, broker, order, GTT or live change is authorized by this result. Any future promotion requires fresh out-of-sample/walk-forward or forward-paper validation, independent functional/domain and security/privacy/provenance reviews, and explicit owner approval.
