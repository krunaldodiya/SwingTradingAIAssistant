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

## Daily attribution results · 17 December 2026 IST

[Calculation](delivery_attribution.py) · [Two scenarios and calendar-year results](nifty500_daily_delivery_attribution_v1.json)

Use the previous close's equity fraction to weight each gross index close-to-close return, with zero cash yield. Compound this daily reference, the fully invested index, the strategy with paid fees added back and the marked strategy. Subtract adjacent annualised rates in that order to obtain the three effects in percentage points. The official index levels use whole calendar years for annualisation here, giving 14.78% versus the factsheet's 14.76%. Keep the fund figures as published.

| Window | TRI | Exposure effect | Remaining effect | Paid fee effect | Net CAGR |
|---|---:|---:|---:|---:|---:|
| 2016–25 | 14.78% | −3.55 | +6.25 | −5.06 | 12.42% |
| 2016–20 | 12.72% | −2.00 | +1.17 | −5.69 | 6.20% |
| 2021–25 | 16.88% | −5.13 | +11.61 | −4.34 | 19.01% |
| 2016–25 extra friction | 14.78% | −3.57 | +6.35 | −7.80 | 9.76% |

Only 2020, 2021 and 2023 beat the full TRI at base costs. The remaining effect includes overnight timing, company risk, stock selection and differences in dividend treatment. It cannot establish selection skill. All 20 annual account results matched the independent delivery replay. The periods overlap and have been studied before.

At base costs 14,875 fills map to 14,841 security-days. Even deleting all 34 excess brokerage charges would save at most ₹802.40 including GST on unchanged fills, assuming one charge per fill. Debit fees already aggregate. Deprioritise consolidation. Next isolate gross signal weakness and turnover in the seven lagging years using only information available at each decision. Avoid using the year labels as entry rules.
