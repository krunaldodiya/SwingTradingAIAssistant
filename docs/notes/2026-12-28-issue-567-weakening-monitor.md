# Issue #567 — Entry-type weakening monitor (offline diagnostic)

Date: 2026-12-28
Status: **rejected — `REJECTED_NO_PREDICTIVE_EDGE`** (offline read-only diagnostic; no pause simulation; no strategy, default, promotion or position-sizing change).

## Context

This is the offline read-only diagnostic requested by future research issue [#567](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/567). The question is narrow: **when a specific type of stock purchase has been performing poorly after costs, does that predict weaker future results over the next 20 sessions, or would pausing that entry type miss profitable rebounds?**

- Reference baseline: corrected Nifty 500 Rotation-4 Selective Sizing (`BASELINE_R4`), `2015-01-01..2026-12-14`, `2,961` sessions, starting capital ₹`10,00,000`, `25/50 bps` round-trip costs. V5 (`#560`) is excluded and was not revisited.
- Rank-First Daily and the existing V3/V4 controls were retained unchanged. No baseline, live, paper, broker, order, schedule or default change was made; no position sizing changed; the 25% maximum-drawdown ceiling and 95–100% utilization objective (without forcing investment) were preserved.
- The unit of analysis is the **pre-entry type of a shortlist opportunity**, tracked even when the opportunity is skipped, unfilled or unfunded. An earlier trade is never classified by whether it was accumulated later.
- The diagnostic is exploratory history. It does not promote any rule or reserve forward evidence; genuinely unseen data remains required for forward validation.

## Pre-registered design

The hypothesis, cut-off, sample floor, comparison groups, costs, practical-tie rule and rejection criteria were frozen before the scored run; the exact specification is reproduced below.

- **Entry types (classified at the decision-day prior close, per sleeve):** `new_issuer` — issuer not held in any allocation; `held_other_allocation` — issuer held in another allocation but not the reviewed sleeve; `add_same_allocation` — issuer already held in the reviewed allocation. Classification uses the per-sleeve position book reconstructed at decision-day close after that day's same-session actions, open fills and identity transfers, strictly before next-open execution of the decision's orders. Identity is issuer-level, not symbol-level.
- **Record A (hypothetical signal tracker):** every qualified shortlist opportunity is tracked from its next executable open (`decision index + 1`) to the open 20 sessions later (`decision index + 21`), forward-normalized for share actions and identity transfers; net subtracts `0.25 pp` or `0.50 pp` round-trip. It includes skipped/unfilled/unfunded signals by design and is **never** treated as portfolio profit.
- **Record B (actual modeled portfolio replay):** the corrected `BASELINE_R4` replay at `25/50 bps` with modeled fills, partial fills, whole-share reservations, price limits, liquidity, settlement, corporate actions, transfers, cash constraints, exits and fees. Record A is never fed into Record B.
- **Skip/execution statuses:** missing quote/open, unfinished end-of-sample pending, zero reservation/unfunded, reserved unfilled (above limit, entry blocked, locked, liquidity/other, missing open), partial fill of requested, no-order (already held/no add needed or round-to-zero), and actual fill. Counts are recorded in the diagnostic JSON.
- **Month-end grid:** complete calendar month-ends `2015-01-30..2026-11-30` — `143` month-ends; the partial month `2026-12` (cut-off `2026-12-14`) is excluded from the grid.
- **Trailing warning state:** at each month-end close `m`, examine the trailing `504` decision sessions `m-503..m`, using only completed outcomes whose exit open is on or before month-end close (decision index `<= m-21`). Average the completed 20-session after-cost returns equal-evening (each decision evening weighted equally). `WARNING` requires at least `100` distinct completed signal evenings for that entry type and a trailing equal-evening mean `< 0%`; otherwise the month-end is `NO_WARNING` or `INSUFFICIENT_EVIDENCE`.
- **Forward test:** evaluate the next 20 decision sessions strictly after month-end (`m+1..m+20`), averaging the entry type's observed 20-session after-cost returns equal-evening. Compare warned versus non-warned forward month-end means.
- **Controls and uncertainty:** `200` seeded frequency-matched random warning permutations among the same forward-evaluable month-ends (one-sided lower-tail p-value), `500`-draw bootstrap 95% interval for the difference, the prior 3-negative-completed-month-block streak proxy, relative trailing underperformance versus all types (reported separately and not used as the warning trigger), a greedy disjoint non-overlapping 20-session subset, issuer/date concentration and leave-top-issuer-out sensitivity, `2015–2020` vs `2021–2026*` halves, ex-2021, prior-known regime/breadth splits, and `25/50 bps` after-cost sensitivity.
- **Practical-tie rule and verdict gate:** predictive weakness survives only if the full-period warned-minus-non-warned difference is `<= -1.00 pp` **and** both halves are negative **and** ex-2021 is negative **and** the random-control lower-tail p-value is `<= 0.05`. A pause simulation was pre-registered only if predictive evidence survived. `REJECTED_NO_PREDICTIVE_EDGE` completes the diagnostic and authorizes no pause simulation.

## Reference baseline and parity

The `2015-01-01..2026-12-14` baseline reproduced exactly at both costs (`2,961` sessions; repo commit `92d0951f6c6f074f4b2a1d7e958c7db8e68baee7`, context digest `70522dcaf25aea93d9b230417a3ecaf5aad59f100aad188c2d8a92e2889cc57e`). All numeric parity checks and all four NAV/fills hash comparisons passed.

| Metric (JSON exact) | 25 bps | 50 bps |
|---|---:|---:|
| Ending equity (₹) | 5223817.0606604 | 4056376.848541471 |
| Net CAGR (%) | 14.832627092805438 | 12.428267465614407 |
| Win rate (%) | 46.69144981412639 | 44.70938897168406 |
| Expectancy per trade (₹) | 2735.5939813322866 | 1960.5570426872823 |
| Max drawdown (%) | 26.185272605089327 | 28.796714372994202 |
| Drawdown recovery (sessions) | 651 | 700 |
| Peak / trough / recovery | 2018-01-23 / 2020-03-23 / 2020-09-14 | 2018-01-23 / 2020-03-23 / 2020-11-23 |
| Calmar ratio | 0.5664492142778988 | 0.43158630198692877 |
| Profit factor | 1.6293588753800834 | 1.5076827995902657 |
| Turnover (₹) | 437725111.99 | 371086676.81999975 |
| Fees (₹) | 881095.3693395946 | 1264040.2314585305 |
| Positive complete years | 7 of 11 | 7 of 11 |
| Mean actual invested exposure (%) | 70.31819599264054 | 70.24818541662628 |
| Median actual invested exposure (%) | 78.08910124534003 | 78.04188677125576 |
| Closed round trips | 1,345 | 1,342 |
| CAGR excluding 2021 (%) | 10.707997950185689 | 8.485135259103238 |
| NAV SHA-256 | `cc12a6a1ad9b2e6e667c784cba4ee3ba922c29435b281da23b5de4d0c070f494` | `5e81465e04cf462310f8a2256da9876837dadbed9c9ecedbfb4e71e63c7d5037` |
| Fills SHA-256 | `95ca2c9262e65ec379fc71cef0fb4a7dd7e83003d471a7b78d078e05c30a59de` | `24f7174c67911318ffc8d3b79ecee397967a1450bd9632157e039cae0981fc6b` |

`2026` is a partial calendar year (not counted in the 7/11 positive-complete-year figure). The recovery is `532` sessions peak-to-trough plus `119` (25 bps) or `168` (50 bps) trough-to-recovery.

## Pre-entry classification, issuer mapping and skip reasons

Issuer mapping resolved `1,133` symbols through the reviewed issuer map with `0` missing symbols (`mapping_sha256: 1203711a7d21a25f73dac6299c5bbd1916bab3cd8b2f0f01ba339f3342499ad3`); every opportunity resolved to an issuer (`unknown_issuer = 0`). The canonical opportunity universe is the `25 bps` shortlist set (`29,588` opportunity rows); the `50 bps` own replay classification also has `29,588` rows, with `29,484` in common, `104` only at 25 bps and `104` only at 50 bps, so the sets are not identical.

### Entry-type counts

| Cost | `new_issuer` | `held_other_allocation` | `add_same_allocation` | Total |
|---|---:|---:|---:|---:|
| 25 bps | 2,477 | 3,692 | 23,419 | 29,588 |
| 50 bps | 2,492 | 3,650 | 23,446 | 29,588 |

### Execution status and skip reasons — 25 bps canonical universe

| Status / reason | `new_issuer` | `held_other_allocation` | `add_same_allocation` | Total |
|---|---:|---:|---:|---:|
| Filled (no skip reason) | 789 | 1,932 | 2,330 | 5,051 |
| Partial fill of requested | 566 | 1,006 | 404 | 1,976 |
| No order — already held / no add needed or trim | 0 | 0 | 20,252 | 20,252 |
| No order — rounding to zero target | 247 | 2 | 0 | 249 |
| Unfunded — zero cash reservation after priority | 841 | 703 | 380 | 1,924 |
| Reserved unfilled — above limit | 8 | 11 | 11 | 30 |
| Reserved unfilled — entry blocked | 3 | 7 | 3 | 13 |
| Reserved unfilled — liquidity / other | 23 | 30 | 26 | 79 |
| Reserved unfilled — locked | 0 | 0 | 1 | 1 |
| Reserved unfilled — missing open | 0 | 1 | 2 | 3 |
| Unfinished — end-of-sample pending at cut-off | 0 | 0 | 10 | 10 |
| **Total** | **2,477** | **3,692** | **23,419** | **29,588** |

Status roll-up at 25 bps: filled `5,051`; filled partial requested `1,976`; no order `20,501`; unfilled `126`; unfinished end-of-sample `10`; unfunded `1,924`.

### Execution status and skip reasons — 50 bps own replay

| Status / reason | `new_issuer` | `held_other_allocation` | `add_same_allocation` | Total |
|---|---:|---:|---:|---:|
| Filled (no skip reason) | 782 | 1,939 | 2,337 | 5,058 |
| Partial fill of requested | 570 | 990 | 390 | 1,950 |
| No order — already held / no add needed or trim | 0 | 0 | 20,277 | 20,277 |
| No order — rounding to zero target | 247 | 7 | 0 | 254 |
| Unfunded — zero cash reservation after priority | 861 | 663 | 389 | 1,913 |
| Reserved unfilled — above limit | 8 | 11 | 10 | 29 |
| Reserved unfilled — entry blocked | 3 | 7 | 3 | 13 |
| Reserved unfilled — liquidity / other | 21 | 31 | 27 | 79 |
| Reserved unfilled — locked | 0 | 0 | 1 | 1 |
| Reserved unfilled — missing open | 0 | 2 | 2 | 4 |
| Unfinished — end-of-sample pending at cut-off | 0 | 0 | 10 | 10 |
| **Total** | **2,492** | **3,650** | **23,446** | **29,588** |

Status roll-up at 50 bps: filled `5,058`; filled partial requested `1,950`; no order `20,531`; unfilled `126`; unfinished end-of-sample `10`; unfunded `1,913`.

## Causality and leakage checks

The prior-close reconstruction matched the replay's actual held sets at all `2,961` decision events at both costs:

- `held_set_mismatches = 0`, `future_fill_day_leakage = 0`, `classification_rows_checked = 29,588` at both costs; `all_held_match = true`.
- Independent prefix-only reconstruction: `14` sampled checks (`7` per cost), `0` mismatches; `zero_future_state_leakage = true`.
- Entry types use only each sleeve's positions at decision-day close after same-day actions/fills/transfers, before next-open order execution; no future fills, actions or transfers enter classification.

## Two distinct records

### Record A — hypothetical signal tracker (never portfolio profit)

| Entry type | Opportunities | Censored | Missing | Observed | Observed evenings | Equal-evening mean raw / net25 / net50 (%) | Observation mean raw / net25 / net50 (%) | Observation win rate raw / net25 / net50 (%) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `new_issuer` | 2,477 | 8 | 12 | 2,457 | 1,606 | 0.874093 / 0.624093 / 0.374093 | 0.838738 / 0.588738 / 0.338738 | 50.3053 / 49.5726 / 48.2702 |
| `held_other_allocation` | 3,692 | 13 | 35 | 3,644 | 2,012 | 1.85953 / 1.60953 / 1.35953 | 2.016318 / 1.766318 / 1.516318 | 54.1438 / 53.2108 / 52.0307 |
| `add_same_allocation` | 23,419 | 189 | 187 | 23,043 | 2,936 | 1.974172 / 1.724172 / 1.474172 | 2.018921 / 1.768921 / 1.518921 | 54.2855 / 53.3221 / 52.3109 |
| All types | 29,588 | 210 | 234 | 29,144 | — | — | — | — |

Censored means the 20-session exit extended beyond the data cut-off; missing means the forward open price was unavailable after actions/transfers. Record A outcomes are never added to Record B profit.

### Record B — actual modeled `BASELINE_R4` replay

At `25 bps`: `13,083` total replay fills (`7,027` buys, `6,056` sells) across `2,961` selection events. Actual filled buys by entry type:

| Entry type | Fill opportunities | Filled notional (₹) | Fees (₹) |
|---|---:|---:|---:|
| `new_issuer` | 1,355 | 37880847.97 | 68605.56 |
| `held_other_allocation` | 2,938 | 98244002.98 | 171714.98 |
| `add_same_allocation` | 2,734 | 82602351.36 | 149808.12 |
| Total filled buys | 7,027 | 218727202.31 | 390128.66 |

At `50 bps`: `13,051` total replay fills (`7,008` buys, `6,043` sells); `7,008` actual filled buys, buy notional ₹`185258416.16`, buy fees ₹`578508.81`. The full replay fees match the baseline total shown above (`₹881095.3693395946` at 25 bps; `₹1264040.2314585305` at 50 bps), including exits.

## Month-end 504-session weakening diagnostic

Grid: `143` complete month-ends `2015-01-30..2026-11-30`; sample floor `100` distinct completed evenings per entry type; `200` random permutations; `500` bootstrap draws. Status counts below are over all `143` month-ends; forward comparison uses forward-evaluable month-ends (one evaluable month-end per group lacks an observed forward signal at the cut-off).

### Primary 25 bps result

| Entry type | Warning / No-warning / Insufficient (month-ends) | Forward-evaluable dates (warned / non-warned) | Warning frequency (%) | Warned forward mean (%) | Non-warned forward mean (%) | Warned − non-warned (pp) | Bootstrap 95% CI (pp) | Random-control lower-tail p |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `new_issuer` | 38 / 94 / 11 | 131 (38 / 93) | 29.0076 | 1.053733 | 0.828919 | +0.224813 | [-2.375224, 2.624261] | 0.547264 |
| `held_other_allocation` | 18 / 115 / 10 | 132 (18 / 114) | 13.6364 | 3.0764 | 1.437108 | +1.639291 | [-1.285164, 5.278677] | 0.80597 |
| `add_same_allocation` | 7 / 130 / 6 | 136 (7 / 129) | 5.1471 | 3.753925 | 1.649091 | +2.104834 | [-1.062291, 5.032134] | 0.78607 |

Warning frequencies over all evaluable month-ends are `28.7879%`, `13.5338%` and `5.1095%` respectively. None of the three warned-minus-non-warned differences is negative, let alone `<= -1.00 pp`; every 95% bootstrap interval crosses zero and every random-control lower-tail p-value is far above `0.05`.

### Period splits at 25 bps

| Entry type | Period | Forward dates (warned / non-warned) | Warned mean (%) | Non-warned mean (%) | Difference (pp) |
|---|---|---:|---:|---:|---:|
| `new_issuer` | 2015–2020 | 60 (32 / 28) | 0.661558 | -0.274637 | +0.936196 |
| `new_issuer` | 2021–2026* | 71 (6 / 65) | 3.145329 | 1.209006 | +1.936323 |
| `new_issuer` | ex-2021 | 119 (38 / 81) | 1.053733 | 0.566323 | +0.487409 |
| `held_other_allocation` | 2015–2020 | 61 (18 / 43) | 3.0764 | 0.525828 | +2.550572 |
| `held_other_allocation` | 2021–2026* | 71 (0 / 71) | — | — | — (0 warned) |
| `held_other_allocation` | ex-2021 | 120 (18 / 102) | 3.0764 | 1.191278 | +1.885122 |
| `add_same_allocation` | 2015–2020 | 65 (5 / 60) | 4.438405 | 0.722811 | +3.715594 |
| `add_same_allocation` | 2021–2026* | 71 (2 / 69) | 2.042724 | 2.379703 | -0.336979 |
| `add_same_allocation` | ex-2021 | 124 (7 / 117) | 3.753925 | 1.220983 | +2.532942 |

`* 2021–2026` includes the partial 2026 year; `2015–2020` and `2021–2026` require both decision and exit dates in their respective halves; ex-2021 excludes any signal whose entry-to-exit span overlaps 2021.

### 50 bps sensitivity (same canonical 25 bps signal universe, 50 bps after-cost outcomes)

| Entry type | Warning / No-warning / Insufficient | Forward dates (warned / non-warned) | Warning frequency (%) | Warned mean (%) | Non-warned mean (%) | Difference (pp) | Bootstrap 95% CI (pp) | Random-control lower-tail p |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `new_issuer` | 50 / 82 / 11 | 131 (50 / 81) | 38.1679 | 0.516438 | 0.722956 | -0.206518 | [-2.605666, 2.064424] | 0.472637 |
| `held_other_allocation` | 20 / 113 / 10 | 132 (20 / 112) | 15.1515 | 2.805148 | 1.16163 | +1.643518 | [-1.379938, 4.42309] | 0.810945 |
| `add_same_allocation` | 21 / 116 / 6 | 136 (21 / 115) | 15.4412 | 2.976749 | 1.239117 | +1.737632 | [-1.988741, 4.686093] | 0.915423 |

50 bps period deltas (pp): `new_issuer` `+1.145493` / `-0.886657` / `-0.136949` (2015–2020 / 2021–2026* / ex-2021); `held_other_allocation` `+2.643372` / `—` (0 warned in 2021–2026*) / `+1.897322`; `add_same_allocation` `+1.457822` / `+2.891637` / `+2.242567`. All-evaluable warning frequencies at 50 bps are `37.8788%`, `15.0376%` and `15.3285%`. The only negative full-period sensitivity is `new_issuer` `-0.206518 pp`, smaller than the `-1.00 pp` practical-tie threshold and with p `0.472637`.

### Warned-block composition, missed winners, avoided losses and capital left idle

These are hypothetical Record A signal-level counts/sums, not portfolio profit and not a pause replay. "Missed winners" are positive warned-forward signals; "avoided losers" are negative ones. "Positive warned blocks" measures rebounds: warned month-ends whose forward block mean was positive.

| Entry type / cost | Unique warned signals | Positive (missed winners) | Negative (avoided losers) | Missed winners sum / average (%) | Avoided losses sum / average (%) | Positive warned blocks | Average signals per warned date | Idle target-weight proxy (% per warned date) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `new_issuer` 25 | 727 | 396 | 331 | +3801.761874 / +9.600409 | -2622.483171 / -7.92291 | 26/38 (68.4211%) | 19.5263 | 48.8158 |
| `new_issuer` 50 | 914 | 475 | 439 | +4509.901339 / +9.494529 | -3410.171547 / -7.768045 | 28/50 (56.0%) | 18.6 | 46.5 |
| `held_other_allocation` 25 | 471 | 260 | 211 | +2848.526431 / +10.955871 | -1342.549626 / -6.362794 | 13/18 (72.2222%) | 26.7778 | 66.9444 |
| `held_other_allocation` 50 | 547 | 308 | 239 | +3129.203728 / +10.159752 | -1497.617844 / -6.266183 | 14/20 (70.0%) | 28.05 | 70.125 |
| `add_same_allocation` 25 | 960 | 540 | 420 | +6522.103638 / +12.07797 | -3087.867076 / -7.352064 | 6/7 (85.7143%) | 140.0 | 350.0 |
| `add_same_allocation` 50 | 3,056 | 1,783 | 1,273 | +20237.892734 / +11.350473 | -11591.426449 / -9.105598 | 18/21 (85.7143%) | 148.0476 | 370.119 |

The idle figure is an opportunity-weighted gross target proxy: `2.5%` frozen per-stock weight times average observed warned-block signals per warned date. It can exceed 100% for `add_same_allocation` because that category fires many additions per evening; it is not a cash forecast, portfolio replay or pause-simulation result.

### Relative underperformance (reported separately; not the warning trigger)

Trailing relative underperformance is the group equal-evening mean minus the all-types equal-evening mean; because a constant per-trade cost shift affects both means equally, relative results are invariant between 25 and 50 bps.

| Entry type | Evaluable month-ends | Mean / median relative trailing (%) | Underperforming month-ends | Forward dates (warned / non-warned) | Warned / non-warned forward mean at 25 bps (%) | Difference (pp) | Bootstrap 95% CI (pp) | Random-control lower-tail p (25 bps) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `new_issuer` | 132 | -1.018683 / -0.700564 | 101 (76.5152%) | 131 (100 / 31) | 1.504922 / -1.076157 | +2.581079 | [0.18624, 5.191147] | 0.955224 |
| `held_other_allocation` | 133 | -0.080079 / 0.003535 | 66 (49.6241%) | 132 (66 / 66) | 1.423102 / 1.898194 | -0.475091 | [-2.614891, 1.805527] | 0.308458 |
| `add_same_allocation` | 137 | 0.018915 / 0.009809 | 62 (45.2555%) | 136 (62 / 74) | 2.367362 / 1.246402 | +1.120959 | [-1.229754, 3.246297] | 0.835821 |

At 50 bps the relative differences are identical in pp, and the warned/non-warned forward means are each `0.25 pp` lower than the 25 bps values shown (`new_issuer` difference stays `+2.581079 pp`, CI `[0.105836, 5.018957]`, lower-tail p `0.970149`; `held_other_allocation` `-0.475091 pp`, CI `[-2.602121, 1.90707]`, p `0.41791`; `add_same_allocation` `+1.120959 pp`, CI `[-1.082348, 3.064603]`, p `0.885572`). Relative negative trailing performance also does not predict weakness; for `new_issuer` it predicts materially better forward returns, and the 25/50 bps results agree.

### Non-overlapping forward-window check

Adjacent month-end forward 20-session windows overlap: `26` overlapping pairs covering `48` dates for `new_issuer` (`27` pairs / `50` dates for `add_same_allocation`; `26` pairs / `48` dates for `held_other_allocation`). A greedy disjoint subset selects `110` dates (`new_issuer`), `111` (`held_other_allocation`) and `114` (`add_same_allocation`); one selected date per group lacks an observed forward signal.

| Entry type / cost | Evaluated dates (warned / non-warned) | Warned mean (%) | Non-warned mean (%) | Difference (pp) | Bootstrap 95% CI (pp) | Random-control lower-tail p |
|---|---:|---:|---:|---:|---:|---:|
| `new_issuer` 25 | 109 (32 / 77) | 1.3481 | 0.890188 | +0.457912 | [-2.136948, 3.198499] | 0.686567 |
| `new_issuer` 50 | 109 (43 / 66) | 0.553799 | 0.91849 | -0.364692 | [-2.950707, 1.993885] | 0.373134 |
| `held_other_allocation` 25 | 110 (13 / 97) | 3.865627 | 1.388346 | +2.47728 | [-1.258627, 6.374733] | 0.890547 |
| `held_other_allocation` 50 | 110 (15 / 95) | 3.482061 | 1.107282 | +2.374779 | [-0.994452, 6.138773] | 0.935323 |
| `add_same_allocation` 25 | 113 (5 / 108) | 3.430195 | 1.792826 | +1.637369 | [-2.393713, 5.449176] | 0.701493 |
| `add_same_allocation` 50 | 113 (18 / 95) | 2.742357 | 1.401724 | +1.340633 | [-3.34852, 4.726945] | 0.776119 |

Non-overlap results remain inconsistent with predictive weakness.

### Concentration and dependence

Use of the frozen issuer identity map keeps issuer concentration low, and the top negative-loss issuer is small. Warned forward signals are attributed to the earliest warned month-end whose next-20-session block contains them so overlapping blocks do not double-count date shares.

| Entry type / cost | Unique warned signals | Distinct issuers | Distinct warned dates | Top issuer share (%) | Top-5 issuer share (%) | Top negative-loss issuer share (%) | Top warned date | Top date share (%) | Top-3 date share (%) |
|---|---:|---:|---:|---:|---:|---:|---|---:|---:|
| `new_issuer` 25 | 727 | 188 | 38 | 6.3274 (`358A`) | 17.8817 | 6.4107 (`070A`) | 2020-03-31 | 5.9147 | 16.3686 |
| `new_issuer` 50 | 914 | 228 | 50 | 5.0328 (`358A`) | 17.1772 | 5.1059 (`070A`) | 2020-03-31 | 4.7046 | 13.2385 |
| `held_other_allocation` 25 | 471 | 88 | 18 | 4.8832 (`296A`) | 18.0467 | 6.3363 (`482A`) | 2016-06-30 | 9.3418 | 24.6285 |
| `held_other_allocation` 50 | 547 | 96 | 20 | 4.936 (`296A`) | 17.7331 | 5.7804 (`482A`) | 2016-06-30 | 8.0439 | 22.6691 |
| `add_same_allocation` 25 | 960 | 54 | 7 | 6.4583 (`288B`) | 27.8125 | 9.8315 (`451A`) | 2026-01-30 | 18.8542 | 48.4375 |
| `add_same_allocation` 50 | 3,056 | 135 | 21 | 3.1414 (`376G`) | 13.5798 | 8.6574 (`871C`) | 2026-02-27 | 6.0864 | 17.572 |

Leave-top-issuer-out full-period comparisons remain non-negative or mixed and non-significant: `new_issuer` 25 bps `+0.084618 pp` (CI `[-2.427561, 2.388106]`, p `0.537313`) / 50 bps `-0.313067 pp` (CI `[-2.945263, 2.197524]`, p `0.373134`); `held_other_allocation` 25 bps `+1.368198 pp` (CI `[-1.97613, 4.748716]`, p `0.766169`) / 50 bps `+1.38748 pp` (CI `[-1.711805, 4.527778]`, p `0.771144`); `add_same_allocation` 25 bps `+2.039514 pp` (CI `[-1.191061, 5.205696]`, p `0.835821`) / 50 bps `+1.604922 pp` (CI `[-2.299363, 4.369082]`, p `0.860697`). The `add_same_allocation` 25 bps warning sample is thin (`7` warned dates; top date `2026-01-30` at `18.8542%`, top three dates at `48.4375%` of unique warned signals), so that subgroup is especially dependent on a few dates, but its result is positive and non-significant.

### Prior losing-streak proxy versus the 504-session rule

The streak proxy flags a month-end when each of the last three completed same-entry-type calendar-month blocks had a negative equal-evening after-cost 20-session mean, as known at that month-end.

| Entry type / cost | Defined month-ends | Streak warnings (%) | Forward dates (warned / non-warned) | Warned mean (%) | Non-warned mean (%) | Difference (pp) | Bootstrap 95% CI (pp) | Random-control lower-tail p | Confusion vs 504 warning (504=1/streak=1, 504=1/streak=0, 504=0/streak=1, 504=0/streak=0) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| `new_issuer` 25 | 132 | 8 (6.0606%) | 131 (8 / 123) | 2.917509 | 0.762531 | +2.154978 | [-0.874889, 5.346785] | 0.865672 | 4 / 34 / 4 / 90 |
| `new_issuer` 50 | 132 | 11 (8.3333%) | 131 (11 / 120) | 1.849631 | 0.533628 | +1.316002 | [-1.46666, 3.865905] | 0.761194 | 5 / 45 / 6 / 76 |
| `held_other_allocation` 25 | 130 | 8 (6.1538%) | 129 (8 / 121) | 1.949153 | 1.612749 | +0.336404 | [-2.188758, 2.644869] | 0.577114 | 1 / 17 / 7 / 105 |
| `held_other_allocation` 50 | 130 | 11 (8.4615%) | 129 (11 / 118) | 0.754248 | 1.442281 | -0.688033 | [-2.728954, 1.858446] | 0.432836 | 3 / 17 / 8 / 102 |
| `add_same_allocation` 25 | 137 | 9 (6.5693%) | 136 (9 / 127) | 2.160152 | 1.728888 | +0.431264 | [-2.570173, 3.307059] | 0.59204 | 0 / 7 / 9 / 121 |
| `add_same_allocation` 50 | 137 | 9 (6.5693%) | 136 (9 / 127) | 1.910152 | 1.478888 | +0.431264 | [-2.993267, 3.02255] | 0.577114 | 1 / 20 / 8 / 108 |

The prior streak rule is rarer than the 504-session rule and also fails to predict weakness; its only negative full-period delta (`held_other_allocation` 50 bps, `-0.688033 pp`) is inside noise and above the `-1.00 pp` practical-tie threshold.

### Prior-known regime and breadth splits

Regime labels and breadth (`>=50%` vs `<50%`) are the month-end values known before the forward block.

| Entry type / cost | Bear dates (warned/non) | Bear diff (pp) | Rally dates (warned/non) | Rally diff (pp) | Sideways dates (warned/non) | Sideways diff (pp) | Breadth <50% (warned/non) | Breadth <50% diff (pp) | Breadth >=50% (warned/non) | Breadth >=50% diff (pp) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `new_issuer` 25 | 30 (7/23) | -1.606327 | 58 (17/41) | +1.120986 | 43 (14/29) | +0.391792 | 60 (15/45) | +0.735346 | 71 (23/48) | -0.404256 |
| `new_issuer` 50 | 30 (10/20) | -5.085256 | 58 (24/34) | +2.090465 | 43 (16/27) | -0.374222 | 60 (19/41) | -1.590607 | 71 (31/40) | +0.438087 |
| `held_other_allocation` 25 | 30 (3/27) | -1.68242 | 58 (9/49) | -0.503634 | 44 (6/38) | +6.554229 | 60 (6/54) | +1.298986 | 72 (12/60) | +1.694229 |
| `held_other_allocation` 50 | 30 (3/27) | -1.68242 | 58 (10/48) | -0.378617 | 44 (7/37) | +6.150261 | 60 (7/53) | +1.398028 | 72 (13/59) | +1.669276 |
| `add_same_allocation` 25 | 31 (3/28) | -0.70047 | 59 (3/56) | +3.449156 | 46 (1/45) | +3.291629 | 62 (4/58) | +0.347644 | 74 (3/71) | +4.37998 |
| `add_same_allocation` 50 | 31 (4/27) | -0.693508 | 59 (12/47) | +4.026154 | 46 (5/41) | -1.353997 | 62 (9/53) | +3.393857 | 74 (12/62) | +0.476695 |

Signs are inconsistent across regimes/breadths and cost arms; no regime or breadth split offers a robust, consistent weakening signal. Small subgroup cells (especially sideways and breadth splits) limit interpretation.

## Verdict

**`REJECTED_NO_PREDICTIVE_EDGE`** — no entry type's absolute negative trailing 504-session signal return predicted next-20-session weakness under the pre-registered `1.00 pp` practical-tie rule, consistent halves/ex-2021 signs and frequency-matched random-control support at `25 bps` (primary) or `50 bps` (sensitivity). No group survived at either cost: the full-period `<= -1.00 pp` gate and the both-halves-negative gate failed for every entry type at both costs; ex-2021 was negative only for `new_issuer` at 50 bps (`-0.136949 pp`, still far above threshold); full-period random-control lower-tail p-values ranged `0.547264–0.80597` at 25 bps and `0.472637–0.915423` at 50 bps. No pause simulation is authorized or run; there is no position-sizing, strategy, default, paper, broker or promotion change.

The reasonably supported conclusion: warnings on recent 20-session after-cost weakness in a specific entry type did not predict weaker next-20-session outcomes in this history, and warned forward blocks often contained missed winners/rebounds; pausing these categories would have been unsupported and could have missed positive returns. This remains exploratory evidence, not a forward-validated rule.

## Caveats and limitations

- **Exploratory history / partial year:** the run uses already-examined `2015–2026` history. `2026` is partial (`2026-12-14` cut-off), the final partial month is not a month-end, and annual positive-year counts cover 11 complete years (`7/11`). Reserve genuinely unseen data for forward validation.
- **Static sector labels:** the baseline's selective review uses static October 2026 industry/sector labels, not point-in-time sector evidence. Issuer mapping and static labels are classification proxies; identity and membership histories remain incomplete outside the reviewed mapping.
- **Record A is hypothetical:** its returns ignore portfolio cash, slot, limit and liquidity constraints by design and are never portfolio profit; Record B is the only actual modeled portfolio replay. Censored, missing, unfilled, partial, unfunded and unfinished cases are counted separately in the JSON.
- **Idle-capital proxy:** the capital-left-idle figure is an opportunity-weighted `2.5%` frozen target-weight proxy, not a pause replay. For `add_same_allocation` it exceeds `100%` (`350%`/`370.119%` per warned date) because many additions qualify in one evening; it is not a cash balance forecast.
- **Overlapping windows and multiplicity:** adjacent month-end forward windows overlap; the disjoint subset is reported separately. Multiple entry types, costs, periods, regimes, breadth buckets and concentration checks are exploratory; bootstrap intervals and random-control p-values quantify finite-sample noise but are not multiplicity-adjusted. Small cells (for example `0` warned dates for `held_other_allocation` 2021–2026* at 25 bps, `7` warned dates for `add_same_allocation` 25 bps) are fragile.
- **Cost model:** 25/50 bps round-trip costs match the frozen baseline; no separate small-ticket fixed per-order/DP fee sensitivity was run in this pre-registered diagnostic.
- **Scope:** no live/paper/broker/default/strategy change, no private account access, no orders, no V5 revisit, no promotion. `#561` remains independent and open.

## Future research queue disposition

Each idea requires separate scoping and pre-registration before implementation; nothing here promotes or implements any of them.

| Queue item | Disposition from this diagnostic | Evidence requirements / next gate |
|---|---|---|
| 1. **Market trend and exposure** — 50/150/200-session Nifty 500 trend score vs existing breadth safeguards with exposure-matched control | Tested separately under `P3-REVELIO-01` (`[TESTED_REJECTED]`, 28 Dec 2026): causal EW market index, `199`-session neutral warm-up, three MA arms all rejected (`MA_200_CAP30` 14.99%/12.90% CAGR, 26.50%/27.36% DD; `MA_STACK_50_150_200` 12.81%/11.33% CAGR, 23.34%/24.35% DD; `MA_200_OR_B42_CAP30` 13.91%/12.14% CAGR, 25.58%/26.43% DD; 25/50 bps). Do not retest these exact arms here. | Any new independent pre-registered hypothesis must compare against breadth safeguards with an exposure-matched passive/control, causal warm-up, 25/50 bps, 25% DD ceiling and forward/OOS evidence. |
| 2. **Entry timing** — bottom 20% / middle 60% / top 20% of daily range among otherwise comparable shortlisted names; flag zero-range bars; test momentum and reversal separately | Close-location buckets were tested separately under `P3-REVELIO-02` (`[TESTED_REJECTED]`, 28 Dec 2026): single-day CLV added nothing beyond the existing blended 5-day CLV gate component, spreads reversed by half and were near coin-flip; zero-range bars counted/excluded. Do not rerun single-day CLV as a new factor. | Separate pre-registration only for a genuinely distinct timing rule, with zero-range/insufficient-history bars explicit, momentum and reversal tested separately, matched controls, 25/50 bps and OOS validation. |
| 3. **Event-driven research** — dated index announcements/effective dates; defer opening-range research until point-in-time intraday data and realistic execution exist | Deferred. Existing `P3-REVELIO-03`/`P3-EVENT-01` notes mark opening-range/FX-event and short-event strategies `[OUT_OF_SCOPE]` or `[DEFERRED_DATA_GAP]` for the daily cash-equity long-only scope. Membership-notice recovery remains partial (Phase 2 work is not complete; `#561` remains open independently); no dated point-in-time intraday dataset or India event history is retained here. Bookmap/order-flow and Amihud illiquidity research are deferred per owner for now. | Acquire dated point-in-time index announcement/effective-date and corporate-event evidence (and intraday bars, spread/execution assumptions for opening range) with provenance; separate PRD, random-entry/matched controls, 25/50 bps and forward/OOS gates before any event rule. |
| 4. **Continuous AI research** — separate hypothesis generation from independent evaluation; experiment registry incl. failed trials; common inputs/cost models; multiple-testing tracking; freeze candidates before held-out evaluation; compute/data limits; independent review and human approval before adoption | Not implemented or automated by this diagnostic. The research findings ledger is the partial registry of tested/failed trials (including this rejection); no autonomous promotion, scheduling or held-out evaluation pipeline is authorized. | Stand up governed experiment-registry and pre-registration workflow with frozen inputs/costs, multiple-testing accounting, held-out freeze, compute/data-access limits, independent review and explicit human approval before any adoption; keep `promotion: none` until then. |

## Cross-references and scope check

- Parent issue: [#567](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/567) (this diagnostic; review/merge via the linked docs PR).
- Independent related work: [#561](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/561) remains **open independently**; no scanner/allocation study was changed. [#571](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/571) remains open; [#560](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/560) was closed `NOT_PLANNED` and V5 is excluded.
- Research ledger context: [2026-12-25 research findings ledger](2026-12-25-research-findings-ledger.md) (`P3-REVELIO-01/02/03/04`, `P3-SELECT-01`, `P3-COMP-01`, `P3-RISK-01/02`, `P3-EVENT-01`, `P3-METHOD-01`).
- Diagnostic artifacts (offline scratch only, not committed): `entry_type_weakening_v1.json` (schema `entry-type-weakening@v1`, read-only, repo clean at `92d0951f6c6f074f4b2a1d7e958c7db8e68baee7`, generated `2026-12-28T14:30:31Z`; 154,700 bytes; SHA-256 `38f153134943f2edb39fc27dc5c10c69b90c439640ca6ec577095a71a4730505`), `entry_type_weakening_v1.csv` (`858` data rows plus header; 83,213 bytes; SHA-256 `8578374c399577c92566a276f9dd01a7da284de6d6d00fb27410b2bd4b9d1722`; columns: `entry_type`, `cost_bps`, `month_end`, `status`, `completed_evenings`, `completed_observations`, `trailing_mean_net_pct`, `all_types_trailing_mean_net_pct`, `relative_trailing_net_pct`, `forward_evenings`, `forward_observations`, `forward_mean_net_pct`, `forward_positive`). Offline script `entry_type_weakening_v1.py` (SHA-256 `711cd889c227c77e02591ca6b3b06287840e0cc061c507267c2c32359dbbc32a`).
- Reproducibility: frozen source commit `92d0951f6c6f074f4b2a1d7e958c7db8e68baee7`, context digest `70522dcaf25aea93d9b230417a3ecaf5aad59f100aad188c2d8a92e2889cc57e`, issuer-map digest `1203711a7d21a25f73dac6299c5bbd1916bab3cd8b2f0f01ba339f3342499ad3`, deterministic seeds in the offline script, read-only retained data root with no network/broker/private-account access.
- **No promotion, no position-sizing/live/paper/broker/default/strategy change, no private paths, holdings, balances or order quantities included.**
