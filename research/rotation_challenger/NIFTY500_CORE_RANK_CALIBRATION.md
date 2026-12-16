# Nifty 500 core rank calibration

16 December 2026 IST · corrected lagged rank-first membership · 1 January 2015 to 14 December 2026 · retrospective research

**Reject the proposed expected-payoff tie-break.** Grouping the existing rank by quintile and prior-close regime increased Brier loss versus the strictly prior pooled frequency at both costs. The estimated positive-payoff subset returned slightly more at 25 bps and less at 50 bps, with no repeatable benefit across regimes. The predeclared screen failed and no portfolio tie-break was run.

| Round-trip cost | Scored | Pooled Brier | Stratified Brier | Pooled mean net return among positive-payoff forecasts | Stratified mean net return among positive-payoff forecasts |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 25 bps | 55,254 | 0.251131 | 0.251222 | 0.8413% | 0.8958% |
| 50 bps | 55,254 | 0.251298 | 0.251435 | 0.7188% | 0.6952% |

| Regime | Scored | 25 bps Brier reduction | 25 bps payoff lift | 50 bps Brier reduction | 50 bps payoff lift |
| --- | ---: | ---: | ---: | ---: | ---: |
| Bear | 12,820 | −0.002351 | −0.2237 pp | −0.002278 | −0.6611 pp |
| Rally | 24,500 | −0.000200 | +0.1395 pp | −0.000275 | +0.1307 pp |
| Sideways | 17,934 | +0.001673 | −0.0485 pp | +0.001581 | −0.1196 pp |

Lower Brier is better. The Brier reduction is pooled minus stratified. Payoff lift compares the realized arithmetic mean among each model's positive expected-payoff forecasts. The models can select different observations. At 25 bps the pooled rule selected 50,741 and the stratified rule selected 47,239. They selected 46,085 and 42,071 at 50 bps. These are unit-trade outcomes, without portfolio sizing, netting, or a capital constraint.

## Forecast timing and coverage

The review basket supplies every stock that passes the existing rank eligibility, before shortlist or account restrictions. The hypothetical trade enters at the next session open if it is eligible and within the existing 3% buy limit. It is marked at the close of the twentieth trading session, counting the entry session as one. Daily rows must cover the complete holding interval. Cases with a retained share action, dividend, action quarantine, transfer lock, or announced exit in the holding window are excluded. The outcome is positive net price return. The two cost arms charge half the round-trip bps at each side once.

Forecasts use fixed rank quintiles and the regime measured at the preceding close. Each training stratum needs 100 observations across at least ten earlier review dates. If it falls short, use the same earlier pooled outcomes, with the same minimum. A review cohort can enter training only on a decision date strictly later than its twentieth session. Conditional historical mean gain and mean nonpositive return are combined with the estimated win probability to get expected payoff. The outcome and forecast timestamps are checked by the existing probability measurement evaluator.

The 592 reviews yielded 64,563 candidate observations. There were 56,056 resolved outcomes and 55,254 matched scored forecasts after the history minimum. The 8,507 unresolved outcomes include 7,285 action or forced-exit uncertainties, 561 opens above the limit, 72 execution-day eligibility failures, 19 incomplete price paths and 570 right-censored cases. The pooled fallback supplied 1,154 of 63,674 forecasted observations. At 25 bps, 55,102 of the 55,254 scored stratified forecasts lie in the 40–60% probability bin. Their mean prediction is 51.70% and observed win rate is 51.30%. The 152 cases in the 20–40% bin averaged 38.09% predicted and 66.45% observed.

The holding intervals overlap across reviews and stocks share market shocks. These Brier and payoff comparisons are descriptive and can be affected by excluded action windows and fallback membership. They carry no independent or walk-forward validation claim.

## Reproduce

```bash
PYTHONPATH=.:research/rotation_challenger .venv/bin/python research/rotation_challenger/portfolio_research.py --nifty500-core-rank-calibration "$HOME/SwingTradingAIAssistantData"
```

[Exact calibration, year/regime bins, counts and payoff comparisons](nifty500_core_rank_calibration.json)
