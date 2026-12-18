# Which part of down-day relative strength helped?

18 December 2026 · [Mixed accounts](delivery_resilience_parts_v1.json) · [Replay](delivery_resilience_parts.py) · [Combined comparison](delivery_resilience_v1.md) · [Native control](delivery_split_controls_v1.json)

**The observed ten-year lift came mainly from the shortlist.** Updating only the ordering used by the retention rule added 0.07 points to ten-year growth. Updating the shortlist alone added 1.88 points. Without the 2021 return factor the latter lead falls to 0.23 points and becomes a 0.44-point deficit at higher costs. No change clears the drawdown ceiling.

| Changed input | 2016–20 CAGR | 2021–25 CAGR | 2016–25 CAGR | Full CAGR | Win rate | Maximum decline | Recovery sessions |
|---|---:|---:|---:|---:|---:|---:|---:|
| Neither | 7.44% | 20.86% | 13.95% | 13.66% | 46.75% | 26.95% | 496 |
| Shortlist | 10.71% | 21.21% | 15.84% | 14.58% | 46.06% | 26.50% | 595 |
| Retention | 7.35% | 21.11% | 14.02% | 13.78% | 47.03% | 27.22% | 496 |
| Both | 10.71% | 21.16% | 15.81% | 14.56% | 45.98% | 26.47% | 595 |
| Neither, stressed | 4.93% | 18.46% | 11.49% | 11.22% | 45.15% | 29.66% | 546 |
| Shortlist, stressed | 7.51% | 18.05% | 12.66% | 11.52% | 43.85% | 28.60% | Unrecovered |
| Retention, stressed | 4.97% | 18.51% | 11.54% | 11.25% | 45.06% | 29.40% | 545 |
| Both, stressed | 7.87% | 18.10% | 12.87% | 11.78% | 43.76% | 28.83% | Unrecovered |

From ₹10 lakh, January 2015 through 14 December 2026. Daily Nifty 500 simulation with modeled Angel One delivery charges and 0.5% traded-value cap. Stress adds 25 basis points round trip. Recovery measures peak to recovery of the deepest drawdown. Each annual path compounds to ending equity within a paisa. Subperiods carry portfolio state. Omitting a year removes its return factor without undoing its effect on later holdings.

The runner reproduces both the split-adjusted reference and combined experiment before crossing the two inputs. It requires unchanged top-twenty membership and identical remaining ranks. Shortlist means the ordered target portfolio before retention, including its funding priority. It can change subsequent exits and holdings. Retention means only the order supplied to the existing incumbent selector. Effects need not add. Use the [combined replay procedure](delivery_resilience_v1.md) with this runner. Static industry labels and retrospective membership limit interpretation. Keep the operational profile unchanged.

## Rolling comparisons through 2025

[Reproduce the comparison](delivery_shortlist_windows.py) using the linked native control and mixed accounts. These are differences in annualized percentage points for changing the shortlist alone. Returns use year-end balances after verifying each annual return and matching session boundaries. The account carries its 2015 holdings forward. Partial 2026 is excluded.

| Years | Standard | Stressed |
|---|---:|---:|
| 2016–20 | +3.26 | +2.58 |
| 2017–21 | +5.59 | +4.79 |
| 2018–22 | +4.51 | +3.69 |
| 2019–23 | +3.74 | +3.12 |
| 2020–24 | +1.78 | +0.93 |
| 2021–25 | +0.35 | −0.41 |
| 2016–25 | +1.88 | +1.17 |

Five windows include 2021, when the lead was 25.44 points at standard costs. The challenger trailed by 9.93, 7.53 and 2.28 points in 2023, 2024 and 2025 respectively. It also trailed in each of those years under stress. Both latest five-year results fall within the one-point tie range. These overlapping retrospective windows cannot establish independent walk-forward performance. Keep the baseline. Next isolate whether the displaced stocks had stronger subsequent returns or whether the portfolio held the replacements for different lengths of time.
