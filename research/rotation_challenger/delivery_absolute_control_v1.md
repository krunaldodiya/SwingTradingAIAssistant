# Daily selection without industry labels

18 December 2026 · [Results](delivery_absolute_control_v1.json) · [Runner](delivery_absolute_control.py) · [Matched control](delivery_bear_hold_capacity_v2.md)

Reject this variant. Removing industry inputs reduced annual growth by 1.65 percentage points and deepened the worst decline by 6.62 points at standard costs. Neither account met the 25% drawdown ceiling.

| Daily weak-market retention | Net CAGR | Win rate | Maximum drawdown |
|---|---:|---:|---:|
| Existing group rules | 13.66% | 46.75% | 26.95% |
| Independent symbols | 12.01% | 43.39% | 33.57% |
| Existing group rules, +25 bp | 11.22% | 45.15% | 29.66% |
| Independent symbols, +25 bp | 9.99% | 41.83% | 36.08% |

January 2015 through 14 December 2026, 2,961 sessions, ₹10 lakh initial cash, simulated Angel One delivery fees and the same 0.5% participation limit. Stress adds 25 basis points per round trip. The independent accounts finished with ₹133,738 and ₹108,095 respectively still marked in one security awaiting sale. Compounding only 2016–25 with holdings carried forward gives 11.95% and 9.96%.

The runner replaces industry fields in both panels with one unique group per symbol. This removes within-group percentile blending and makes group limits inactive, including for retained names. The ordered shortlist changed on every date. The runner checks each shortlist against the first ten absolute ranks, checks identical decision regimes and requires the archived peer study and its underlying controls to reproduce exactly. Neither comparison arm uses the rally peer overlay. No daily scanner changes.

This joint test cannot separate selection from diversification or validate [historical industry availability](delivery_classification_audit_v1.md). Next isolate the group limit with absolute ranking fixed. Treat static labels only as a retrospective diagnostic. A deployable diversification rule still needs timely group evidence.
