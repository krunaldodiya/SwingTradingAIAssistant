# Confirmed rebounds within an industry

## Protocol · 19 December 2026 IST

[TradingSim](https://www.tradingsim.com/blog/swing-trading-strategies) describes pullbacks within trends. [Velotrade](https://velotrade.com/blog/swing-trading-strategies) suggests a bullish close above the preceding high after a test of the 20-period exponential average. [Investopedia](https://www.investopedia.com/terms/s/swingtrading.asp) discusses overnight gaps. [CapTrader](https://www.captrader.com/en/blog/swing-trading-strategy/) also proposes volume confirmation. None establishes a Nifty 500 return premium. Test the rebound alone. Leave volume confirmation for a separate comparison if warranted. This differs from [waiting after selection](NIFTY500_PULLBACK_STUDY.md) and [requiring breakouts](delivery_turtle_entry_v1.md).

Freeze a long-only daily adaptation. Use the last 61 consecutive normalized EQ bars through the decision close. Initialize both exponential averages with their first period's simple mean. On the preceding session, require EMA20 above EMA50, EMA20 rising, a prior close above its EMA20 and the preceding day's range touching EMA20. Today require a bullish close above the preceding high and above EMA20. Prefer confirmed rebounds within the same industry in the first 20 ranks. Preserve existing names on equal signals, then use original rank. Freeze the industry when histories are incomplete or flagged. Preserve slot sizes and industry order. Leave exits, price limits, account sizing, daily ranking outside selection, liquidity, opening fills and charges unchanged. No leverage or live orders.

Compare with the daily control over 2015 through 14 December 2026, the 2016–2025 decade, both halves and excluding 2021. Test standard and +25 bps costs. Measure portfolio CAGR, closed-trade wins, drawdown, recovery, utilization and frequency of changes. Require 1 percentage point improvements in both wins and growth and maximum drawdown at most 25% at both costs. Review material downside improvements separately. Historical membership limits apply.

## Decision · 19 December 2026 IST

[Trial](delivery_rebound.py) · [Aggregate accounts](delivery_rebound_v1.json) · [Annual audit](delivery_rebound_audit_v1.json)

**Reject promotion.** The trigger replaced 191 slots across 175 of 2,961 reviews, with no unscored histories in the evaluated pool. Standard-cost CAGR moved from 13.66% to 13.72%, wins from 46.75% to 47.62%, and drawdown from 26.95% to 27.79%. At higher costs the trial reached 11.33%, 45.59% and 29.58% respectively. No gain reached 1 point. Standard recovery took 497 sessions from peak and 120 from trough. Higher-cost recovery took 701 and 169. Mean exposure was 68.87% and 68.78%.

Standard annualized results were 6.93% in 2016–2020 and 21.09% in 2021–2025. The 2016–2025 result of 13.79% trailed the daily control's 13.95%. Removing 2021 yielded 9.20%. Higher-cost results were 4.78%, 18.45%, 11.40% and 6.87% respectively. No volume signal or additional article rules were deployed. A future signal test should isolate the size of wins and losses before adding further conditions.

Use the frozen capacity environment and original repository parameter from the [industry comparison](delivery_peer_drawdown_v1.md) in a fresh destination. Run delivery_rebound then delivery_rebound_audit. The independent annual driver can optionally share the input preparation. The reference replay and both annual cost checks must pass. No annual reset is used for this strategy comparison.
