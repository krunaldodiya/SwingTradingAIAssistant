# Daily shortlist preference for traded value

Reject. In 2,961 sessions from January 2015 through 14 December 2026 the shortlist changed on 1,370 dates, introducing 3,803 replacement appearances. These counts precede portfolio decisions. All dates had a usable cutoff. The proxy measures traded value and cannot establish Nifty 200 membership or available depth.

| Daily weak-market retention | Net CAGR | Closed wins | Max drawdown | Peak to recovery sessions | Closed trades |
|---|---:|---:|---:|---:|---:|
| Control |13.66%|46.75%|26.95%|496|1339|
| Preference |11.76%|46.68%|27.05%|497|1399|
| Control stressed |11.22%|45.15%|29.66%|546|1351|
| Preference stressed |9.20%|44.07%|29.58%|704|1407|

From ₹10 lakh with modeled Angel One delivery charges and the shared volume cap, growth fell beyond the one-point tolerance at both cost levels. Stress adds 25 basis points round trip. Neither case meets the risk ceiling. Annual returns compounded back to each account balance within ₹0.01.

Carrying positions through 2016–2025, standard CAGR fell from 13.95% to 12.03%, with 2016–2020 moving from 7.44% to 7.25% and 2021–2025 from 20.86% to 17.02%. Stress ten-year CAGR fell from 11.49% to 9.43%. These are retrospective windows with historical membership limitations. No walk-forward or live claim.

The [runner](delivery_liquid_priority.py) uses the delivery-capacity checkout at ffaeec2d and the delivery_steady harness with --original-repo pointing to the main checkout. Use a clean output location because the receipt is exclusive-create. It checks the original accounts and then prefers the 200 highest positive median close-times-volume estimates among dated members with data, using the previous 20 sessions. Only measured slots within the first 20 ranks move. Industry limits, shortlist size and the native incumbent ranking remain in force. [Control accounts](delivery_split_controls_v1.json) and [experiment accounts](delivery_liquid_priority_v1.json).
