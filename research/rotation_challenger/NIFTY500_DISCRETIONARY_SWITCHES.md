# What did discretionary replacements earn?

The frozen ₹10 lakh Rank-first account’s realized switches added **0.39 percentage points** at 25 bps and lost **0.04 points** at 50 bps over the same 20 sessions. These are matched-capital averages. Both uncertainty intervals include zero. Removing partial 2026 changes the estimate to **−0.02 points** at 25 bps (366 baskets) and **−0.23 points** at 50 bps (362 baskets). Small rank upgrades failed to show a consistent loss, so this study does not justify a new retention threshold.

[Event-level results and full stratification](nifty500_discretionary_switches_2026-12-16.json) · [Frozen restored baseline](nifty500_expanded_calendar_restoration.json)

| Frozen account, 1 Jan 2015–14 Dec 2026 | 25 bps | 50 bps |
|---|---:|---:|
| Baseline CAGR | 14.32% | 13.18% |
| Baseline closed instrument win rate | 52.83% | 51.28% |
| Baseline maximum drawdown | 24.3078% | 25.0058% |
| Baseline raw fills | 5,742 | 5,743 |
| Reconciled scheduled sleeve reviews | 593 | 593 |
| Realized same-sleeve, same-open baskets | 544 | 540 |
| Baskets with both sides observed at 20 sessions | 402 (73.9%) | 397 (73.5%) |
| Matched gross capital | ₹4.34 crore | ₹3.99 crore |
| Observed matched capital | ₹3.17 crore | ₹2.89 crore |
| Gross advantage | +0.65 pp | +0.47 pp |
| Net advantage | +0.39 pp | −0.04 pp |
| 95% quarter-block resampling interval | −0.94 to +1.77 pp | −1.29 to +1.15 pp |
| Equal-basket mean net advantage | −0.13 pp | −0.26 pp |
| Baskets with positive net advantage | 206 / 402 | 199 / 397 |
| 5-session diagnostic | +0.02 pp (503) | −0.20 pp (501) |
| 60-session diagnostic | +1.41 pp (269) | +0.17 pp (264) |

The portfolio replays reproduced the saved CAGR, drawdown, closed win rate, turnover, fees, entry and round-trip counts and ending NAV. Both used the 2,961-session calendar restored with 13 July 2020 and the original four sleeves. The 50 bps baseline still breaches the absolute 25% drawdown limit.

## Where the difference appeared

Net percentage-point advantage, capital-weighted, with number of observed baskets in parentheses. Regime is the already-known market classification before the review close. Full intervals and counts are in the event artifact.

| 20-session split | 25 bps | 50 bps |
|---|---:|---:|
| Rally | +1.35 (169) | +0.70 (165) |
| Sideways | −0.89 (137) | −1.21 (138) |
| Bear | +0.76 (96) | +0.61 (94) |
| Incoming rank up to 10 percentile points higher | +0.74 (149) | +0.44 (150) |
| Incoming rank more than 10 points higher | +0.07 (251) | −0.46 (245) |
| Nonpositive rank difference | +21.72 (2) | +21.30 (2) |
| Prior traded value at least ₹10 crore | +0.39 (402) | −0.04 (397) |
| Prior traded value below ₹10 crore | 0 baskets | 0 baskets |

Every reported regime and both positive rank-gap groups have uncertainty intervals spanning zero at both costs. The two nonpositive-gap baskets are too sparse to interpret. The historical liquidity split uses each basket’s least liquid constituent, measured by the median close times volume over the 20 exchange sessions preceding the opening. It provides no contrast below ₹10 crore.

| Review year | 25 bps | 50 bps |
|---|---:|---:|
| 2015 | −2.62 (27) | −2.99 (27) |
| 2016 | −1.82 (28) | −1.51 (27) |
| 2017 | +0.80 (41) | +0.73 (41) |
| 2018 | −0.54 (27) | −0.76 (26) |
| 2019 | +0.17 (30) | +0.21 (30) |
| 2020 | −3.81 (35) | −4.01 (34) |
| 2021 | −0.98 (40) | −1.07 (38) |
| 2022 | +2.76 (33) | +2.40 (34) |
| 2023 | −1.48 (29) | −1.85 (29) |
| 2024 | +1.59 (39) | +1.39 (39) |
| 2025 | −0.46 (37) | −0.74 (37) |
| 2026 through 14 Dec | +2.45 (36) | +1.04 (35) |

## Which switches count

For a sleeve review, the incoming basket contains only fresh positions with an actual next-open fill. The outgoing basket contains actual basket-removal sales whose names still passed the decision-time rank pool and next-open membership and entry checks. The two baskets are valued on the smaller gross opening notional, proportionately spread across each basket’s executed fills. This equal-capital measure is **conditional on both baskets having filled**. In the real account the incoming buy reservation could not use sale proceeds from that opening. The diagnostic models no new order or financing path.

The switch case pays the incumbent sale and the incoming buy and both paths reserve the same terminal exit cost at the 20th session’s close. The same opening price basis already reflects any ex-date action. Known opening-day entitlement ambiguities are excluded and no opening-day multiplier or dividend is applied again. A verified simple split after entry can change the units carried. Source-agreed per-share dividends accrue economically at ex-date without reinvestment or assumed cash-credit dates. The action archive contained 5,093 eligible dividend event records across tracked identities. Undated, conflicting, or unsupported entitlements and forced exits leave observations unscored. Market impact and the actual terminal auction fill remain unobserved.

| Coverage and exclusions | 25 bps | 50 bps |
|---|---:|---:|
| Fresh buy requests | 2,968 | 2,961 |
| Requested with no reservation | 612 | 613 |
| Reserved but unfilled | 46 | 45 |
| Fresh buy fills | 2,310 | 2,303 |
| Fresh buy fills without an eligible exit in the sleeve | 220 | 236 |
| Basket-removal fills failing incumbent eligibility | 852 | 851 |
| Unmatched gross fresh purchases | ₹3.61 crore | ₹3.38 crore |
| Unmatched gross eligible exits | ₹0.95 crore | ₹0.91 crore |
| Incomplete 20-session baskets | 142 | 143 |
| Incoming action/exit exclusions, constituent count | 107 | 108 |
| Outgoing action/exit exclusions, constituent count | 68 | 68 |
| Incoming/outgoing right-censored constituents | 7 / 6 | 8 / 6 |
| Incoming/outgoing price-gap exclusions at 20 sessions | 0 / 0 | 0 / 0 |

The exclusion counts by side are constituents and can overlap within a basket. Near the right edge, the final review has no next open in the frozen replay. The 60-session results have materially lower coverage, including price gaps on both sides. Quarterly resampling keeps switches within the same calendar quarter together to reduce overstatement from overlapping windows. Cross-quarter dependence, shared securities, reconstructed membership and complete-case outcome selection still limit inference. This counterfactual edge cannot be added to account CAGR or interpreted as a realized portfolio saving.

## Reproduce

From the installed project checkout, run the existing offline runner. It checks the archived restored-reference hash before scoring and refuses to overwrite changed evidence at the same path.

```sh
PYTHONPATH=.:research/rotation_challenger .venv/bin/python research/rotation_challenger/portfolio_research.py \
  --nifty500-discretionary-switches "$HOME/SwingTradingAIAssistantData"
```

Regression verification covered 556 selected tests, including portfolio, historical evaluation, adjusted source parsing and the daily runner. Focused switch tests cover ex-date opening versus later entitlements, same-sleeve matching, fee application, missing-side retention and right-censoring. No trading rule or scheduled workflow was changed.
