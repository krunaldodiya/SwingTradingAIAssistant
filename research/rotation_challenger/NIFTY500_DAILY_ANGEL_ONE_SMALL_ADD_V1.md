# Daily Angel One minimum add experiment

**17 December 2026 IST · Predeclared historical sensitivity**

Compare the verified, cash-aware Angel One daily account with one small-add filter at the base tariff and with an extra 25 basis points per round trip. The trial starts at ₹10 lakh on 1 January 2015 and runs continuously through 14 December 2026 on the corrected 2,961-session Nifty 500 grid.

Run the original whole-share Angel One planner first, including fee-aware funding in its original priority order. Drop a reserved voluntary BUY only when the security is already held in the reviewed sleeve and its **funded shares × existing order limit** is strictly below ₹10,000 before fees. An order of exactly ₹10,000 stays. A new sleeve holding remains eligible even if another sleeve already holds the company. Later orders retain their original reservations, so the removed reserve stays in cash for that review. All trims, mandatory exits, corporate-action rules, and daily selection and risk gates use the existing engine.

Each skipped reservation is checked against the immediately following archived opening and the existing dated safety flags. An opening that passed those checks describes a potential missed fill. It does not establish the profit that would have resulted from that order. Skipped reservation cash is a sum of review-level amounts, including estimated fees and the original price limit. It can count the same cash more than once over time. Daily cash and NAV are independently reconciled from actual replay charges and holdings.

The complete period ends 31 December 2025. The 2026 partial period starts with the actual carried book and ends on 14 December. Partial-year results are period returns. The NAV convention uses marked holdings after actually paid delivery charges, as in the verified baseline. Max drawdown is the magnitude of loss measured in marked NAV. Recovery duration is from the peak of the worst drawdown.

## Result

**The filter saved a small amount in fees. Neither cost scenario met the return or drawdown gates.** Base fees fell ₹4,834 (0.55%) and stressed fees fell ₹2,835 (0.23%). Full-window CAGR rose by 0.08 and 0.07 percentage points, respectively. The win rate fell by 0.09 and 0.40 points. At base costs drawdown improved by 0.39 points to 26.52%. Under stress it improved by 1.22 points to 29.29%. Both values exceed the 25% ceiling, and both CAGRs remain below the 15% fallback. The trade-off remains exploratory.

Recovery from the worst drawdown shortened from 651 to 496 sessions at base costs. The longest completed recovery in the account nevertheless increased from 651 to 696 sessions. Under stress, recovery from the worst drawdown changed from 705 to 704 sessions.

| Window | Extra round-trip stress | Account | Net CAGR | Profit ₹L | Win rate | Max drawdown | Peak recovery (sessions) | Mean cash | Turnover ₹Cr | Paid fees ₹L |
|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 2015–25 | 0 bps | Verified baseline | 11.32% | 22.54 | 45.64% | 26.91% | 651 | 31.97% | 34.71 | 7.89 |
| 2015–25 | 0 bps | Skip small adds | 11.34% | 22.61 | 45.58% | 26.52% | 496 | 32.50% | 34.61 | 7.84 |
| 2015–25 | 25 bps | Verified baseline | 8.71% | 15.07 | 43.86% | 30.51% | 705 | 32.05% | 29.40 | 10.87 |
| 2015–25 | 25 bps | Skip small adds | 8.80% | 15.30 | 43.42% | 29.29% | 704 | 32.72% | 29.48 | 10.84 |
| 2015–Dec 14 2026 | 0 bps | Verified baseline | 12.13% | 29.32 | 45.58% | 26.91% | 651 | 32.04% | 40.07 | 8.86 |
| 2015–Dec 14 2026 | 0 bps | Skip small adds | 12.21% | 29.65 | 45.48% | 26.52% | 496 | 32.52% | 39.99 | 8.82 |
| 2015–Dec 14 2026 | 25 bps | Verified baseline | 9.57% | 19.81 | 43.89% | 30.51% | 705 | 32.13% | 33.46 | 12.20 |
| 2015–Dec 14 2026 | 25 bps | Skip small adds | 9.63% | 20.03 | 43.48% | 29.29% | 704 | 32.75% | 33.57 | 12.17 |

## Skipped reservations and paid fills

At base costs, 710 of 720 skipped reservations passed the known opening checks and ten exceeded their original limit. Under stress, 923 of 937 passed and 14 exceeded their limit. Every withheld reservation was absent from its opening fills. Actual within-sleeve add fills fell from 2,724 to 2,344 at base costs and from 2,716 to 2,278 under stress. Those changes differ from the skipped-reservation counts because the two accounts carry different cash and positions into later reviews.

| Extra stress | Reviews with skipped adds | Skipped reservations | Removed reserve incl. fees ₹L | Change in average cash | Change in brokerage |
|---:|---:|---:|---:|---:|---:|
| 0 bps | 551 | 720 | 43.92 | +0.48 pp | -3,230 INR |
| 25 bps | 656 | 937 | 59.40 | +0.63 pp | -3,960 INR |

Daily cash reconstructed from fills and delivery charges matched marked NAV within ₹0.01 on every session. No skipped reserve was recycled within its review. Totals above sum review-level reservations and do not represent cash balances or a realized fee reduction.

## Partial 2026

The partial period contains 235 sessions and starts with the portfolio carried from the end of 2025. It contains no independent restart.

| Extra stress | Account | Net period return | Win rate | Max drawdown within period | Paid fees ₹L | Peak recovery (sessions) |
|---:|---|---:|---:|---:|---:|---:|
| 0 bps | Verified baseline | 20.83% | 44.74% | 7.93% | 0.98 | 94 |
| 0 bps | Skip small adds | 21.59% | 44.25% | 7.58% | 0.97 | 93 |
| 25 bps | Verified baseline | 18.89% | 44.25% | 7.64% | 1.33 | 93 |
| 25 bps | Skip small adds | 18.69% | 44.25% | 7.64% | 1.33 | 94 |

## Verification

Both Angel One controls matched their frozen NAV and fill digests, metrics, paid fee components and recovery values. All four accounts reconciled without held-unpriced sessions or unresolved held events. The 322 rotation-challenger tests passed. The experiment did not change the existing engine, tariff source, reference results or operational workflows.

Evidence SHA-256 `e4b5002374cd1df74ab63e610a04f43166a0c1f43f71669a19352eec33322ec0`. Freeze SHA-256 `c1885c39845f3d28357e3e281177fdca91125a4d5ab98f099cbb32659da44474`. [Aggregate matched comparison](nifty500_daily_angel_one_small_add_v1.json)

## Reproduction

```sh
PYTHONHASHSEED=0 PYTHONPATH=.:src .venv/bin/python \
  research/rotation_challenger/delivery_small_add_study.py "$HOME/SwingTradingAIAssistantData"
```

The study checks the published Angel One reference and tariff source hashes before freezing the challenger. Both control accounts must then reproduce their exact NAV and fill digests. The separate research launcher uses the existing engine without editing its normal entry points or the tariff code. All market reads use the private retained archive. The evidence contains aggregates and digests. It does not contain per-security fills, holdings, or market prices.

[Frozen study policy](nifty500_daily_angel_one_small_add_v1_freeze.json) · [Verified Angel One baseline](nifty500_daily_angel_one_delivery_v1.json)
