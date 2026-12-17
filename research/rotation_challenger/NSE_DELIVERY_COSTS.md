# NSE equity delivery cost sensitivity

17 December 2026 IST. [Angel One pricing](https://www.angelone.in/exchange-transaction-charges) supplies the standard post-offer, self-directed cash delivery tariff. The [calculator](https://www.angelone.in/calculators/brokerage-calculator) also covers other segments. Its default example has zero DP charges and cannot be used as an overnight sale. [Upstox](https://upstox.com/brokerage-charges/) lists ₹20 per executed delivery order and ₹20 per scrip per sale day. Do not apply Angel One's percentage discount to Upstox.

The [estimate](delivery_costs.py) accepts one executed order after combining partial fills. Brokerage is 0.1% bounded by ₹5 and ₹20, subject to [NSE limits](https://nsearchives.nseindia.com/content/circulars/insp11532.htm). Each side pays STT 0.1%, NSE 0.0030699%, IPFT 0.0000001% and SEBI ₹10 per crore. Stamp duty is 0.015% on buys. Count ₹20 once per actual equity ISIN debit. Apply GST of 18% to brokerage, exchange, IPFT, SEBI and DP only. Use full precision before reporting. Do not treat four simulated sleeves as four demat accounts.

For one ₹25,000 purchase and later sale of equal value, the estimates are ₹53.28515 and ₹73.13515. Total ₹126.42 versus ₹62.50 under the flat 25 bps control. No spread, market impact, personal capital gains tax, promotional discounts or account charges included. Contract-note rounding may differ.

This is a current-tariff scenario. Historical charges require dated schedules. Audit order grouping, same-day offsets and debit counts before repricing. A simulation must reserve the buy fee at the limit, recompute at execution, deduct actual sale charges, and carry revised cash and whole shares forward. Never subtract a fee adjustment from headline CAGR. Preserve the 25 and 50 bps controls separately. The first standard-tariff replay is reported below. No contract-note calibration has been performed.

## Cash-aware sensitivity protocol · 17 December 2026 IST

The comparison is fixed before reading results. Reuse the Nifty 500 daily account with sideways retention and smaller positions in weak markets, starting ₹10 lakh over the 2,961-session grid. Require exact NAV and fill digests from both frozen flat-cost controls. Then compare the standard Angel One schedule alone and with an additional 25 bps of round-trip friction. This latter stress is distinct from doubling the tariff. No intraday, futures or options pricing enters the calculation.

```sh
PYTHONPATH=.:src PYTHONHASHSEED=0 .venv/bin/python -B research/rotation_challenger/portfolio_research.py \
  --nifty500-daily-delivery-replay "$HOME/SwingTradingAIAssistantData"
```

The isolated replay submits at most one order per allocation, security and opening. Reserve whole shares at the maximum allowed price, including estimated fees, in order of rank. Reprice the actual fill. Purchases must fit cash held before any opening sales. Each simulated order pays its own brokerage. Assign the single assumed delivery debit for each security and day to the first selling allocation in the fixed processing order. Report same-day opposite sides separately. Those cases require actual settlement evidence for exact fees. The model does not reconstruct partial broker fills or applicable promotional offers.

Delivery simulations size from cash after paid charges plus marked holdings, without a hypothetical sale of positions still held. Flat controls retain their historical liquidation reserve and quantities. The additional gross-mark series compares account values after paid fees without hypothetical liquidation in all arms. Reconstruct daily cash and terminal episode results from charged fills, excluding the engine's intermediate proportional-cost episode totals. These charges estimate trading expenses before personal taxation. A current tariff applied across the full period is a sensitivity test and cannot establish historical invoices.

## Matched result · 17 December 2026 IST

[Four accounts and source fingerprints](nifty500_daily_angel_one_delivery_v1.json) · [Fixed-order fee audit](NIFTY500_DAILY_COST_CALIBRATION.md)

Daily Rank-First with sideways retention and weak-market sizing fails both the 15% return floor and 25% drawdown limit under the standard delivery scenario. Keep it as a research comparison. The same current schedule is applied throughout 1 January 2015 through 14 December 2026, including partial December. Each account starts with ₹10 lakh.

| Cost model | Net CAGR | Win rate | Max drawdown | Peak to recovery of worst decline | Paid charges | Ending value |
|---|---:|---:|---:|---:|---:|---:|
| Flat 25 bps | 14.77% | 49.10% | 24.48% | 396 sessions | ₹6,14,710 | ₹51,88,062 |
| Flat 50 bps | 12.16% | 47.36% | 25.71% | 424 sessions | ₹10,27,971 | ₹39,44,159 |
| Angel One standard | 12.13% | 45.58% | 26.91% | 651 sessions | ₹8,86,485 | ₹39,31,556 |
| Standard plus 25 bps | 9.57% | 43.89% | 30.51% | 705 sessions | ₹12,20,103 | ₹29,80,794 |

The standard estimate includes 14,875 orders, 6,921 assumed demat debits and no same-day opposing sides for a security. The 1,571 completed instrument episodes count holdings across allocations together. Through December 2025, compounding only the eleven complete years yields about 11.32% annualized. The worst decline ran from 23 January 2018 to 23 March 2020 and regained the peak on 14 September 2020. The recovery column refers to that particular drawdown in each account, not necessarily the longest period below a prior high.

The frozen controls matched both NAV and fill digests. All four annual return series reproduce ending balances within one paisa. No negative daily cash, missing held prices or unresolved held events were reported. Summed charge components match the paid fees in both new arms. On a common closing mark basis before hypothetical sale charges, flat 25 bps yields 14.78% and 24.47% drawdown. The small marking difference cannot explain the return gap. The fixed-order estimate of ₹9.98 lakh repriced a different set of trades. Here the fees changed later affordability and turnover.

Next test whether skipping voluntary additions under ₹10,000 within a sleeve improves the risk and return tradeoff. Freeze the original order set first, leave released cash unused at that review and preserve all exits and new entries. Evaluate at both delivery costs and check the original account digests before comparing.
