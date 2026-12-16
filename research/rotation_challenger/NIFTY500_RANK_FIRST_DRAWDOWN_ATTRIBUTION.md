# Corrected Rank-first drawdown attribution

16 December 2026 IST · Nifty 500 · ₹10 lakh · 1 January 2015–14 December 2026

## Scope and accounting

Reproduce the corrected EQ Rank-first replay at 25 and 50 bps, then attribute each account's deepest closing drawdown using its actual simulated fills. Compare peak inventory with securities bought after the peak. Within each sleeve and issuer, assign the earliest purchase units to a sale first. Shares inherited through a verified split, bonus or custody transition keep their original assignment. A later buy is attributed separately even when the same issuer was already present at the peak. Sleeve-level fills retain their modeled fees, including opposing fills in different sleeves.

Reconcile contributions every day to the net NAV change. By issuer, the sum of gross mark change and trade cash before fees captures price and fill P&L. Subtract paid fill fees and add the change in the estimated liquidation reserve. Gross exposure uses the raw admitted close or verified valuation-only BE close. The attribution includes the entitlements booked in the underlying replay. Issuer lineage only combines verified custody transitions. Industry totals inherit the reconstructed classification and roster limitations. A paired replay would be needed to estimate how a rule change affects later allocations.

## Reproduce

```sh
PYTHONPATH=.:research/rotation_challenger .venv/bin/python research/rotation_challenger/portfolio_research.py \
  --nifty500-rank-first-drawdown "$HOME/SwingTradingAIAssistantData"
```

Restore the archived runner as `portfolio_research.py` in an isolated copy of the research evidence when checking a different source revision. Compare the reported accounting components to ₹0.01. [Exact runner, gzip](portfolio_research.rank_first_drawdown_2026-12-16.py.gz)
