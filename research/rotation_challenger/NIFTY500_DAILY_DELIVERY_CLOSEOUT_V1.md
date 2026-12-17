# Rank-First Daily against Indian equity funds

17 December 2026 IST · Historical research only

## Where the gap opened

Annualised lump-sum returns through 31 December 2025, in rupees. The simulation carries its book from 2015 and uses the same [delivery tariff](NSE_DELIVERY_COSTS.md) throughout. Its account value includes cash and holdings after charges paid. Neither side includes personal taxes. Published NAVs deduct [fund expenses](https://www.amfiindia.com/investor/knowledge-center-info?zoneName=expenseRatio). [Exit loads](https://www.amfiindia.com/investor/knowledge-center-info?zoneName=NetAssetValueNAV) depend on redemption terms.

| Series | 2016–25 | 2021–25 |
|---|---:|---:|
| Daily simulation | 12.42% | 19.01% |
| Same daily trades with fees added back | 17.48% | 23.35% |
| Nifty 500 TRI | 14.76% | 16.87% |
| [Parag Parikh Flexi Cap Direct](https://amc.ppfas.com/downloads/digital-factsheet/2025/december-2025/) | 18.25% | 20.75% |
| Nifty Smallcap 250 TRI | unavailable in cited table | 23.30% |
| [Nippon India Small Cap Direct](https://mf.nipponindiaim.com/FundsAndPerformance/ProductNotes/NipponIndia-Small-Cap-Fund-Dec-2025.pdf#page=3) | unavailable in cited table | 28.18% |

The ten-year gap to Parag Parikh was 5.83 points. Adding back paid fees each day at unchanged quantities and opening equity recovers 5.06 points in a hypothetical return series. This cannot establish what a different trading rule would earn. The remaining 0.77 points fall inside the practical tie tolerance. The earlier five years returned 6.20% versus 19.01% in the later five. Average closing equity exposure rose from 66.17% to 70.84%. Cash, timing, stock selection and incomplete dividend evidence require separate attribution.

Nippon led its own index by 4.88 points over five years. Its benchmark alone led the Nifty 500 TRI by 6.43 points. These spreads cannot be credited entirely to manager skill. [Parag Parikh](https://amc.ppfas.com/pltvf/vr/index.html) can hold foreign stocks and looks for value, cash generation and low debt. Its December factsheet reports 12.84% turnover excluding equity arbitrage, a snapshot with a different turnover definition. [SPIVA India](https://www.spglobal.com/spdji/en/spiva/article/spiva-india-year-end-2025/) reports 76.3% of large-cap and 79% of mid/small-cap funds trailed their respective indices over ten years. Two successful funds selected retrospectively cannot establish a top-fund ranking or a repeatable advantage.

## Reconciliation and limitations

[Daily ledger](nifty500_daily_delivery_closeout_v1.json) · [Audit](delivery_accounting.py) · [Small additions](NIFTY500_DAILY_ANGEL_ONE_SMALL_ADD_V1.md)

Use consecutive closing values V = cash + invested. Compound V today divided by V yesterday for each calendar window. For the fee diagnostic add today's paid fees to the numerator only. Annualise by the number of full years. Average invested divided by V across sessions. The ledger digest covers unrounded rows before eight-decimal serialization.

Across 2,961 sessions from January 2015 through 14 December 2026 the independent cash and average-cost ledger matched marked balances at both costs. A hypothetical closing sale aggregates whole shares by security and reserves one demat debit unless already charged that day. It changes no trades. No fractional balance required exclusion.

| Cost | Ending sale reserve | After reserve | CAGR | Drawdown | Recovery sessions |
|---|---:|---:|---:|---:|---:|
| Standard | ₹4,306 | ₹39,27,250 | 12.12% | 26.88% | 651 |
| Extra 25 bps round trip | ₹6,851 | ₹29,73,943 | 9.55% | 30.44% | 705 |

Peak gross trading per security across allocations reached 0.0565% and 0.0452% of prior 20-session median traded value where measurable. Each run lacked a usable reference for 28 security-days. No capacity guarantee follows from daily volume. Resolve missing references before enforcing a participation limit. The reserve assumes closing marks and cannot guarantee executable prices.

## Next experiments

First decompose daily returns into prior exposure times index return, residual holdings return and paid fees, with dividends and overnight trades reconciled. Then test combining same-security orders across allocations while preserving cash ownership, whole shares, rank priority and mandatory exits. Compare with the identical daily ledger at both costs. Measure actual distinct orders and debit charges. Separately test cash-flow quality only with publication-dated histories and equal coverage. Keep daily reviews, reject forced buying and report missing observations. No change to paper defaults or live execution.
