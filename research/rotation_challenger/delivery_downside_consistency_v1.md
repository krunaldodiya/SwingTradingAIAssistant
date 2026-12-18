# Down-day outperformance frequency

[Accounts](delivery_downside_consistency_v1.json) · [Runner](delivery_downside_consistency.py) · [Mean-only rule](delivery_resilience_v1.md) · [Daily control](delivery_split_controls_v1.json)

Reject. Requiring a strict majority of down-day wins in addition to a positive mean reduced full-period growth and win rate and increased drawdown. It also extended peak-to-recovery by 204 sessions at standard costs. Neither 2016–20 improvement exceeds one percentage point versus the daily control.

|Daily rule|Full CAGR|Win rate|Max drawdown|Recovery sessions|2016–20 CAGR|2021–25 CAGR|2016–25 CAGR|Omit 2021|
|---|---:|---:|---:|---:|---:|---:|---:|---:|
|Control|13.66%|46.75%|26.95%|496|7.44%|20.86%|13.95%|9.49%|
|Mean|14.56%|45.98%|26.47%|595|10.71%|21.16%|15.81%|9.68%|
|Mean and majority|12.09%|45.46%|28.66%|700|7.96%|16.62%|12.21%|7.09%|
|Control stressed|11.22%|45.15%|29.66%|546|4.93%|18.46%|11.49%|6.99%|
|Mean stressed|11.78%|43.76%|28.83%|Unrecovered|7.87%|18.10%|12.87%|6.83%|
|Mean and majority stressed|9.22%|42.90%|32.45%|728|5.31%|13.34%|9.25%|4.28%|

Use the mean-only replay procedure with this runner. Preserve the original top twenty, keeping the order within each preference group. An excess return above 1e-12 counts as a win. Require at least ten negative cohort days in sixty aligned changes. Keep industry limits and apply the revised ordering to selection and retention. Stress adds 25 basis points round trip.

Full results cover January 2015 through 14 December 2026 with simulated delivery costs and shared capacity limits. Compounding annual returns from ₹10 lakh reproduced all six ending balances within ₹0.01. The split windows carry holdings. The last column excludes the 2021 factor from the ten full years without removing its impact on later portfolio state. Historical membership timing and static industry labels limit inference. This retrospective test does not establish out-of-sample performance. The scheduled ranking remains unchanged.
