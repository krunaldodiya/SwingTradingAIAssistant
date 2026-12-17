# Corrected Rank-first drawdown attribution

16 December 2026 IST · Nifty 500 · ₹10 lakh · 1 January 2015–14 December 2026

## Scope and accounting

Reproduce the corrected EQ Rank-first replay at 25 and 50 bps, then attribute each account's deepest closing drawdown using its actual simulated fills. Compare peak inventory with securities bought after the peak. Within each sleeve and issuer, assign the earliest purchase units to a sale first. Shares inherited through a verified split, bonus or custody transition keep their original assignment. A later buy is attributed separately even when the same issuer was already present at the peak. Sleeve-level fills retain their modeled fees, including opposing fills in different sleeves.

Reconcile contributions every day to the net NAV change. By issuer, the sum of gross mark change and trade cash before fees captures price and fill P&L. Subtract paid fill fees and add the change in the estimated liquidation reserve. Gross exposure uses the raw admitted close or verified valuation-only BE close. The attribution includes the entitlements booked in the underlying replay. Issuer lineage only combines verified custody transitions. Industry totals inherit the reconstructed classification and roster limitations. A paired replay would be needed to estimate how a rule change affects later allocations.

## The worst drawdown at both costs

Both paths peaked on **15 July 2024** and reached their lowest close on **3 March 2025**. The full backtests reproduced the exact saved ending NAV, headline metrics, trade counts, costs and turnover. [Per-issuer, industry, sleeve and accounting evidence](nifty500_rank_first_drawdown_attribution_2026-12-16.json)

| Round-trip cost | Peak NAV | Trough NAV | Net loss | Max drawdown | Peak recovery |
|---|---:|---:|---:|---:|---:|
| 25 bps | ₹43.15L | ₹32.56L | ₹10.59L | 24.54% | 478 sessions, 19 June 2026 |
| 50 bps | ₹39.79L | ₹29.75L | ₹10.03L | 25.22% | 491 sessions, 9 July 2026 |

| Source of net loss | 25 bps | Share | 50 bps | Share |
|---|---:|---:|---:|---:|
| Shares already held at the peak | ₹2.14L | 20.24% | ₹1.97L | 19.67% |
| Later purchases of peak issuers | ₹1.91L | 18.06% | ₹1.76L | 17.54% |
| Later purchases of issuers absent at the peak | ₹6.53L | 61.70% | ₹6.30L | 62.79% |

Purchases after the peak accounted for **79.76% and 80.33%** of the losses. At 25/50 bps, gross price and trade losses were ₹10,38,258.03/₹9,65,152.08. Fill fees added ₹21,693.15/₹39,917.93, while the decrease in the liquidation reserve offset ₹899.12/₹1,672.29. Net changes reconcile to −₹10,59,052.07/−₹10,03,397.72. No held share-ratio events, custody transfers or verified BE marks occurred between these two closes. All holdings had admitted marks. These values reflect the modeled NAV and its action coverage.

## Repeated holdings and concentration

At the peak, seven issuers were held across multiple sleeves at each cost, out of 11/10 issuers. Together they represented **43.71%/43.63% of NAV**, against total stock exposure of 50.48%/50.40%. IRFC, SJVN and JWL each occupied three sleeves and individually exceeded 7.9% of NAV at both costs. SOBHA and IFCI each occupied four sleeves. Financial Services was the largest industry allocation at the peak, at 15.75%/15.66% of NAV.

Across the decline, issuer-days preceded by a close with holdings in at least two sleeves contributed **87.06%/85.34%** of net loss. There were 112/114 buy fills for 36 issuers already held in another sleeve at the preceding close, totaling ₹64.01L/₹59.91L in gross buys. These measures overlap with the post-peak purchase categories. They quantify the concentration present at the time of the loss.

| Largest net loss contributors | 25 bps | 50 bps |
|---|---:|---:|
| HUDCO | ₹1.16L | ₹1.07L |
| RVNL | ₹0.97L | ₹0.90L |
| GODFRYPHLP | ₹0.76L | ₹0.71L |
| GRSE | ₹0.74L | ₹0.69L |
| DEEPAKFERT | ₹0.72L | ₹0.66L |
| Capital Goods, industry total | ₹2.73L | ₹2.53L |
| Financial Services, industry total | ₹2.65L | ₹2.43L |

The five issuers accounted for 41.12%/40.27% of net loss. Capital Goods and Financial Services together accounted for 50.75%/49.44%. HUDCO, the largest single loss, was absent from the peak book. Overlap and sector exposure changed materially during the decline.

## One candidate for a later test

Test a **5% account-wide issuer ceiling on new reservations**. The ceiling comes from two ordinary full-size sleeve allocations at inception, each one-tenth of a quarter-sized sleeve. At the decision close, apply it to marked holdings across all sleeves plus pending buy notional at reserved limits. Resize or skip the new reservation using existing rank priority and whole-share rules. Leave surplus cash unallocated, keep native exits and carry unchanged, and wait for actual reductions before releasing issuer capacity. Evaluate the fixed ceiling on the full matched corrected grid at 25 and 50 bps. Report drawdown and recovery across distinct episodes, plus net CAGR, closed-instrument win rate, exposure and turnover. The loss attribution motivates testing this mechanism and does not estimate its benefit. No cap was implemented or tested here.

All 602 selected regression tests passed, including a fee, split, custody and repeated-sleeve reconciliation fixture.

## Reproduce

```sh
PYTHONPATH=.:research/rotation_challenger .venv/bin/python research/rotation_challenger/portfolio_research.py \
  --nifty500-rank-first-drawdown "$HOME/SwingTradingAIAssistantData"
```

Restore the archived runner as `portfolio_research.py` in an isolated copy of the research evidence when checking a different source revision. Compare the reported accounting components to ₹0.01. [Exact runner, gzip](portfolio_research.rank_first_drawdown_2026-12-16.py.gz)
