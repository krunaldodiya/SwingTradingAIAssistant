# WIN-CASH-01 — winner-priority cash rationing (Issue #638)

**Status: `TESTED_REJECTED` (REJECTED); `promotion: none`; research-only exploratory in-sample evidence.**

- Date: 2027-01-02 IST
- Baseline revision: `0c95565e32635a94c388812380924bc30df1c6cf`
- Pre-registration commit: `4ca5876018186c0900718369b569528a1d206b4e` (`docs/prd/2027-01-02-milestone-c-winner-priority-cash-preregistration-prd.md`)
- Panel/window: corrected_nifty500, 2015-01-01..2026-12-14, 2961 sessions, ₹1,000,000
- Control: `GATE_RANK_NOVOL_PLUS_RETAIN` / `NOVOL25_RETAIN`
- Arm: `WIN-CASH-01` (winner-priority-cash-rule@v1, rule spec SHA-256 `770d39b6afff74abcaebef0e0ce166003adae88ae1617dc3a91366c94736534a`)
- Payload SHA-256: `4a67416fb726c3f50927f732e2a564dfbfe36f46aa67c4dc3357d6203638da4c`

## Plain-English summary

On every sleeve review, this experiment left each review call's unchanged control target stock list and exact target weights untouched, but stable-reordered that target mapping so already-held positions whose adjusted close was strictly above their entry anchor came first, then all other held targets, then targets not currently held. Only when sleeve cash was insufficient to fund every requested buy at the next open could this change which orders received cash; when cash was ample, per-symbol fill quantities/prices/charges matched control, while after cash-clipped divergence downstream fills and later frozen-review target mappings could differ through the frozen engine. It never adds symbols, weights, cash or leverage and never overrides exits or mandatory events.

Pre-registered outcome: **REJECTED** — failed gates: `G3_DRAWDOWN_CEILING`, `G4_MATERIAL_IMPROVEMENT`, `G6_SPLITS`.

## Exact frozen rule

- For each reviewed sleeve at decision close `t`, start from the unchanged control target mapping `B` for that call; preserve `B`'s exact symbol set and identical float weight per symbol, and stable-partition `B`'s insertion order in all regimes.
- Bucket 1: held target (`book.get(s, 0) > 0`) with valid tracked uninterrupted episode anchor `A_s` (adjusted open on first BUY fill session), aligned valid adjusted close history from entry through `t`, no unresolved corporate-action uncertainty day in `[entry_day..t]`, not in a mandatory event on `t`, and entry-anchored open return `u_s(t) = adjusted_close_s(t)/A_s - 1 > 0` strictly.
- Bucket 2: every other held target (unprofitable `u_s <= 0` including `u == 0`, unavailable/uncertain anchor or history, mandatory-event-affected, missing tracking). Bucket 3: targets not currently held.
- Output order is `[bucket 1 in original B order] + [bucket 2 in original B order] + [bucket 3 in original B order]` with the exact same keys and weights; stable partition, no new sort keys or thresholds; missing-data fallback never errors and degrades to control order.
- Exact per-call invariants asserted against that call's input control `B` on every review: same target key set and count, identical float weight per symbol, unchanged target sum, max weight unchanged and `<= 0.10` sleeve, no additions/removals (2,961/2,961 checks per cost, zero violations); invested exposure `<= 100%`, cash `>= 0`.
- Frozen engine mechanism: `precommitted.plan` and `DeliveryExecution` reserve next-open buys in mapping insertion order (`reserve_by_rank=True`) against decision-close sleeve cash. When cash suffices for all requested buys, per-symbol fill quantities/prices/charges match control (fill append order can differ); after any cash-clipped divergence, later sells/quantities/fills and later frozen-review target mappings can also differ downstream. Mandatory exits/risk controls, limits, costs and next-open execution remain frozen engine behavior.
- Downstream cross-replay diagnostic: later frozen-review target mappings differed between control and arm replays on 360 (25 bps) and 341 (50 bps) reviews after book divergence; these are downstream consequences, not wrapper key/weight changes (per-call transform violations are zero at both costs).

## Control parity

- Passed: **True**
- Context SHA-256: `70522dcaf25aea93d9b230417a3ecaf5aad59f100aad188c2d8a92e2889cc57e`
- Context data SHA-256: `23c9b89862a36d0675daec2a194874b65a1f38ad975327341d8089ce835f1e1f`

| Cost | NAV expected | NAV observed | Fills expected | Fills observed | Pass |
|---|---|---|---|---|---|
| 25 | `1f23f68574c31c74bf017b873342175f70c8241fa6cc182b25d68b93ef67f7b4` | `1f23f68574c31c74bf017b873342175f70c8241fa6cc182b25d68b93ef67f7b4` | `9e63e2e70f5b96a33f325ae05f4901a8814dd3068b7e8b15fef5952d649a88a4` | `9e63e2e70f5b96a33f325ae05f4901a8814dd3068b7e8b15fef5952d649a88a4` | yes |
| 50 | `843d8751b389526036ab868bd0ee8264215e431d5f652bb696e036f7a0283434` | `843d8751b389526036ab868bd0ee8264215e431d5f652bb696e036f7a0283434` | `1475a5a763917efe12b2ed1aaa67f16172d9c7daecbe9a350368cf4b0ef6c71b` | `1475a5a763917efe12b2ed1aaa67f16172d9c7daecbe9a350368cf4b0ef6c71b` | yes |

## Results (`control` vs `WIN-CASH-01` arm)

| Metric | 25 bps control | 25 bps arm | 25 delta | 50 bps control | 50 bps arm | 50 delta |
|---|---:|---:|---:|---:|---:|---:|
| Net CAGR % | 16.1770 | 16.5555 | 0.3784 | 14.2132 | 14.0690 | -0.1442 |
| Win rate % | 46.7410 | 47.1552 | 0.4142 | 44.9313 | 45.0862 | 0.1549 |
| Max DD % | 26.0717 | 26.7198 | 0.6481 | 27.3383 | 27.6575 | 0.3192 |
| Total return % | 500.3608 | 524.1584 | n/a | 389.6750 | 382.3377 | n/a |
| Expectancy ₹ | 3,410.9158 | 3,617.2645 | 206.3487 | 2,641.7376 | 2,597.7086 | -44.0291 |
| Profit factor | 1.6217 | 1.6651 | 0.0434 | 1.5422 | 1.5330 | -0.0092 |
| Sharpe (rf=0) | 0.9335 | 0.9545 | 0.0210 | 0.8391 | 0.8333 | -0.0058 |
| Sortino (rf=0) | 1.2821 | 1.3120 | 0.0299 | 1.1480 | 1.1389 | -0.0091 |
| Calmar | 0.6205 | 0.6196 | -0.0009 | 0.5199 | 0.5087 | -0.0112 |
| Fees ₹ | 846,527.5653 | 862,097.5266 | 15,569.9613 | 1,244,243.0272 | 1,259,731.2499 | 15,488.2227 |
| Turnover ₹ | 435,438,337.4900 | 448,224,801.6600 | 12,786,464.1700 | 375,650,704.2200 | 380,923,702.2000 | 5,272,997.9800 |
| Fills | 12,016 | 12,057 | 41.0000 | 11,989 | 12,090 | 101.0000 |
| Closed trades | 1,166 | 1,160 | -6.0000 | 1,164 | 1,160 | -4.0000 |
| Mean exposure % | 71.5737 | 71.4544 | -0.1193 | 71.5004 | 71.3758 | -0.1245 |
| Median exposure % | 80.6749 | 80.3142 | -0.3607 | 80.3991 | 80.1635 | -0.2356 |
| Max exposure % | 99.9128 | 99.9296 | n/a | 99.9183 | 99.9757 | n/a |
| Worst day % | -9.5673 | -9.5803 | -0.0130 | -9.5456 | -9.6306 | -0.0850 |
| CVaR-95 daily % | -2.8030 | -2.7920 | 0.0110 | -2.8035 | -2.8060 | -0.0025 |
| Largest losing trade ₹ | -193,286.6342 | -183,992.1505 | 9,294.4837 | -164,353.0040 | -155,637.7916 | 8,715.2124 |
| Largest winning trade ₹ | 372,373.4962 | 375,359.8139 | 2,986.3177 | 299,824.5472 | 297,876.5080 | -1,948.0392 |
| Recovery sessions | 413 | 417 | n/a | 426 | 700 | n/a |

### Split net CAGR % (arm minus control pp)

| Split | 25 bps control | 25 bps arm | 25 delta pp | 50 bps control | 50 bps arm | 50 delta pp |
|---|---:|---:|---:|---:|---:|---:|
| 2015_2020 | 8.5306 | 8.7030 | 0.1724 | 6.4718 | 6.0777 | -0.3941 |
| 2021_2026 | 24.4323 | 25.0474 | 0.6151 | 22.5886 | 22.7361 | 0.1475 |
| ex_2021 | 11.8578 | 12.3191 | 0.4613 | 10.0842 | 9.4370 | -0.6471 |

### Exposure-matched scaled control diagnostic (not tradeable)

| Cost | Scale k | Control CAGR % | Scaled control CAGR % | Arm CAGR % | Arm minus scaled pp | Arm minus control pp |
|---|---:|---:|---:|---:|---:|---:|
| 25 | 0.998333 | 16.1770 | 16.1512 | 16.5555 | +0.4043 | +0.3784 |
| 50 | 0.998259 | 14.2132 | 14.1900 | 14.0690 | -0.1210 | -0.1442 |

### Filled-vs-clipped symbol outcomes (descriptive, not a gate)

| Cost | Changed cash-clipped reviews | Symbol rows | Status transitions | Forward rows valid/skipped | Mean increased % | Mean decreased % | Spread pp |
|---|---:|---:|---|---:|---:|---:|---:|
| 25 | 2146 | 8126 | FULL->FULL=3292, FULL->NONE=70, FULL->NOT_REQUESTED=337, FULL->PARTIAL=372, NONE->FULL=182, NONE->NONE=903, NONE->NOT_REQUESTED=274, NONE->PARTIAL=196, NOT_REQUESTED->FULL=440, NOT_REQUESTED->NONE=123, NOT_REQUESTED->PARTIAL=166, PARTIAL->FULL=263, PARTIAL->NONE=320, PARTIAL->NOT_REQUESTED=183, PARTIAL->PARTIAL=1005 | 5569/107 | 1.2022 | 1.4942 | -0.2920 |
| 50 | 2101 | 7972 | FULL->FULL=3239, FULL->NONE=71, FULL->NOT_REQUESTED=325, FULL->PARTIAL=372, NONE->FULL=165, NONE->NONE=906, NONE->NOT_REQUESTED=242, NONE->PARTIAL=222, NOT_REQUESTED->FULL=446, NOT_REQUESTED->NONE=97, NOT_REQUESTED->PARTIAL=154, PARTIAL->FULL=263, PARTIAL->NONE=287, PARTIAL->NOT_REQUESTED=194, PARTIAL->PARTIAL=989 | 5442/115 | 1.1159 | 1.7071 | -0.5912 |

Bucket reserved-share detail (25 bps): {"1": {"distinct_symbols": 275, "incremental_reserved_notional_inr": 13886985.509999998, "incremental_reserved_shares": 28428, "notional_skipped_rows": 0, "requested_shares_arm": 171799, "requested_shares_control": 183288, "reserved_notional_arm_inr": 72736111.64999993, "reserved_notional_control_inr": 58849126.13999996, "reserved_shares_arm": 159921, "reserved_shares_control": 131493, "symbol_days": 2032}, "2": {"distinct_symbols": 260, "incremental_reserved_notional_inr": 11767337.009999992, "incremental_reserved_shares": 26810, "notional_skipped_rows": 0, "requested_shares_arm": 152504, "requested_shares_control": 145859, "reserved_notional_arm_inr": 59759641.87999998, "reserved_notional_control_inr": 47992304.87000002, "reserved_shares_arm": 127682, "reserved_shares_control": 100872, "symbol_days": 1484}, "3": {"distinct_symbols": 395, "incremental_reserved_notional_inr": -11729877.460000003, "incremental_reserved_shares": -25249, "notional_skipped_rows": 0, "requested_shares_arm": 646243, "requested_shares_control": 600901, "reserved_notional_arm_inr": 118495658.00000022, "reserved_notional_control_inr": 130225535.45999989, "reserved_shares_arm": 272561, "reserved_shares_control": 297810, "symbol_days": 4397}, "unmapped": {"distinct_symbols": 103, "incremental_reserved_notional_inr": -7277718.95, "incremental_reserved_shares": -13219, "notional_skipped_rows": 0, "requested_shares_arm": 0, "requested_shares_control": 28010, "reserved_notional_arm_inr": 0.0, "reserved_notional_control_inr": 7277718.95, "reserved_shares_arm": 0, "reserved_shares_control": 13219, "symbol_days": 213}}

Bucket reserved-share detail (50 bps): {"1": {"distinct_symbols": 275, "incremental_reserved_notional_inr": 10805567.950000014, "incremental_reserved_shares": 27603, "notional_skipped_rows": 0, "requested_shares_arm": 151387, "requested_shares_control": 161145, "reserved_notional_arm_inr": 60955346.459999956, "reserved_notional_control_inr": 50149778.50999997, "reserved_shares_arm": 138139, "reserved_shares_control": 110536, "symbol_days": 2067}, "2": {"distinct_symbols": 261, "incremental_reserved_notional_inr": 7375500.600000009, "incremental_reserved_shares": 20431, "notional_skipped_rows": 0, "requested_shares_arm": 132955, "requested_shares_control": 126408, "reserved_notional_arm_inr": 49490647.489999995, "reserved_notional_control_inr": 42115146.89, "reserved_shares_arm": 110903, "reserved_shares_control": 90472, "symbol_days": 1463}, "3": {"distinct_symbols": 393, "incremental_reserved_notional_inr": -11469802.50999999, "incremental_reserved_shares": -27814, "notional_skipped_rows": 0, "requested_shares_arm": 548240, "requested_shares_control": 517783, "reserved_notional_arm_inr": 100679798.82000014, "reserved_notional_control_inr": 112149601.32999988, "reserved_shares_arm": 232325, "reserved_shares_control": 260139, "symbol_days": 4264}, "unmapped": {"distinct_symbols": 97, "incremental_reserved_notional_inr": -3492575.25, "incremental_reserved_shares": -5467, "notional_skipped_rows": 0, "requested_shares_arm": 0, "requested_shares_control": 16995, "reserved_notional_arm_inr": 0.0, "reserved_notional_control_inr": 3492575.25, "reserved_shares_arm": 0, "reserved_shares_control": 5467, "symbol_days": 178}}

### Changed-path accounting

| Cost | Order-changed days | Changed cash-clipped days | Changed fill days | Changed review days | Distinct changed symbols | Extra/ missing fills | Modified fill keys | Changed fill days | Incremental buy ₹ | Incremental sell ₹ | Incremental fees ₹ |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 25 | 2821 | 2146 | 2129 | 2146 | 376 | 8607/8566 | 7338 | 2438 | 6,302,649.10 | 6,483,815.07 | 15,569.96 |
| 50 | 2818 | 2101 | 2083 | 2101 | 371 | 8347/8246 | 7078 | 2377 | 2,580,107.07 | 2,692,890.91 | 15,488.22 |

Rule counters (25 bps): {"anchor_unavailable_symbol_days": 78, "bucket1_symbol_days": 15294, "bucket2_symbol_days": 8948, "bucket3_symbol_days": 5346, "consumed_fills_by_sleeve": {"0": 2951, "10": 2997, "15": 3094, "5": 3003}, "event_symbol_days": 18, "history_unavailable_symbol_days": 0, "order_changed_2015_2020": 1389, "order_changed_2021_2026": 1406, "order_changed_days_by_year": {"2015": 228, "2016": 241, "2017": 241, "2018": 210, "2019": 238, "2020": 231, "2021": 236, "2022": 238, "2023": 234, "2024": 242, "2025": 233, "2026": 223}, "order_changed_days_sha256": "e9dde44070b2ac78b086c5f10ed82614836926bfc09e64478d4f02f816c8d7b1", "order_changed_review_days": 2795, "order_changed_reviews": 2795, "processed_transfer_days_by_sleeve": {"0": 14, "10": 14, "15": 14, "5": 14}, "reorder_invariant_checks": 2961, "reorder_violations": 0, "reviews": 2961, "set_equality_checks": 2961, "set_violations": 0, "skipped_event_malformed": 0, "skipped_malformed_context": 0, "skipped_unknown_day": 0, "unprofitable_symbol_days": 8852, "weight_equality_checks": 2961, "weight_sum_checks": 2961, "weight_sum_violations": 0, "weight_violations": 0}

Rule counters (50 bps): {"anchor_unavailable_symbol_days": 68, "bucket1_symbol_days": 15320, "bucket2_symbol_days": 8934, "bucket3_symbol_days": 5334, "consumed_fills_by_sleeve": {"0": 2972, "10": 3026, "15": 3055, "5": 3025}, "event_symbol_days": 18, "history_unavailable_symbol_days": 0, "order_changed_2015_2020": 1387, "order_changed_2021_2026": 1403, "order_changed_days_by_year": {"2015": 227, "2016": 239, "2017": 241, "2018": 208, "2019": 238, "2020": 234, "2021": 236, "2022": 238, "2023": 235, "2024": 239, "2025": 232, "2026": 223}, "order_changed_days_sha256": "224a0f04117d8d8ee09517ba0cc0f38d05816cd035a7efb0c2f02059d73caee7", "order_changed_review_days": 2790, "order_changed_reviews": 2790, "processed_transfer_days_by_sleeve": {"0": 14, "10": 14, "15": 14, "5": 14}, "reorder_invariant_checks": 2961, "reorder_violations": 0, "reviews": 2961, "set_equality_checks": 2961, "set_violations": 0, "skipped_event_malformed": 0, "skipped_malformed_context": 0, "skipped_unknown_day": 0, "unprofitable_symbol_days": 8848, "weight_equality_checks": 2961, "weight_sum_checks": 2961, "weight_sum_violations": 0, "weight_violations": 0}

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

- Per-call pre/post reorder checks: 25 bps=2961 (violations `[]`); 50 bps=2961 (violations `[]`).
- Downstream cross-replay target-set differences: 25 bps=360; 50 bps=341 (book-divergence diagnostic; not wrapper key/weight changes).
- Invariants by cost: `{"25": {"downstream_target_set_differences": 360, "downstream_target_weight_differences": 360, "max_target_names": 10, "max_target_weight": 0.1, "maximum_invested_pct": 99.92962344374287, "minimum_cash_inr": 2062.5611766896386, "passed": true, "review_rows_checked": 2961, "set_equality_checks": 2961, "synthetic_no_leverage_cash_clip_passed": true, "target_set_mismatches": 0, "target_weight_mismatches": 0, "transform_invariant_checks": 2961, "violations": [], "weight_equality_checks": 2961, "weight_sum_checks": 2961}, "50": {"downstream_target_set_differences": 341, "downstream_target_weight_differences": 341, "max_target_names": 10, "max_target_weight": 0.1, "maximum_invested_pct": 99.97570869510406, "minimum_cash_inr": 626.6502134458951, "passed": true, "review_rows_checked": 2961, "set_equality_checks": 2961, "synthetic_no_leverage_cash_clip_passed": true, "target_set_mismatches": 0, "target_weight_mismatches": 0, "transform_invariant_checks": 2961, "violations": [], "weight_equality_checks": 2961, "weight_sum_checks": 2961}}`
- Causality probe: `{"decision": {"L1": 0.1, "N1": 0.1, "N2": 0.1, "W1": 0.1}, "decision_order": ["W1", "L1", "N1", "N2"], "deterministic_repeat": true, "expected_order": ["W1", "L1", "N1", "N2"], "future_fill_invariance": true, "future_perturbation_invariance": true, "malformed_event_control_order": true, "missing_history_bucket2_safe": true, "prefix_invariance": true}`
- Synthetic probes: `{"cash_clip_no_leverage": {"ample_cash_reservation_order_follows_weights": true, "ample_cash_same_quantities": true, "passed": true, "scarce_cash_changes_priority": true, "scarce_cash_no_sells": true, "scarce_cash_within_budget": true, "weights_preserved": true, "whole_shares": true}}`
- Read-only: `{"sentinel_before_sha256_present": false, "sentinel_present": false, "sentinel_unchanged": true, "wrote_to_data_root": false}`

## Honesty, multiplicity and caveats

- Audit correction: Audit-code correction and report-wording clarification after initial run: fixed cross-replay invariant and sample-floor accounting and order-sensitive causality-probe comparisons, and clarified that only each call's input control mapping B has identical keys/weights while downstream review mappings can diverge after book changes; frozen WIN-CASH-01 rule, thresholds and gates unchanged; deterministic reruns reproduced identical control and arm NAV/fills hashes and headline metrics
- Multiplicity: `{"cumulative_track3_attempts_including_this": 5, "grid_searches": 0, "new_arms_this_preregistration": 1, "note": "single pre-registered arm, thresholds fixed a priori; no multiple-testing correction can turn an in-sample result into promotion", "p_values_claimed": false, "prior_track3_winner_holding_arms": ["WIN-HOLD-01", "WIN-PYR-01", "WIN-EXT-01", "WIN-RATCHET-01"], "secondary_sensitivity_arms": 0}`
- exploratory in-sample reconstructed 2015-2026 corrected Nifty 500 panel; partial 2026 through December 14
- incomplete point-in-time membership and static October 2026 industry labels; partial retained corporate-action/lock evidence
- no walk-forward/out-of-sample or forward-paper validation; no cash-yield overlay (idle cash earns 0%)
- wrapper preserves each review call's unchanged control target B key set and identical float weight per symbol; only that mapping's insertion order changes
- effect only through frozen next-open whole-share cash reservation/clipping; downstream book/cash divergence can change later sells, quantities, fills and later frozen-review target mappings (reported as downstream diagnostics)
- when decision-close sleeve cash suffices for all requested buys, per-symbol fill quantities/prices/charges match control; fill append order can differ
- entry-anchored episode tracking uses fills through decision close t open and aligned adjusted bars through t only

No promotion, default, scheduled-paper, shadow-tracker, broker, order, GTT or live change is authorized by this result. Any future promotion requires fresh out-of-sample/walk-forward or forward-paper validation, independent functional/domain and security/privacy/provenance reviews, and explicit owner approval.

