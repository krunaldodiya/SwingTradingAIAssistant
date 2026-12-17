# When the index rallies but the typical stock lags

17 December 2026 · Diagnostic only · Original uncapped Rank-First Daily, reduced sizing in weak markets, modeled Angel One delivery charges.

[Saketh Ramakrishna’s video](https://www.youtube.com/watch?v=DbM0agqJnPU) discusses [size rotation](https://www.youtube.com/watch?v=DbM0agqJnPU&t=115s), [sector leadership](https://www.youtube.com/watch?v=DbM0agqJnPU&t=264s), [concentrated index weights](https://www.youtube.com/watch?v=DbM0agqJnPU&t=458s) and [foreign flows](https://www.youtube.com/watch?v=DbM0agqJnPU&t=615s). Reviewed English automatic captions on 17 December 2026. The speaker discusses the Nifty 50. We tested a related question on the [Nifty 500](https://www.niftyindices.com/indices/equity/broad-based-indices/NIFTY-500). The speaker's causal claims and period-specific numbers were not inputs.

For every eligible close in 2016–25 with a subsequent close in the period, compare the price index over 20 sessions with the median move in the strategy's liquid cohort at that close. A positive index with a nonpositive median flags divergence. Measure performance against the dividend-inclusive TRI. The next close is reserved for the subsequent comparison. This includes overnight moves and does not estimate an executable open-to-close trade.

| Trailing 20 sessions | Observations | Mean net portfolio | Mean TRI | Portfolio lagged | Mean next-day difference |
|---|---:|---:|---:|---:|---:|
| Index up, median flat or down | 126 | −1.25% | +1.00% | 77.0% | +0.69 bp |
| Both up | 1,499 | +3.32% | +3.97% | 62.4% | −0.96 bp |
| Index flat or down | 852 | −2.56% | −3.50% | 43.5% | −0.70 bp |

Divergence accounted for 7.75% of rising observations. Next-day relative performance after divergence flipped from −8.46 bp in 2016–20 to +15.08 bp in 2021–25. Added friction of 25 bp per round trip gave −9.53 and +15.57 bp respectively. Split windows each omit the final close in that interval. Overlapping observations share dates and holdings. These are descriptive averages, not independent trials or annual returns. The liquid cohort differs from index membership and individual security dividends are not fully verified. This test cannot identify which companies drove the index or establish a flow effect.

Keep the result for attribution. Avoid a mechanical switch into recent leaders. Before changing selection, compare prior-close portfolio weights with dated benchmark weights by size and sector, separating cash, allocation, within-sector returns and costs. Require publication-dated weights and classifications. Test any resulting rule on later data with matched exposure, costs and the existing risk limits.

[Calculation](delivery_leadership.py) · [Inputs and aggregate results](delivery_leadership_v1.json) · [Checks](test_delivery_leadership.py)
