# METHOD-02 — turnover-matched random-entry twins (Issue #654)

**Status: preserved exploratory aggregate evidence only; `promotion: none`; no strategy/default/live change.**

This report preserves the retained read-only METHOD-02 audit from the #654 issue receipt. The aggregate JSON is copied byte-for-byte as [`method_02_v1.json`](method_02_v1.json); no inputs, results, or caveats were invented or altered. The retained JSON's `0/999` counts and `p=0.001` fields compare fast fractional-engine twins with exact-engine controls and are **not fair same-engine inference**; this report instead reports like-for-like maxima against schedule-matched fast controls and exposes the schedule mismatches. The study is a diagnostic on the corrected Nifty 500 Rotation-4 panel (`2015-01-01..2026-12-14`, `2,961` sessions, `₹10,00,000`) and remains exploratory, not promotion-grade confirmatory proof.

## Provenance and retained-run limits

- Retained aggregate schema: `method-02-churn-twin-audit@v1`; generated `2026-12-30T05:06:03.481893+00:00`.
- Retained run repository revision: `d80de669f4f0e2978a5bec642bacd25164fe5805` (clean working tree at generation).
- Preserved JSON SHA-256: `fb3ff0629724e7f27474cebb5fd7d463ddfd1acc14f82fb4a03fee35e39dfb84` (38,419 bytes, mode `0644`).
- Original read-only runner script SHA-256: `9482d0e0094ed18d6a7bd64f4271cc438b3990d1f90e98b695eb0ecf0d828cde` (not committed; see limit below).
- Companion scratch reference script SHA-256: `77322bb16e85a31f1bb36cc506365fdee7cddf4fa4117a7ef6783af9e4ab6f84`; reference JSON SHA-256: `ed57faf7a03ebac7f1f90f1faf2a9c7233b82b83fd16657672726066e007a8b6`.
- Scratch panel snapshot SHA-256: `587608f976d413b3b5c13073f28ce89da2c338fe6571df1a5711f3595af357de`; snapshot metadata SHA-256: `91bd35c115d4f06c34e2c250a0831548be220aaeac89118bb72d53d9ccb57a2a`.
- Corrected context SHA-256: `70522dcaf25aea93d9b230417a3ecaf5aad59f100aad188c2d8a92e2889cc57e`; data content SHA-256: `23c9b89862a36d0675daec2a194874b65a1f38ad975327341d8089ce835f1e1f`.
- **Explicit reproducibility limit:** the retained aggregate JSON is committed unchanged and can be deterministically validated by [`test_method_02_evidence.py`](../../tests/historical_evaluation/test_method_02_evidence.py) without private paths, raw data, or account details. A fresh full 999-twin re-execution is not standalone from Git alone: the original scratch runner depended on local absolute paths, a scratch Polars snapshot, and a scratch-only companion reference script. Those raw/scratch dependencies are intentionally not committed. The preserved aggregate evidence and its discrepancies/limitations are therefore reproducible as a checked artifact, not as a one-command fresh study rerun.
- Sanitization: the retained JSON contains aggregate metrics, public market identifiers/counts and hashes only; it contains no private paths, raw price rows, credentials, or account details.

## Preserved design and settings

- **Window/capital:** `2015-01-01..2026-12-14`, `2,961` sessions, `₹10,00,000`, corrected Nifty 500 Rotation-4 panel; partial 2026 is included only as part of the frozen window.
- **Seed schedule:** deterministic integer range `1..999` (`999` seeds), NumPy RNG seed `20261230`; same event mapping is shared by gross/25/50 twin simulations. `999/999` seeds valid, `0` blocked.
- **Strata:** trailing 60-session median traded value (`close * volume`) quintile × trailing 60-session population standard deviation of daily adjusted-close returns quintile; mid-rank percentiles computed daily over as-of eligible ranked symbols with 60 valid observations and no uncertain corporate-action span; bucket `floor(5*p)` capped at `4`; `25` strata.
- **Caps:** static Industry cap `<= 2` selected names per sleeve; no duplicate issuer within a sleeve; per-name target weight `<= 10%` of sleeve; static October 2026 Industry labels are a proxy because dated point-in-time industry membership is unavailable.
- **Eligibility/common masks:** full eligible daily-ranking symbols `735`; randomized twin candidate universe `463` with valid static industry/issuer labels; replay-safe static mask `598`; static excluded `137`. The exact common-mask control applies the same `598`-symbol mask to base breadth orders and NOVOL active ranking.
- **Infeasibility treatment:** exact-stratum draw first; deterministic nearest-Chebyshev widening when no feasible exact-stratum candidate exists; warm-up without 60-session history retains control identity; if no feasible identity exists and control identity cannot satisfy duplicate/caps, the new-entry episode stays in cash and is counted. Mapping totals: `5,129` new-entry events; `85,557` fallback events (`999` seeds with fallback; `84` warm-up fallback events); `4,526,954` exact-stratum seed draws; `493,130` widened draws; `18,230` skipped new-entry seed events (`999` seeds affected); `4,899` changed events; `0` missing-incumbent maps; candidate pool min/median/max/mean `0 / 4 / 20 / 4.56808722`.
- **Execution treatment:** twins mirror the exact `NOVOL25_RETAIN` target-weight/retention schedule and review calendar, preserving incumbents and randomizing only new-entry identities. Trades execute fractionally at next open with a `2%` no-trade buffer, `close*1.03` buy limit, cash reserved at decision close from close cash only (no same-day sale-proceeds reuse), and open-missing orders unfilled. Missing adjusted closes are deterministically carried forward from the last valid mark.
- **Cost model:** fast engine uses the exact control arm's realized fee/turnover ratio as a proportional per-turnover rate: `25` arm fee rate `0.00194408` (`19.440814` bps/turnover) and `50` arm `0.00331223` (`33.122340` bps/turnover); gross arm fee rate `0`. The `25/50` labels are the exact delivery-tariff and tariff-plus-25-bps stress arms, not flat `25/50 bps`. Fast-engine validation and control discrepancies are reported below before twin inference.
- **Retained null/p-value fields (not fair same-engine inference):** the retained JSON stores `p = (1 + count(twin >= control)) / (1 + valid_twins)` on valid twins with minimum nonzero resolution `1/(1+999) = 0.001`, comparing **fast fractional-engine twins** with **exact-engine** full/common-mask controls. Those fields are preserved byte-for-byte in the aggregate artifact, but the comparison mixes fast-vs-exact engine differences (and, for 50/gross, schedule differences) with twin identity risk, so the `0/999` counts and `p=0.001` values are not a fair same-engine test or significance evidence. No same-engine p-values are derived or claimed.

## Exact control checks and drift result

The exact `NOVOL25_RETAIN` control parity checks passed at both costs, with observed hashes equal to the repository reference hashes in [`reference_parity_runner.py`](reference_parity_runner.py):

| Control/cost | NAV SHA-256 | Fills SHA-256 | Parity result |
|---|---|---|---|
| `NOVOL25_RETAIN` 25 | `1f23f68574c31c74bf017b873342175f70c8241fa6cc182b25d68b93ef67f7b4` | `9e63e2e70f5b96a33f325ae05f4901a8814dd3068b7e8b15fef5952d649a88a4` | pass |
| `NOVOL25_RETAIN` 50 | `843d8751b389526036ab868bd0ee8264215e431d5f652bb696e036f7a0283434` | `1475a5a763917efe12b2ed1aaa67f16172d9c7daecbe9a350368cf4b0ef6c71b` | pass |

No unexplained exact-control drift was found. Exact control metrics in the retained artifact:

| Control | Ending equity ₹ | Net CAGR % | Max DD % | Fees ₹ | Turnover ₹ | Fills | Recovery sessions |
|---|---:|---:|---:|---:|---:|---:|---:|
| `NOVOL25_RETAIN` 25 | 6,003,607.614709 | 16.177030 | 26.071724 | 846,527.565291 | 435,438,337.489999 | 12,016 | 413 |
| `NOVOL25_RETAIN` 50 | 4,896,749.822832 | 14.213170 | 27.338316 | 1,244,243.027168 | 375,650,704.220000 | 11,989 | 426 |
| `NOVOL25_RETAIN` gross | 9,080,195.590000 | 20.268570 | 23.345577 | 0.000000 | 592,278,278.129996 | 12,079 | 286 |

The exact gross control has no fee cost and is not a trading promotion. Common-mask exact controls differ from the full eligible controls:

| Cost | Full CAGR % | Common-mask CAGR % | Full minus mask pp | Full minus mask fees ₹ | Full minus mask turnover ₹ | Masked fills |
|---|---:|---:|---:|---:|---:|---:|
| 25 | 16.177030 | 17.243446 | -1.066416 | 6,436.246766 | -5,806,808.450001 | 11,487 |
| 50 | 14.213170 | 15.359857 | -1.146687 | -25,907.384405 | -15,032,835.669999 | 11,494 |

## Approximate fast engine vs exact control (preserved discrepancies)

The fast fractional engine is an approximation to the exact whole-share/liquidity/tariff engine, not an exact implementation. The retained validation shows material but bounded differences; these are preserved rather than smoothed away:

| Cost/arm | Exact CAGR % | Fast CAGR % | CAGR diff pp | Exact ending ₹ | Fast ending ₹ | Ending diff ₹ | Exact fees ₹ | Fast fees ₹ | Fees diff ₹ | Exact turnover ₹ | Fast turnover ₹ | Fast/exact turnover ratio |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 25 bps | 16.177030 | 15.434132 | -0.742898 | 6,003,607.614709 | 5,560,446.001052 | -443,161.613657 | 846,527.565291 | 757,164.025548 | -89,363.539743 | 435,438,337.489999 | 389,471,362.788446 | 0.89443517 |
| 50 bps | 14.213170 | 13.332650 | -0.880520 | 4,896,749.822832 | 4,464,066.315397 | -432,683.507435 | 1,244,243.027168 | 1,103,689.238416 | -140,553.788752 | 375,650,704.220000 | 333,215,963.921974 | 0.88703671 |
| Gross | 20.268570 | 18.605105 | -1.663465 | 9,080,195.590000 | 7,687,613.851975 | -1,392,581.738025 | 0.000000 | 0.000000 | 0.000000 | 592,278,278.129996 | 488,684,842.268308 | 0.82509331 |

Additional fast-vs-exact evidence:

| Cost/arm | Daily return corr | Tracking error % | Max abs daily diff % | Mean daily diff % | Exact mean exposure % | Fast mean exposure % | Exposure diff pp | Fast mean cash exposure % |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 25 bps | 0.98061978 | 3.656216 | 2.195625 | -0.003455 | 71.573721 | 75.381845 | +3.808124 | 24.618155 |
| 50 bps | 0.98035533 | 3.679200 | 2.095635 | -0.004010 | 71.500352 | 75.600576 | +4.100224 | 24.399424 |
| Gross | 0.98089450 | 3.611256 | 2.216810 | -0.006431 | not reconstructed in retained artifact | 75.064373 | not available | 24.935627 |

Schedule-scope discrepancy: exact review schedules differ between cost arms (`25` vs `50`: `303` differing days / `679` differing symbol weights; `25` vs gross: `282` days / `606` weights). Fast `25`/`50` validation controls use their matching exact schedule, but fast gross validation and all twin simulations use the `25`-bps review schedule; the 50-bps and gross twin/control comparisons therefore carry this small schedule mismatch in addition to fractional-execution differences. In particular, the `50` decomposition/control-comparison fast control (run on the shared 25-bps schedule) has CAGR `13.204371%`, ending equity `4,404,040.990445`, net P&L `3,404,040.990445`, fees `1,103,027.937810`, turnover `333,016,309.969310` and mean exposure `75.615336%`, whereas the exact-schedule 50-bps fast validation control has CAGR `13.332650%`, ending equity `4,464,066.315397`, fees `1,103,689.238416`, turnover `333,215,963.921974` and mean exposure `75.600576%`. Review digests: `25` `dc0012a04504b05d910207da8b5e99c0c04725aef4c8cadc1f502ecf62f4c47d`, `50` `db97d689a9a0239c8417e54c3c9a79906d82b1c2598ae9d67cb7de2e6db70444`, gross `96561584adfc744986f7693a927d21091ecef02a1cd4947db39e19f943c49cff`.

## Like-for-like fast maxima and schedule-mismatch disclosure

The retained JSON's `method_02.results.{25,50}.p_values` and `count_twins_at_least_as_good: 0` / `p_value: 0.001` fields compare **fast fractional-engine twins** against **exact-engine controls** (`net_cagr_vs_full_exact_control`, `net_cagr_vs_common_mask_control`, `gross_cagr_vs_full_exact_control`), not against a same-engine control. They are therefore confounded by the fast-vs-exact implementation gap (`-0.742898 / -0.880520 / -1.663465 pp` CAGR at 25/50/gross) and, for the 50/gross arms, schedule differences; they are **not fair same-engine inference** and are not used as significance tests. No same-engine p-values or significance claims are made. All retained fields remain byte-for-byte in `method_02_v1.json` (SHA-256 `fb3ff0629724e7f27474cebb5fd7d463ddfd1acc14f82fb4a03fee35e39dfb84`; `repo_head` `d80de669f4f0e2978a5bec642bacd25164fe5805`, parity passed; source/context hashes and all values below cross-checked against the retained JSON).

The like-for-like comparison available from aggregate evidence is the maximum twin CAGR versus the matched fast-engine control on the same retained schedule:

| Arm | Twin max CAGR % | Matched fast control CAGR % | Schedule / provenance | Max minus fast control pp |
|---|---:|---:|---|---:|
| 25 bps net | 15.570345 | 15.434132 | 25-bps review schedule; matches `control_comparisons.fast_control_cagr_pct`, `fast_engine_validation.cost_25_bps.fast_cagr_pct` and decomposition control ending equity `5,560,446.001052` | +0.136213 |
| 50 bps net | 13.250242 | 13.204371 | shared 25-bps review schedule; matches `control_comparisons.fast_control_cagr_pct` and decomposition control ending equity `4,404,040.990445` (net P&L `3,404,040.990445`) | +0.045871 |
| Gross | 18.951130 | 18.605105 | shared 25-bps review schedule per preserved report; matches `fast_engine_validation.gross_control.fast_cagr_pct`; the same gross twin set appears identically under both `results.25` and `results.50` | +0.346025 |

At least one twin beats the matched fast control in each reported arm (`25` net, `50` net on its shared 25-bps schedule, and gross): each row's aggregate maximum exceeds the matched fast-control CAGR. However, the retained artifact contains only aggregate summary statistics (min/p5/p25/p50/p75/p95/max/mean/std), not per-seed outcomes, so the exact count of twins at or above the matched fast control is not derivable from the aggregate evidence; the rows do not show how many twins beat it. No same-engine tail count or p-value is invented, and no statistical significance is claimed.

Schedule mismatch exposed:

- Exact review schedules differ: `25` vs `50` = `303` differing days / `679` differing symbol weights; `25` vs gross = `282` differing days / `606` differing symbol weights. Exact digests: `25` `dc0012a04504b05d910207da8b5e99c0c04725aef4c8cadc1f502ecf62f4c47d`, `50` `db97d689a9a0239c8417e54c3c9a79906d82b1c2598ae9d67cb7de2e6db70444`, gross `96561584adfc744986f7693a927d21091ecef02a1cd4947db39e19f943c49cff`.
- All twin simulations and the gross fast validation use the **25-bps review schedule**, while the exact 50 and exact gross controls use their own different schedules. Thus the 50 net comparison is like-for-like fast-vs-fast on the shared 25-bps schedule (`13.250242%` max vs `13.204371%` control), but the **exact-50-schedule fast validation control is `13.332650%`** (`4,464,066.315397` ending equity, `3,464,066.315397` net P&L), `0.128279 pp` above the shared-schedule fast control; the 50 twin max is `-0.082408 pp` below that exact-schedule fast control and `-0.962928 pp` below the exact 50 control (`14.213170%`). The shared-schedule fast 50 decomposition differs from exact-schedule fast validation by `₹60,025.324952` ending equity, `₹199,653.952664` turnover and `-0.014760 pp` mean exposure. No 50-schedule twin run exists in the retained artifact.
- The gross twin/fast-gross validation schedule (`25`) also differs from the exact gross control's schedule (`282` days / `606` weights): gross twin max `18.951130%` is `+0.346025 pp` above matched fast gross control `18.605105%`, but `-1.317440 pp` below exact gross control `20.268570%`. The JSON stores exact review digests/diffs and 50 fast-control values, but no per-run schedule digest for each fast/twin simulation; schedule assignment for fast gross/twins is therefore a preserved-report provenance fact, not independently re-derivable from aggregate JSON alone.

## Aggregate twin distributions (exploratory)

All `999` attempted seeds were valid; `0` blocked. The preserved summary distributions are (like-for-like fast control comparison; retained exact-control counts/p-values are not fair same-engine inference):

| Arm | p5 CAGR % | p25 CAGR % | p50 CAGR % | p75 CAGR % | p95 CAGR % | Mean CAGR % | Std sample % | Min/Max CAGR % | Matched fast control CAGR % | Max - fast control pp |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 25 bps net | 10.197109 | 11.333731 | **12.096646** | 12.872862 | 14.006913 | 12.124080 | 1.159990 | 8.511783 / 15.570345 | 15.434132 | +0.136213 |
| 50 bps net (shared 25 schedule) | 7.999475 | 9.094551 | **9.863191** | 10.603602 | 11.713065 | 9.870735 | 1.139878 | 6.304458 / 13.250242 | 13.204371 | +0.045871 |
| Gross (shared 25 schedule) | 13.432573 | 14.625323 | **15.409940** | 16.196766 | 17.349820 | 15.420990 | 1.188418 | 11.570458 / 18.951130 | 18.605105 | +0.346025 |

Retained JSON fast-vs-exact fields (not significance): `method_02.results.25.p_values` and `results.50.p_values` each retain `net_cagr_vs_full_exact_control`, `net_cagr_vs_common_mask_control` and `gross_cagr_vs_full_exact_control`, all with `count_twins_at_least_as_good: 0` and `p_value: 0.001`, against exact controls (`16.177030%` full / `17.243446%` common-mask at 25; `14.213170%` full / `15.359857%` common-mask at 50; `20.268570%` exact gross). These fields compare fast fractional twins with exact-engine controls (and mix schedule differences for 50/gross), so they must not be presented as `0/999` twin failure or `p=0.001` significance; they are retained artifact fields only and cannot support same-engine inference.

Net max-drawdown summaries (`999` twins): 25 bps p5 `27.426154%`, p50 `31.148836%`, p95 `35.001002%` (min/max `24.549059 / 39.224888`); 50 bps p5 `30.254661%`, p50 `33.815478%`, p95 `37.533315%` (min/max `27.749347 / 41.637513`). The retained aggregate does not report a separate gross-twin max-drawdown distribution.

### Decomposition (median twin minus fast control)

| Cost arm | Gross P&L advantage ₹ | Cost difference ₹ | Net advantage ₹ | Residual net advantage ₹ | Cash exposure difference pp | Twin p50 fees ₹ | Fast control fees ₹ | Twin p50 turnover ₹ | Fast control turnover ₹ |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 25 bps | -2,141,081.436975 | -29,276.544032 | -1,644,802.093381 | 475,335.000602 | +4.349127 | 727,887.481516 | 757,164.025548 | 374,412,042.591942 | 389,471,362.788446 |
| 50 bps | -2,141,081.436975 | -38,607.462439 | -1,325,640.642253 | 776,214.601830 | +4.554929 | 1,064,420.475370 | 1,103,027.937810 | 321,360,290.898421 | 333,016,309.969310 |

Residual definition preserved from the artifact: `(twin_net_pnl - control_net_pnl) - (twin_gross_pnl - control_gross_pnl) + (twin_total_costs - control_total_costs)`. Decomposition controls are the **fast** controls (on the shared 25-bps review schedule), not the exact Python controls; the exact-versus-fast and schedule differences are reported above.

### Illustrative exact-control-only benchmark validation

The displayed benchmark returns and reference match below apply to the **exact control ONLY**. They validate the exact-control path against the displayed reference and are not a common benchmark for the retained fast-control or twin-median alpha columns.

| Cost | EW+5.5% cash CAGR % (exact-control only) | Exact control CAGR % | Exact control alpha pp | Reference alpha pp | Match within 0.01 pp | Fast control alpha pp (independent retained value) | Twin median alpha pp (independent retained value) | EW zero-cash CAGR % (exact-control only) | Twin median alpha vs EW zero cash pp (independent retained value) |
|---|---:|---:|---:|---:|---|---:|---:|---:|---:|
| 25 bps | 13.1404 | 16.177030 | +3.036630 | +3.0366 | true | +1.920689 | -1.283844 | 11.4605 | +0.430557 |
| 50 bps | 13.1260 | 14.213170 | +1.087170 | +1.0872 | true | -0.311630 | -3.529236 | 11.4420 | -1.818554 |

The retained fast-control and twin-median alpha columns are independent artifact values whose corresponding benchmark paths are not available here, so they cannot be validated against—or treated as sharing—the displayed exact-control reference returns. For example, at 50 bps the fast-control CAGR `13.204371%` minus the displayed `13.1260%` reference is `+0.078371 pp`, not the retained fast-control alpha `-0.311630 pp`; no common benchmark is implied. Missing benchmark values are not inferred or reconstructed. The 5.5% cash yield is an illustrative overlay benchmark only and is kept separate from the pure-equity `NOVOL25_RETAIN` result.

## Execution diagnostics and earlier five-trial diagnosis

Twin execution diagnostics: 25 bps unfilled-buy events `71,495`, unfilled non-target-sell events `255,405`, dynamic-gap events `0`; 50 bps `71,481` / `255,428` / `0`; gross `71,593` / `255,284` / `0`.

The retained artifact also preserves the earlier five-seed diagnostic (`seeds 101, 202, 303, 404, 505`) for context. Its 25-bps twin CAGR values were `-10.07872696, -9.58000429, -7.67298925, -8.51222517, -9.20245873` (range `-10.0787%` to `-7.6730%`) and 50-bps values `-19.99953309, -19.89284167, -16.99147524, -17.827377, -19.27227344` (range `-19.9995%` to `-16.9915%`). The preserved diagnosis attributes that result to whole-ranking reshuffling destroying `RETAIN_TOP20_REPLACEMENT` incumbency: twin turnover/fees were roughly `0.8x`/`1.4x` control, mean exposure was roughly `49%` vs `72%`, and a static future-availability mask excluded `137/735` symbols. That five-seed screen is **inconclusive/lightweight**, not a 1,000-trial p-value proof, and is not the METHOD-02 result above.

## Limitations and conclusion

- **Exploratory only; no promotion:** all results are conditional on the exact `NOVOL25_RETAIN` retention/review schedule and static October 2026 Industry labels; the corrected Nifty 500 panel is an amended/survivor cohort. Retained fast-vs-exact `0/999` and `p=0.001` fields are confounded by engine/schedule differences, not fair same-engine inference; no same-engine p-values or significance are claimed.
- **Identity-selection churn only:** the audit isolates new-entry identity risk under the control schedule; it does not re-optimize retention or establish a new trading rule.
- **Fast approximation, schedule mismatch and aggregate-only inference:** the fast engine approximates whole-share execution, liquidity/participation clipping and tariff nonlinearities; fast controls differ from exact controls by `-0.74/-0.88/-1.66 pp` CAGR and `+3.81/+4.10 pp` mean exposure at 25/50/gross with `~0.89/0.89/0.83` turnover ratios. Like-for-like maxima versus schedule-matched fast controls are `+0.136213 pp` (25 net), `+0.045871 pp` (50 net on the shared 25-bps schedule) and `+0.346025 pp` (gross), so at least one twin beats the matched fast control in each arm; exact same-engine counts at or above matched fast control, and any same-engine p-value, are not derivable from aggregate summaries and are not claimed. The 50 exact-schedule fast validation control (`13.332650%`) is above the shared-schedule fast control (`13.204371%`) but below the exact 50 control (`14.213170%`); exact gross control (`20.268570%`) uses a different schedule from gross twins/fast gross validation (`18.605105%`). Twin decomposition is relative to fast controls; 50-bps/gross twins use the 25-bps schedule and are especially exploratory.
- **Identifiers/fallback:** `735` is the full eligible daily-ranking symbol count; only `463` enter the twin candidate universe with valid static labels (`598` safe mask / `137` excluded). Mapping includes `85,557` fallback events, `493,130` widened draws, and `18,230` skipped new-entry seed events; it is not free of deterministic fallback/infeasibility.
- **No claim of promotion, default switch, live/paper change, broker action, or benchmark alpha skill.** Preserve this report with the #654 record; no other #654 arm or `DELIVERY-01`/`UNIV-01` is completed by this slice.
