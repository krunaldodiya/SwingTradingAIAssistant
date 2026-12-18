# How the industry retention trial earned more with fewer wins

[Aggregate results](delivery_episode_payoff_v1.json) · [Reproduction](delivery_episode_payoff.py) · [Rank study](delivery_episode_rank_v1.md) · [Policy and risk](delivery_sector_hold_v1.md)

January 2015 through 14 December 2026. Both daily rules use the same volume limit and modeled Angel One fees. Stress adds 25 basis points per round trip. Closed episodes run from first purchase through final exit across allocations, including additions, partial sales and charges. The rank is the original shortlist position before retention on the evening before entry. All completed episodes count here, including those before the probability model had enough training data.

| Account | Wins / closed | Mean win | Mean nonwin | Closed net | Open net at final marks | Net per ₹10,000 of cost basis per session |
|---|---:|---:|---:|---:|---:|---:|
| Control | 626 / 1,339 | ₹13,632 | −₹7,609 | ₹31,07,990 | ₹5,11,880 | ₹7.60 |
| Industry retention | 520 / 1,144 | ₹18,580 | −₹9,392 | ₹38,01,223 | ₹5,88,566 | ₹8.09 |
| Control stressed | 610 / 1,351 | ₹11,518 | −₹6,539 | ₹21,80,023 | ₹3,85,396 | ₹6.27 |
| Retention stressed | 503 / 1,144 | ₹15,572 | −₹8,096 | ₹26,43,310 | ₹4,39,817 | ₹6.59 |

At standard fees the trial earned ₹6.93 lakh more on closed trades. Removing each account’s five largest wins arithmetically leaves a ₹4.73 lakh difference. This excludes no trades from compounding or subsequent decisions. The trial also lost more per losing position. For episodes closed through 2025 the efficiency gap shrinks to ₹7.30 versus ₹7.26 per ₹10,000 per session, and ₹5.98 versus ₹5.94 under stress. The partial final year matters.

The trial's first five ranks earned ₹4.82 per ₹10,000 per session against ₹9.91 for the remaining ranks. The first group lost ₹2.26 lakh excluding its five largest wins. That sensitivity argues against concentrating more cash at the top. Earlier exits also look costly. Standard trial trades lasting at most 20 sessions lost ₹2.79 lakh combined, while longer trades earned ₹40.80 lakh. Exits depend on performance, so using eventual duration to choose trades would introduce hindsight. Do not force longer holds or reverse the ranking.

The denominator sums remaining fee-inclusive accounting basis across trading intervals between opens, using the ledger’s simultaneous netting and proportional reductions. It excludes idle cash and open episodes. This measure is descriptive and cannot be annualized as a portfolio return. Open net includes partial sales and final marks with no hypothetical liquidation. Closed and open results must bridge to ending wealth within ₹0.01. Identifiers and units are reconciled retrospectively. Run the script with the same frozen execution checkout as the rank study and pass the primary repository as the original evidence root. All four original rank reports must reproduce before publication.

The trial remains experimental. Drawdown exceeds 25% at both cost levels. Next compare positions at a common age using only then-observable strength, with future outcomes kept separate, before considering any change to exits.
