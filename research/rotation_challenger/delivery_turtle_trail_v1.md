# Ten-session trailing low on existing daily holdings

18 December 2026 · [Runner](delivery_turtle_trail.py) · [Account evidence](delivery_turtle_trail_v1.json) · [Separate entry experiment](delivery_turtle_entry_v1.md)

**Reject.** Both five-year periods deteriorated. Standard closed positions more than doubled. The February 2024 peak remained unrecovered after the March 2026 trough through the last simulated close.

| January 2015 through 14 December 2026 | Net CAGR | Win rate | Max drawdown | Peak to recovery sessions | Closed positions |
|---|---:|---:|---:|---:|---:|
| Daily control |13.66%|46.75%|26.95%|496|1,339|
| Trailing low |5.02%|32.68%|37.23%|Unrecovered|2,720|
| Control +25 bps |11.22%|45.15%|29.66%|546|1,351|
| Trailing low +25 bps |1.55%|31.83%|44.72%|1,429|2,721|

| Carried portfolio CAGR |2016–20|2021–25|2016–25|
|---|---:|---:|---:|
| Daily control |7.44%|20.86%|13.95%|
| Trailing low |0.28%|11.34%|5.67%|
| Control +25 bps |4.93%|18.46%|11.49%|
| Trailing low +25 bps |−3.22%|7.48%|1.99%|

Adapted from the [video trailing stop](https://www.youtube.com/watch?v=H_w4c63UF2c&t=246s). Following normal daily planning, a held symbol closing strictly below its prior ten-session minimum low triggers a full sale request across all four allocations and cancels same-symbol buys that evening. Native next-open execution and volume limits apply. No same-evening redistribution, fixed volatility stop, intraday fills, breakout entry or delay before reentry. The combined system remains untested.

Standard had 1,710 symbol-evening breaches, 4,481 additional or enlarged allocation sale requests and 454 cancelled buy requests. Stress had 1,703, 4,447 and 445 respectively. These are instructions before fills. In each trial 1,352 held symbol-evenings lacked usable evidence and retained native decisions. The higher trade count warrants checking reentry timing before attributing losses to repeated switches.

Use the [synchronized simulator procedure](delivery_peak_budget_v1.md) with this runner and the delivery_peak_budget valuation helper. Archived controls reproduced at both cost settings. Annual factors from ₹10 lakh matched each terminal balance within one paisa. These retrospective windows use the frozen data vintage with split and membership limitations. No prospective validation or scanner change.
