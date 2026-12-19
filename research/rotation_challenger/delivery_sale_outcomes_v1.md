# Did profitable holdings outperform the stocks bought when they were sold?

## Protocol · 19 December 2026 IST

Use actual simulated opening fills from the daily weak-market retention control under each cost setting. Group by opening session and allocation. Identify a winner from the preceding close alone when the security's marked value exceeds remaining average purchase cost including entry charges. Reduce cost proportionally on partial sales, preserve it on splits and carry remaining cost across recorded identity transfers. Reconcile shares to every saved close. Classify sales by shares remaining after fills, separating security trims, allocation exits with the issuer still held, and whole-company exits. The latter distinction is retrospective. Compare with purchases of issuers absent from that allocation at the prior close. Never assume a sale paid for a purchase or invent one-to-one switches.

Measure from the actual open to the open 20 sessions later. Use actual quantities and opening fees, hypothetical standalone delivery sale charges at the end, the verified corporate-action exclusions, usable quotes and the same participation cap on total absolute opening quantity for that security at the horizon. The keep side avoids the original sale fee. The switch side bears that fee and the new purchase fee. Normalize proceeds per rupee at the open and report the price-only comparison separately. Require every leg in the compared group to be observable. Weight legs equally within each side, allocations equally within date and dates equally within window. This is an isolated choice diagnostic. It cannot establish a funded portfolio outcome.

Check complete windows, 2016–2020 and 2021–2025, excluding 2021, 2023–2025, partial 2026 and 21 offsets. Compare profit groups with other reductions and separate sales inside the top 20 from others. Only advance an implementable selection condition with at least 1 point net and win improvement at both costs in the decade and supportive direction in both halves. Do not use actual fills or future positions to choose a rule at decision time.

Sensitivity restricts each allocation to 1 sale and 1 incoming issuer purchase. An addition to an existing issuer is never an incoming purchase. Also report the average of the worst 5% of matched date returns separately for each side. This describes tail outcomes, not portfolio drawdown.

## Results · 19 December 2026 IST

[Quote replay](delivery_sale_paths.py) · [Analysis](delivery_sale_outcomes.py) · [Aggregates](delivery_sale_outcomes_v1.json) · [Path tests](test_delivery_sale_paths.py) · [Accounting and matching tests](test_delivery_sale_outcomes.py)

The 2,961 daily balances in each cost setting reconciled to starting capital plus realized and unrealized gains within ₹0.005. Of 13,216 fills at standard costs, 12,858 had measurable paths. The exclusions were 218 event or restriction cases, 91 unavailable quotes and 49 unfinished horizons. At standard costs 3,041 of 6,194 sales were above purchase cost at the prior close. Of these, 439 had no incoming issuer purchase in the same allocation, 263 lacked a complete comparison and 2,339 had matched outcomes. Issuer identity links securities across the portfolio. A purchase can be new to the allocation yet already held elsewhere. 6 profitable sales left a different security of the same issuer in that allocation. These remain separate from trims and full exits.

### 2016–2025 · advantage from keeping shares

Positive gaps favor keeping. The gross and net columns are differences in mean 20-session returns in percentage points. The weighted column weights each side by its actual opening rupee values within the allocation. Wins measure the difference in the fraction of positive legs after costs, assigning the mean sold-side fee rate to each incoming leg. Groups overlap on dates and cannot be added.

| Group | Dates | Gross | Net | Weighted net | Wins, pp |
|---|---:|---:|---:|---:|---:|
| Profitable at prior close | 1,138 | +0.44 | +1.81 | +1.20 | +6.80 |
| Profitable trim | 223 | +1.96 | +3.66 | +2.82 | +13.42 |
| Profitable sale with issuer held elsewhere | 799 | +0.43 | +1.88 | +1.18 | +5.65 |
| Profitable full exit | 400 | +0.13 | +1.70 | +1.11 | +8.40 |
| Profitable inside top 20 | 758 | +0.10 | +1.66 | +0.91 | +6.96 |
| Profitable outside top 20 | 592 | +1.02 | +2.39 | +1.99 | +8.63 |
| Profitable outside top 20, single sale and incoming | 123 | +0.90 | +1.64 | +1.64 | −1.63 |
| At or below cost | 1,229 | +0.26 | +1.57 | +1.00 | +6.84 |

Most of the overall profitable-group difference came from switching costs. The trim effect reversed between halves (−0.16 then +6.43 points net). The broader profitable group also slipped to −4.30 points in wins and +0.47 points net for 186 single comparisons. Profitable status alone is a poor reason to delay every sale.

### Follow-up candidate and limitations

Among profitable names outside the preceding evening's top 20, the 592-date keep return averaged +1.36% versus −1.03% for switching. Price alone accounted for +1.02 points and +4.76 points in wins. The worst 5% of dates averaged −25.50% for keeping and −30.87% for switching. The net advantage persisted across 2016–2020 (+2.75), 2021–2025 (+2.06), 2023–2025 (+2.12) and excluding 2021 (+2.49). 18 of 21 offsets favored keeping on net returns and 17 on wins. At 25 extra bps, 582 dates gave +2.77 points net and +10.38 points in wins. These offsets are dependent. The later single-comparison check showed lower win rates at both costs. Partial 2026 had only 30 standard dates, −0.12 points net and worse tail losses for keeping. The 47 dates in 2015 showed a worse tail as well.

The result is conditional on fills and observable outcomes. The price measurement excludes the preceding overnight gap. Each side uses its own opening value as denominator. Fixed charges can dominate tiny trades. Standalone exit charges and volume checks do not simulate shared capacity or subsequent portfolio changes. The top 20 boundary does not identify mandatory sales, continued eligibility or the next best replacement. Historical membership evidence remains incomplete. No portfolio CAGR, drawdown, investable quantity or live rule follows from this study.

**Next test.** Reconstruct decision-time eligibility from complete rankings. Test retaining an already profitable holding just outside the top 20 for 1 review only when an eligible discretionary replacement would otherwise occur. Preserve mandatory exits, exposure reductions, issuer and industry limits, and actual cash constraints. Validate the policy through full portfolio replays at both costs before changing the daily strategy.

### Reproduction

Use the same isolated capacity engine and original repository as the [prior matched books](delivery_sideways_gap_v1.md). Run the private quote module with the frozen capacity modules first on the import path and the original repository supplied via its command-line argument. It reuses the historical recovery adapter, split and transition corrections, and locked original books. The outcome module loads those private paths plus the frozen peer panel and writes aggregates only. For repeat verification direct its OUTPUT variable to a new file before invoking main. 2 runs on the same inputs produced byte-identical aggregates.
