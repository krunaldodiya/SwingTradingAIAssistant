# Daily Rank-First downside sizing

**17 December 2026 IST · Exploratory historical comparison**

The frozen rule from PRD commit `8c05fed2` scales the reviewed sleeve's native target weights by 0.8 only when the dated liquid cohort's median 20-session return is strictly below −2% at the decision close. Exactly −2%, sideways, rally and unknown dates retain their original sizing. A native 50% sleeve target becomes 40% on an affected close. A native 100% sleeve target becomes 80%. The switch never reallocates weight to another name. The other three sleeves keep their existing state and schedule.

The control uses Rank-First daily with top-20 incumbent retention only on sideways reviews. Both accounts share the corrected Nifty 500 EQ inputs, eligibility and ranks, the four-sleeve cycle, ₹10 lakh starting capital, next-open price limits, whole shares, cash and liquidity checks, and mandatory exits. Costs are 25 and 50 bps round trip. The replay requires the cost-matched control NAV and fill hashes and the same dated decision-cohort observations before it reports the challenger.

## Result

**The sizing rule reduced both major drawdowns, but the 50 bps account still exceeded the 25% ceiling.** Full-window maximum drawdown fell by 1.76 pp to 24.48% at 25 bps and by 2.96 pp to 25.71% at 50 bps. The deepest remaining loss moved to August 2015–June 2016 at both costs. Peak-to-recovery time for that worst episode was 396 and 424 sessions, versus 494 and 496 for the costs' respective control worst episodes. The episode comparison below also shows recovery on identical starting dates.

Full CAGR fell by 0.12 and 0.32 pp, and win rate by 0.90 and 0.86 pp. Those changes are within the one-point practical tie band, but both CAGR values are below the 15% fallback target. Net profit fell by ₹0.65 lakh and ₹1.37 lakh, respectively. Keep the rule exploratory.

The reduction was applied on 735 verified bear reviews at both costs. All 735 had a nonempty native target. Gross exposure fell by 2.37 and 2.41 pp for the full period, turnover by ₹0.93 crore and ₹1.46 crore, and fees by ₹11,645 and ₹36,483. Both costs' worst rolling 252-session losses narrowed, from −19.76% to −18.51% at 25 bps and from −21.21% to −20.71% at 50 bps.

| Window | Cost | Account | Net CAGR | Net profit ₹L | Win rate | Max drawdown | Peak to recovery | Mean exposure | Mean cash | Turnover ₹Cr | Fees ₹L |
|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 2015–25 | 25 bps | Sideways control | 14.07% | 32.57 | 50.10% | 26.25% | 494 | 70.56% | 29.53% | 42.85 | 5.36 |
| 2015–25 | 25 bps | Bear 80% | 14.06% | 32.50 | 49.41% | 24.48% | 396 | 68.16% | 31.93% | 42.16 | 5.27 |
| 2015–25 | 50 bps | Sideways control | 11.71% | 23.81 | 48.21% | 28.68% | 496 | 70.57% | 29.61% | 36.87 | 9.22 |
| 2015–25 | 50 bps | Bear 80% | 11.38% | 22.72 | 47.49% | 25.71% | 424 | 68.15% | 32.02% | 35.75 | 8.94 |
| 2015–Dec 14 2026 | 25 bps | Sideways control | 14.89% | 42.53 | 50.00% | 26.25% | 494 | 70.46% | 29.62% | 50.11 | 6.26 |
| 2015–Dec 14 2026 | 25 bps | Bear 80% | 14.77% | 41.88 | 49.10% | 24.48% | 396 | 68.10% | 31.99% | 49.18 | 6.15 |
| 2015–Dec 14 2026 | 50 bps | Sideways control | 12.49% | 30.81 | 48.21% | 28.68% | 496 | 70.48% | 29.70% | 42.58 | 10.64 |
| 2015–Dec 14 2026 | 50 bps | Bear 80% | 12.16% | 29.44 | 47.36% | 25.71% | 424 | 68.07% | 32.10% | 41.12 | 10.28 |

Exposure uses gross marked holdings divided by net NAV. Cash uses the same denominator. Net NAV reserves estimated liquidation fees, so the two displayed percentages may sum to slightly more than 100%.

## Matched drawdown and recovery windows

The 2018–20 decline was 3.48 pp shallower at 25 bps and 3.11 pp shallower at 50 bps. Through the same recovery endpoints, net returns from the reference peak were 2.34 and 2.35 pp higher, even though the climb from the shallower trough was smaller. The 2024–26 decline was 1.89 and 0.82 pp shallower. By the control recovery dates the trial was 0.26 pp behind at 25 bps and 0.07 pp ahead at 50 bps. At 25 bps it regained its own July 2024 peak-date NAV one trading session later than the control.

| Episode | Cost | Account | Matched peak → trough | Trough → control recovery | Peak → control recovery | Regained own peak-date NAV | Avg. exposure decline / recovery |
|---|---:|---|---:|---:|---:|---|---:|
| 2018–2020 | 25 bps | Sideways control | -26.25% | +36.57% | +0.73% | 2020-09-10 | 62.87% / 67.34% |
| 2018–2020 | 25 bps | Bear 80% | -22.77% | +33.45% | +3.06% | 2020-09-02 | 59.87% / 64.29% |
| 2018–2020 | 50 bps | Sideways control | -28.68% | +40.65% | +0.31% | 2020-09-14 | 62.83% / 66.71% |
| 2018–2020 | 50 bps | Bear 80% | -25.57% | +37.93% | +2.66% | 2020-09-14 | 59.81% / 64.68% |
| 2024–2026 | 25 bps | Sideways control | -24.59% | +32.76% | +0.12% | 2026-11-27 | 61.61% / 67.94% |
| 2024–2026 | 25 bps | Bear 80% | -22.69% | +29.17% | -0.14% | 2026-11-30 | 57.54% / 65.66% |
| 2024–2026 | 50 bps | Sideways control | -25.50% | +35.26% | +0.77% | 2026-12-08 | 61.44% / 68.57% |
| 2024–2026 | 50 bps | Bear 80% | -24.68% | +33.89% | +0.85% | 2026-12-08 | 57.32% / 66.26% |

Both cost-matched reference periods started 7 September 2018 and troughed 23 March 2020. Their recovery dates were 10 and 14 September 2020. The later references both started 31 July 2024. At 25 bps the trough and recovery were 3 March 2025 and 27 November 2026. At 50 bps they were 7 April 2025 and 8 December 2026. The JSON includes cash, turnover and fees for the decline and recovery segments.

## Verification

The frozen control NAV, fills and account metrics reproduced exactly at both costs. All four accounts reconciled in both windows with zero unresolved held events or unpriced held sessions. Annual NAV products, cost-to-turnover ratios, phase counts, and compounded matched-episode returns were checked. The focused rotation suite passed all 279 tests. The underlying engine and control artifact hashes are unchanged.

Evidence SHA-256 `9dcc29e42ebcf0294e73c5ac7db5065ee86ed540f195ac045657ba79e6fe2cc1`. [Sanitized matched accounts](nifty500_rank_first_daily_downside_2026-12-17_v1.json) · [Frozen sideways-retention controls](nifty500_rank_first_daily_sideways_retention_2026-12-17_v1.json)

## Reproduction

```sh
PYTHONHASHSEED=0 PYTHONPATH=.:src .venv/bin/python research/rotation_challenger/portfolio_research.py \
  --nifty500-rank-first-daily-downside "$HOME/SwingTradingAIAssistantData"
```

The archive supports a retrospective comparison with the existing membership and industry evidence limitations. The 2025 view cuts the continuous account at 31 December 2025, retaining the original inception, trading cycle and costs. The full window ends 14 December 2026. Net profit equals ending marked NAV less starting capital. Closed instrument win rates are flat-to-flat and after fees. Drawdown magnitudes are shown as positive losses. Recovery is measured from the prior peak, in trading sessions.

Matched episode windows use the deepest cost-matched control episode whose trough fell in each requested era. Both accounts use the same reference peak, trough and recovery dates for period returns and activity. A separate column records when each account first regained its own NAV from the reference peak date after the reference trough. Episode selection is retrospective reporting only. Decision weights use the cohort observed at each close. Neither the episode dates nor the following session's quotes influence the decision.
