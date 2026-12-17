# NSE equity delivery cost sensitivity

17 December 2026 IST. [Angel One pricing](https://www.angelone.in/exchange-transaction-charges) supplies the standard post-offer, self-directed cash delivery tariff. The [calculator](https://www.angelone.in/calculators/brokerage-calculator) also covers other segments. Its default example has zero DP charges and cannot be used as an overnight sale. [Upstox](https://upstox.com/brokerage-charges/) lists ₹20 per executed delivery order and ₹20 per scrip per sale day. Do not apply Angel One's percentage discount to Upstox.

The [estimate](delivery_costs.py) accepts one executed order after combining partial fills. Brokerage is 0.1% bounded by ₹5 and ₹20, subject to [NSE limits](https://nsearchives.nseindia.com/content/circulars/insp11532.htm). Each side pays STT 0.1%, NSE 0.0030699%, IPFT 0.0000001% and SEBI ₹10 per crore. Stamp duty is 0.015% on buys. Count ₹20 once per actual equity ISIN debit. Apply GST of 18% to brokerage, exchange, IPFT, SEBI and DP only. Use full precision before reporting. Do not treat four simulated sleeves as four demat accounts.

For one ₹25,000 purchase and later sale of equal value, the estimates are ₹53.28515 and ₹73.13515. Total ₹126.42 versus ₹62.50 under the flat 25 bps control. No spread, market impact, personal capital gains tax, promotional discounts or account charges included. Contract-note rounding may differ.

This is a current-tariff scenario. Historical charges require dated schedules. Audit order grouping, same-day offsets and debit counts before repricing. A simulation must reserve the buy fee at the limit, recompute at execution, deduct actual sale charges, and carry revised cash and whole shares forward. Never subtract a fee adjustment from headline CAGR. Preserve the 25 and 50 bps controls separately. No portfolio result is yet broker-calibrated.

## Cash-aware sensitivity protocol · 17 December 2026 IST

The comparison is fixed before reading results. Reuse the Nifty 500 daily account with sideways retention and smaller positions in weak markets, starting ₹10 lakh over the 2,961-session grid. Require exact NAV and fill digests from both frozen flat-cost controls. Then compare the standard Angel One schedule alone and with an additional 25 bps of round-trip friction. This latter stress is distinct from doubling the tariff. No intraday, futures or options pricing enters the calculation.

```sh
PYTHONPATH=.:src PYTHONHASHSEED=0 .venv/bin/python -B research/rotation_challenger/portfolio_research.py \
  --nifty500-daily-delivery-replay "$HOME/SwingTradingAIAssistantData"
```

The isolated replay submits at most one order per allocation, security and opening. Reserve whole shares at the maximum allowed price, including estimated fees, in order of rank. Reprice the actual fill. Purchases must fit cash held before any opening sales. Each simulated order pays its own brokerage. Assign the single assumed delivery debit for each security and day to the first selling allocation in the fixed processing order. Report same-day opposite sides separately. Those cases require actual settlement evidence for exact fees. The model does not reconstruct partial broker fills or applicable promotional offers.

Delivery simulations size from cash after paid charges plus marked holdings, without a hypothetical sale of positions still held. Flat controls retain their historical liquidation reserve and quantities. The additional gross-mark series compares account values after paid fees without hypothetical liquidation in all arms. Reconstruct daily cash and terminal episode results from charged fills, excluding the engine's intermediate proportional-cost episode totals. These charges estimate trading expenses before personal taxation. A current tariff applied across the full period is a sensitivity test and cannot establish historical invoices.
