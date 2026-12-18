# When did Rank-First Daily lose money?

18 December 2026 · Nifty 500 · [Aggregate account evidence](delivery_loss_timing_v1.json) · [Observer](delivery_loss_timing.py) · [Reference](delivery_bear_hold_capacity_v2.json)

Across all three largest non-overlapping declines of the weak-market retention account, the largest loss came from positions held through the daytime session. Overnight changes helped on balance. This is an accounting decomposition. Selling at every open would change execution, charges, re-entry and the holdings themselves.

Standard delivery costs. Contributions in percentage points of portfolio NAV at the peak. The last column is the Nifty 500 total return over those same dates, not its own peak-to-trough drawdown.

| Peak → trough | Overnight | Carried after open | Buys that day | Timing unknown | Costs | Net | Index |
|---|---:|---:|---:|---:|---:|---:|---:|
| Sep 7 2018 → Mar 23 2020 | +11.67 | −27.71 | −1.56 | −3.27 | −6.08 | −26.95 | −35.67 |
| Aug 19 2015 → Jun 24 2016 | +14.75 | −35.60 | −1.65 | 0 | −3.54 | −26.04 | −4.08 |
| Jul 31 2024 → Apr 7 2025 | +5.28 | −26.04 | −1.01 | 0 | −1.67 | −23.43 | −14.11 |

During the worst decline, 32 sessions had at least one position with missing opening evidence or a security transition. Only the affected marks went into the unknown bucket. In the other two episodes all movements were classified. At elevated charges the worst decline reached 29.66%, including 8.75 points of modeled friction. The second decline underperformed the index by 21.96 points despite a much smaller index fall. Risk analysis must include weak stock selection outside broad crashes.

The carried intraday component was negative in each of 11 complete years. This could reflect opening auction prices or stock characteristics. It does not imply a reliable signal. With the same positions, one cannot assume better execution at a later price. No intraday trading is proposed.

## Accounting and scope

For each of four capped accounts, adjust prior shares for splits and bonuses before valuing them at the open. Attribute overnight moves to all prior units, then daytime moves only to the unsold units and separately to new fills. On identifier changes or missing usable opens, record the full movement without estimating its timing. Deduct actual modeled charges once per executed order. Sum rupee changes divided by the starting NAV of the window. Totals can differ by rounding. Each session matched the saved account within ₹0.01, all six controls reproduced, and all annual returns reconciled. Historical prices and charges are simulated inputs. This is not dividend-complete performance or walk-forward validation.

## Next falsifiable test

Before a portfolio change, split each daily shortlist by its prior 60 sessions of open-to-close returns. Require valid same-session opens and closes and all 60 observations by decision time. Compare next-open to 20-session returns and downside after costs on matched dates, excluding later information from the predictor. Check both five-year halves, overlap and gap sensitivity. Keep the original ranking until evidence supports a replay.
