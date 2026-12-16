# Quantitative equity research for the Nifty 500 scanner
16 December 2026 · Research brief and learning path · [27 annotated studies and index sources](Quant-Equity-Evidence.md)

## Decision in plain language

Keep the standard Rank-first paper candidate frozen while completing chronological testing. The scanner already uses mathematical trading rules. Its current weakness is proving that its choices earn enough after costs across different years. Start by measuring the value of each voluntary stock switch. Then test whether a stock is gaining more than its market and industry can explain. Neither idea has established an improvement here.

If a new holding gains 2.0% and the old one would have gained 1.8%, the advantage is 0.2 percentage points. At 0.125% on each side, selling one and buying the other costs about 0.25% on the switched amount. That leaves a **0.05-point disadvantage** before differences in slippage or later liquidation. This illustration uses equal capital and a common end date. It explains why a winning trade can still be a poor replacement.

## What the project already tells us

[Corrected comparison](NIFTY500_EXPANDED_BREADTH_RECOVERY.md) · January 2015 through 14 December 2026, ₹10 lakh initial account, 2,961 sessions, reconstructed membership. These are retrospective simulations. Historical membership, sector classifications and corporate actions remain incomplete.

| Standard Rank-first | Net CAGR | Closed-position win rate | Maximum decline |
|---|---:|---:|---:|
| 0.25% round trip | 14.32% | 52.83% | 24.31% |
| 0.50% round trip | 13.18% | 51.28% | 25.006% |

The doubled-cost run crosses the strict 25% ceiling before rounding. Base returns need another 0.68 percentage points to reach 15% and 10.68 points to reach 25%. No source below justifies projecting that gain. The earlier apparent protection from changing exposure reversed on the corrected calendar. This makes review-date sensitivity a priority.

- [Earlier volatility-adjusted ranking](EVIDENCE.md) failed to improve the original Breadth account. [Retention](NIFTY500_BUFFERED_COST_STUDY.md) reduced turnover but left almost no risk margin. Neither study used today's corrected comparison throughout.
- [Shorter momentum blend](NIFTY500_EXPANDED_SELECTION_STUDY.md) produced more entries and weaker returns. [Rank and regime probabilities](NIFTY500_CORE_RANK_CALIBRATION.md) failed their calibration comparison. A rank is not a probability.
- [Data readiness](NIFTY500_HISTORICAL_INPUT_READINESS.md) and [chronological design](NIFTY500_FIXED_CHRONOLOGY.md) explain why earlier calendar years cannot all be scored. Previously studied dates remain retrospective even if the code now processes them in order.

## Experiments in order

**1. Find costly switches before changing the rules.** On the frozen replay, identify discretionary replacements within each allocation. Exclude mandatory risk exits, corporate events, forced liquidations and new deposits. Report unmatched additions and exits separately. Where several names change, compare the capital-weighted incoming and outgoing baskets on equal switched capital. Use actual next-open eligibility and an identical 20-session horizon. Include dividends when verifiable, splits, costs and missed fills. Flag censored observations and report missingness by side. Never silently drop suspended losers.

Measure incoming return minus outgoing return minus incremental trading costs. Report by rank gap, liquidity, regime and year. Use 5 and 60 sessions as diagnostics only. If small upgrades lose after costs across years, predeclare a single minimum upgrade rule and rerun the whole cash account. A hypothetical avoided loss cannot be added directly to CAGR. Stop if the effect depends on one year or uncertain fills. See [cost studies 16–18](Quant-Equity-Evidence.md) and [Stanford’s trading-cost framework](https://web.stanford.edu/~boyd/papers/pdf/cvx_portfolio.pdf).

**2. Test stock-specific strength.** A stock up 10% while its peers gain 12% can be a weaker choice than one up 7% while peers gain 2%. That simple comparison motivates the following regression. It does not estimate its coefficients.

For each day d, fit a trailing 252-session regression ending at d−1. Model daily stock return as intercept + b × market return + c × (industry return − market return). Subtract the prediction from the observed return on d. Use a peer basket excluding the stock. Accumulate these surprises over the same 120- and 240-session lookbacks ending 20 sessions before the decision. Keep all other rules fixed. Compare against raw momentum with identical eligibility and volatility normalization. Report exclusions against the unfiltered baseline. Where dated industries are unavailable, test market-only separately and label static-industry results exploratory. See [studies 10–14](Quant-Equity-Evidence.md). This is a proposed adaptation, not a replication.

**3. Check stability before selecting anything.** Preserve the existing four staggered allocations. Shift the full schedule by zero through four sessions, keeping initial capital and common scoring dates fixed. Report median, range and worst drawdown across all five schedules. Never select the luckiest offset. Compare with the Nifty 500 total return index and the momentum style index, separating pre-launch history. Explain any mismatch in dividend accounting.

**4. Judge the outcome.** Keep the same next-open limits, prior-close order sizes, available cash, whole shares and combined daily volume allowance. Charge both cost levels. Report CAGR, win rate, mean net gain per closed position, peak loss, time to recovery including unrecovered periods, worst rolling year, turnover, idle cash and missed setups. Compare paired daily returns in contiguous date blocks. Report sample sizes and whether a few securities drive the difference. Sub-point movements are ties for comparisons. Absolute limits still apply. A four-to-five-point drawdown reduction for about one point of return may justify a separate paper trial if recovery and bad years remain acceptable. No automatic promotion.

**5. Check predictions on fresh observations.** Record the profile version, eligible names, scores and decision timestamp before observing outcomes. For a 20-session forecast, train only on labels whose exit was already observed. Hold all stocks on one date together. Compare mean squared probability error against the trailing pooled win rate and show actual win rates by forecast band with counts. Evaluate realized payoff separately. Preserve a fresh paper ledger and reuse evening decisions in the morning. Keep historical tuning separate from prospective evidence.

## Learning path and practical references

| Resource | What to take from it |
|---|---|
| [MIT Finance Theory I video lectures on portfolio theory](https://ocw.mit.edu/courses/15-401-finance-theory-i-fall-2008/pages/video-lectures-and-slides/portfolio-theory/) | Start here. Two holdings can share the same source of risk. Compare portfolio losses with individual stock losses. |
| [NPTEL Security Analysis and Portfolio Management](https://nptel.ac.in/courses/110107154) | Indian course for risk, diversification and performance evaluation. Use these topics to interpret the report. |
| [Narang, Inside the Black Box](https://onlinelibrary.wiley.com/doi/book/10.1002/9781118662717) | Accessible book on how forecasting, risk and execution fit together. Full access may require purchase or a library. |
| [NSE Nifty500 Momentum 50](https://www.niftyindices.com/indices/equity/strategy-indices/nifty500--momentum--50) | Local example of volatility-adjusted six- and twelve-month strength. Compare style exposure without claiming its backfilled returns were investable. |
| [NSE Nifty500 Quality 50](https://www.niftyindices.com/indices/equity/strategy-indices/nifty500--quality--50) | Reference for company quality. A historical score needs actual filing availability on the decision date. |
| [AQR, Fact, Fiction and Momentum Investing](https://www.aqr.com/Insights/Research/Journal-Article/Fact-Fiction-and-Momentum-Investing) | Practitioner arguments for momentum. Pair with momentum crash research in study 21 and distinguish long-only from long-short returns. |
| [AQR, Trading Costs of Asset Pricing Anomalies](https://www.aqr.com/Insights/Research/Working-Paper/Trading-Costs-of-Asset-Pricing-Anomalies) | Learn why turnover and capacity matter. Institutional execution estimates require local recalibration. |
| [An Introduction to Statistical Learning](https://www.statlearning.com/) | Free book and exercises. Focus on regression, resampling and regularization before complex models. |
| [Forecasting, Principles and Practice](https://otexts.com/fpptr/tscv.html) | Worked rolling-origin examples. Sketch one training cutoff and its later test period before writing a model. |
| [TimeSeriesSplit tutorial and reference](https://scikit-learn.org/stable/modules/generated/sklearn.model_selection.TimeSeriesSplit.html) | Apply splits to distinct trading dates. A gap measured in stock rows can still leak future labels. |
| [Probability calibration tutorial](https://scikit-learn.org/stable/auto_examples/calibration/plot_calibration_curve.html) | Plot predicted versus realized frequencies. A model that predicts 60% should win near 60% in a sufficiently large matching sample. |
| [A Backtesting Protocol in the Era of Machine Learning](https://people.duke.edu/~charvey/Research/Published_Papers/SSRN-id3275654.pdf) | Record all trials, including failures. Keep a genuinely untouched forward record to limit selection bias. |

The linked evidence review distinguishes full studies, abstracts and practitioner material. No external trading code was imported. These proposals leave scheduled research, paper positions and broker settings unchanged.
