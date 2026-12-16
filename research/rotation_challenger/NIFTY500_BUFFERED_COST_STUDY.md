# Nifty 500 Buffered Breadth cost and turnover study

Retrospective research · 1 January 2015 through 14 December 2026 · ₹10 lakh initial capital

## Fixed paired test

The reference is industry-ranked Buffered Breadth with its existing 2% size-adjustment buffer. At 25 bps, exits from the sleeve selection basket accounted for 43.54% of executed notional, and purchases opening sleeve positions accounted for 42.14%. Together they accounted for 85.67% of gross turnover. Existing positions' adds and trims accounted for the remaining 14.33%. Same-open opposing fills across sleeves were zero. Full basket removals include real losses of eligibility and follow-through, so the total is an opportunity to investigate near-cutoff changes rather than an estimate of avoidable turnover. [Baseline turnover evidence](nifty500_buffered_cost_audit.json)

Test one fixed change. At an actual sleeve review, shift the ordering priority of an already-held, still-eligible name by two places on the complete industry-adjusted rank. Resolve a shifted tie in favor of the incumbent, then original rank order. Reapply the existing two-per-industry selection cap, equal target weight, breadth scaling and 2% size buffer. A holding missing from the eligible rank cannot benefit. Review cadence, cash sufficiency, exit checks and next-open execution remain identical. The two-place margin represents two of ten sleeve slots and is fixed before any paired result. No margin search or other strategy change is in scope.

Replay the reference and the retention rule at 25, 35, 50 and 100 bps round trip. Verify whether the rule lowers executed gross turnover and turnover relative to NAV. Report net CAGR, closed-instrument win rate, drawdown, recovery, prior-close regime results, and instrument-entry counts. Use the existing 1.00-point materiality rule and independent 15% fallback and 25% absolute drawdown gates. A drawdown or return failure cannot be offset by fee savings.

## Matched cost and recovery evidence

Each account used the same 2,960 scored sessions, starting capital, provider bars and corporate-action evidence. Older 25, 50 and 100 bps benchmarked records were replayed. The 35 bps run is new. Costs are modeled symmetric round-trip friction, with half charged on each executed side. [Four-profile audit, including exact V3 and V4 controls, regimes and fills](nifty500_buffered_cost_audit.json)

| Cost | V3 net CAGR | V4 net CAGR | Buffered momentum net CAGR | Buffered industry net CAGR | Industry flat-to-long entries | Industry instrument win rate | Industry max DD | Industry trough to recovery |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 25 bps | 8.56% | 4.64% | 15.82% | 16.03% | 809 | 52.20% | 24.29% | 161 sessions |
| 35 bps | 8.07% | 3.24% | 15.50% | 15.53% | 809 | 51.32% | 24.24% | 163 sessions |
| 50 bps | 6.38% | 2.29% | 14.78% | 14.85% | 809 | 51.26% | 24.25% | 167 sessions |
| 100 bps | 1.99% | −1.63% | 12.86% | 12.79% | 806 | 48.99% | 25.92% | 175 sessions |

The worst industry-ranked trough was 23 March 2020 in every cost scenario. The industry-ranked and plain buffered 35 bps results are within 1.00 point on all three promotion measures. Industry-ranked Buffered Breadth clears both absolute fallback gates at 25 and 35 bps. Its 50 bps CAGR falls below the return floor, and its 100 bps account misses both the return floor and the drawdown ceiling.

| Cost | Buy fills | Sell fills | Closed instrument episodes | Open instruments | Total modeled fees | Rally mean daily net | Sideways mean daily net | Bear mean daily net |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 25 bps | 2,898 | 2,675 | 795 | 14 | ₹2,56,502 | +9.375 bps | +5.043 bps | +4.029 bps |
| 35 bps | 2,886 | 2,674 | 795 | 14 | ₹3,47,291 | +9.183 bps | +4.871 bps | +3.873 bps |
| 50 bps | 2,892 | 2,693 | 796 | 13 | ₹4,75,004 | +8.907 bps | +4.683 bps | +3.630 bps |
| 100 bps | 2,875 | 2,666 | 792 | 14 | ₹8,28,358 | +7.986 bps | +4.027 bps | +3.079 bps |

Rally, sideways and bear include 1,193, 944 and 823 sessions respectively. They use the prior close's cross-sectional median 20-session return above +2%, between −2% and +2%, and below −2%. The positive bear-day arithmetic average is descriptive and can coexist with a large cumulative drawdown. Exposure was roughly 66% on rally days, 63% on sideways days, and 52% on bear days. The JSON includes regime turnover, fees, exposure and activity. Counts reconcile from individual fills to instrument episodes, including the still-open positions.

## Paired retention result

| Cost | Net CAGR reference → retention | Instrument win rate reference → retention | Max DD reference → retention | Gross turnover change | Modeled fees saved | Trough to recovery reference → retention |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 25 bps | 16.03% → 16.31% | 52.20% → 51.42% | 24.2927% → 24.9857% | −3.98% | ₹10,220 | 161 → 160 sessions |
| 35 bps | 15.53% → 16.00% | 51.32% → 51.56% | 24.2368% → 24.9900% | −2.61% | ₹9,051 | 163 → 160 sessions |
| 50 bps | 14.85% → 15.31% | 51.26% → 50.69% | 24.2533% → 25.00047% | −2.78% | ₹13,184 | 167 → 161 sessions |
| 100 bps | 12.79% → 13.31% | 48.99% → 48.90% | 25.9173% → 25.0354% | −1.95% | ₹16,185 | 175 → 162 sessions |

The rule changed 179–181 of the 592 sleeve reviews, depending on the cost-dependent holdings. Annualized gross turnover relative to prior NAV declined from about 715–716% to 681–682%, or about 4.7% proportionally. At 25/35/50/100 bps, instrument entries fell from 809/809/809/806 to 752/749/740/743. Higher after-cost returns were all practical ties under the 1.00-point rule. Net average daily returns improved modestly in rally and sideways regimes and declined in bear regimes at every cost. Recovery from maximum drawdown was one to 13 sessions faster.

The 50 bps result clears the 15% return floor and fails the strict 25% drawdown cap by **0.00047 percentage points**. At 25 and 35 bps the rule has less than 0.02 percentage points of drawdown headroom. At 100 bps both absolute gates fail. Keep retention as a cost-reduction research variant. The incumbent candidate provides more drawdown headroom at the three lower costs. These results use the same incomplete historical membership overlay, October 2026 industry classification and modeled corporate-action and opening-fill rules as the prior accounts. There is no walk-forward evidence in this study. [Paired retention, reconciled fills and regime evidence](nifty500_buffered_retention_study.json)

## Reproduce

```sh
runner=research/rotation_challenger/portfolio_research.py
export PYTHONPATH=.:research/rotation_challenger
.venv/bin/python "$runner" --buffered-cost-audit "$HOME/SwingTradingAIAssistantData"
.venv/bin/python "$runner" --buffered-retention-study "$HOME/SwingTradingAIAssistantData"
```
