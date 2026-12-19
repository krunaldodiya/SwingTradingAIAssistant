# Shared early decline and purchases after a loss

[Matched calculation](delivery_reentry_losses.py) · [All 4 accounts](delivery_reentry_losses_v1.json) · [Sizing definition](delivery_sideways_exposure_v1.md)

**Do not impose a blanket cooldown after selling at a loss.** The next position in the same issuer, reopened within 20 sessions, lost 4.13 percentage points of starting equity during the shared decline. But these positions contributed positively during both 5-year windows at both cost levels, even after setting the gains of the 3 most profitable issuers to zero in each window. Their lower win rate hides substantial upside. This is attribution, without changing trades or reallocating cash.

## Why selective sizing could not prevent the early drawdown

Across both cost settings the daily and selective accounts had identical fills, marks and balances for 432 sessions. The historical 252-return series includes the initial flat session. The first available comparison on 6 January 2016 showed equity already down 12.17% from 19 August 2015 at standard costs. The volatility and sideways market conditions first coincided on 11 August 2016, after the 24 June trough. Eligibility alone does not mean exposure changed. The first different fills on 30 September followed an eligible 29 September close. The daily account had 10 orders and selective had 3. The 8 January divergence in the [broader trial](delivery_sideways_gap_v1.md) belongs to a different variant.

## August 2015 to June 2016 at standard costs

| Position started after | Share of invested capital over time | Contribution from peak |
|---|---:|---:|
| No recorded prior position | 53.30% | −14.24 pp |
| Loss within 20 sessions | 18.55% | −4.13 pp |
| Flat or gain within 20 sessions | 9.71% | −3.87 pp |
| Older loss | 11.45% | −0.85 pp |
| Older flat or gain | 6.99% | −2.94 pp |

Total decline over 208 sessions was 26.04% at standard costs and 27.28% with 25 additional round-trip basis points. First positions account for most of the rupee loss and most deployed capital. The lack of simulated trades before January 2015 mechanically inflates the first-position category.

## Recent reentries following a loss

| Selective sizing | Issuers | Completed win rate | Net bp per invested rupee per session | After zeroing top 3 |
|---|---:|---:|---:|---:|
| 2016–2020 | 66 | 44.32% | 15.63 | 4.12 |
| 2021–2025 | 64 | 43.59% | 17.97 | 6.80 |
| 2016–2025 | 121 | 44.97% | 17.34 | 9.18 |
| 2022–2025 | 57 | 42.65% | 18.15 | 5.57 |
| 2016–2020 +25 bp | 69 | 44.32% | 13.07 | 2.93 |
| 2021–2025 +25 bp | 66 | 48.15% | 16.45 | 5.53 |

Reproduce the loss-pattern study before using the private fills. Combine marked shares across allocations by dated issuer. A position starts only when the previous close was flat, ends when all shares are gone and includes subsequent additions and partial sales. Same-open transfers between allocations preserve the position. The classification uses the last completed net outcome and session distance to reentry, with no same-open exit used as a signal. Reconcile changes in marked value plus net sales less purchases and costs to every daily balance. Count wins only for positions both opened and closed inside the interval. Attribution includes open positions and carry-in changes during the interval. Divide by summed closing market values for the capital-time diagnostic. Zeroing gains combines each issuer's episodes before removing positive net contributions, retaining original exposure. This hindsight sensitivity is not tradable. No annualization or walk-forward claim.

Next compare reentries with other eligible openings on the same dates over a fixed horizon, including forgone alternatives. Actual holding durations, selection and timing could explain the difference in capital efficiency. Do not upweight until verified by a matched replay.
