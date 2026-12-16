# Nifty 500 pullback-and-reclaim entry timing

Retrospective backtest · 1 January 2015 through 14 December 2026 · ₹10 lakh initial capital

## Fixed experiment

Use the original industry-ranked Buffered Breadth shortlist. For a newly planned sleeve buy, freeze the review close, share quantity and opening limit from the immediate-entry planner. In the next five completed exchange sessions, require a close at or below 97% of that anchor, then a close on a later session at or above 99%. Submit one simulated order for the following open at the original limit, including when a fifth-session confirmation makes the attempt fall on session six. Cancel on missing observations, blocked membership, a verified share-unit action, a lock or an announced exit. A missed open is final. No other timing thresholds were tried.

The continuous arm holds the original cash reservation and never reallocates it to a lower-ranked name while waiting. Retained-position additions, sells, portfolio exits, review dates, ranking, breadth and sizing logic use the reference rules. The change can create different subsequent holdings and cash. The account-level differences include those downstream effects. The simulated buys use raw opening prints and the existing modeled friction. There is no daily order placement.

## Opportunity measurement

The standalone sample has the same ranks and review schedule and ignores sleeve budget and existing holdings. Repeated appearances of the same instrument within five sessions of its previous shortlist appearance count as continuing setups, leaving the first appearance in each run for return analysis. The continuous portfolio keeps all separately planned sleeve orders and reconciles flat-to-long instrument counts across sleeves.

For isolated signal marks, compare the two timing policies using a shared exit at the review-plus-ten-session close and a separate five-session holding period from each observed fill, with the entry session counted as day one. Use the forward-normalized prices for returns and charge each side half the stated round-trip cost. A resolved non-fill is cash at zero return. A filled entry with missing outcome evidence or an incomplete window remains unmarked. Also report the paired subset with both executable openings and complete marks. The paired comparison is conditional on eventual confirmation and has selection bias. All-opportunity results account for waiting through the non-fills.

The benchmarked input has a dated membership overlay and October 2026 industry labels, with incomplete cash entitlements in the portfolio. Corporate actions with verified share-unit changes are accounted for. Unresolved event risk and opening liquidity are limited by the historical evidence. Review and market-regime groups overlap in their forward outcomes, so the summaries are descriptive.

## Entry frequency and paired returns

The 592 reviews produced 5,916 shortlist rows, of which 4,496 were continuing appearances. Of the 1,420 distinct setups, 1,386 passed the immediate opening limit and entry checks. The pullback rule filled 96, or 6.76% of all setups. The other 1,324 resolved as 1,293 expired, 19 above the opening limit, eight blocked by eligibility, two canceled on a verified share action and two pending at the cutoff. Immediate entry had 32 openings above its limit, one action cancellation and one eligibility block.

Of the 96 pullback fills, 94 (97.92%) already had an executable immediate entry. The only two incremental executable entries were setups whose immediate open exceeded the frozen limit. The rule primarily delayed or removed existing opportunities.

| Sample at 25 bps | Setups with outcomes | Immediate mean net | Pullback mean net |
| --- | ---: | ---: | ---: |
| All resolved, common exit | 1,416 | +0.72% | +0.04% |
| Both entries filled, common exit | 94 | +1.35% | +0.44% |
| All resolved, five-session hold | 1,418 | +0.12% | +0.04% |
| Both entries filled, five-session hold | 94 | +1.24% | +0.56% |

The mean common-exit mark includes a zero for a resolved no-fill. Four setups lacked a comparable common-exit outcome and two lacked comparable five-session outcomes because observations ended at the evaluation cutoff. On the 94 paired trades, immediate entry also won more often at both exit definitions. The common-exit mean favored immediate entry in all three regimes both across all resolved setups and within the paired subset. The paired five-session mean favored pullback entry in rallies (+2.63% versus +2.25% across 27 marks) and favored immediate entry in sideways and bear regimes.

| Decision regime | Setups | Immediate fills | Pullback fills | Expired | All resolved common-exit mean at 25 bps, immediate → pullback |
| --- | ---: | ---: | ---: | ---: | ---: |
| Rally | 577 | 569 | 27 | 540 | +0.99% → +0.12% |
| Sideways | 441 | 435 | 39 | 392 | +0.46% → +0.01% |
| Bear | 402 | 382 | 30 | 361 | +0.62% → −0.04% |

| Year | Setups | Immediate fills | Pullback fills | Expired | All resolved common-exit mean at 25 bps, immediate → pullback |
| --- | ---: | ---: | ---: | ---: | ---: |
| 2015 | 101 | 101 | 11 | 89 | −0.11% → +0.17% |
| 2016 | 123 | 123 | 9 | 112 | −0.09% → −0.01% |
| 2017 | 106 | 106 | 10 | 96 | +2.07% → +0.25% |
| 2018 | 113 | 111 | 9 | 102 | −0.71% → −0.07% |
| 2019 | 134 | 134 | 5 | 127 | +0.23% → +0.04% |
| 2020 | 114 | 109 | 8 | 102 | +1.37% → +0.32% |
| 2021 | 110 | 104 | 7 | 102 | +1.07% → −0.09% |
| 2022 | 124 | 113 | 7 | 116 | +0.67% → −0.01% |
| 2023 | 132 | 131 | 5 | 125 | +2.47% → −0.02% |
| 2024 | 137 | 129 | 8 | 122 | +0.01% → +0.06% |
| 2025 | 129 | 129 | 13 | 112 | +0.73% → −0.14% |
| 2026 through 14 December | 97 | 96 | 4 | 88 | +1.04% → +0.04% |

## Continuous portfolio results

Each comparison uses 2,960 scored sessions. The run reproduced the existing industry reference, plain buffered momentum, V3 and V4 across the four cost scenarios. It reconciled the new arm's timing events to its opening buy ledger and instrument entries to closed plus open exposures.

| Round-trip cost | Net CAGR, immediate → pullback | Instrument win rate | Max closing drawdown | Instrument entries | Trough to recovery |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 25 bps | 16.03% → 3.03% | 52.20% → 48.46% | 24.29% → 7.06% | 809 → 266 | 161 → 486 sessions |
| 35 bps | 15.53% → 2.95% | 51.32% → 47.88% | 24.24% → 7.09% | 809 → 265 | 163 → 487 sessions |
| 50 bps | 14.85% → 2.83% | 51.26% → 47.88% | 24.25% → 7.13% | 809 → 265 | 167 → 487 sessions |
| 100 bps | 12.79% → 2.48% | 48.99% → 46.33% | 25.92% → 7.53% | 806 → 265 | 175 → 175 sessions |

At 25 bps, 364 of 5,091 cash-funded new-sleeve plans filled after a reclaim. The other plans include 4,597 expiries, 75 over-limit openings, 33 eligibility blocks, nine action cancellations, four locks and nine pending at cutoff. These are sleeve plans. A new sleeve holding can add to an investment already open in another sleeve, so this count differs from instrument entries.

Average exposure fell from 61.17% to 11.83% at 25 bps. The worst rolling 252-session return improved from −15.12% to −5.56%, while recovery from the maximum drawdown lengthened. At 25 bps, mean daily net returns declined in rally (9.38 to 1.85 bps across 1,193 sessions), sideways (5.04 to 0.93 across 944) and bear (4.03 to 0.72 across 823). The prior-close median 20-session cohort return defines rally above +2%, bear below −2% and sideways in between. The trial also lagged in each regime at the three higher costs.

**Rejected as a replacement.** The rule reduced drawdown with much lower exposure. It missed the 15% CAGR floor and materially regressed against immediate entry in CAGR and win rate at all costs. Both opportunity comparisons favored the immediate reference overall, including among the 94 setups where both entries filled. The reference stays in place for research, and this run changes no scheduled profile. [Full matched results and event ledger](nifty500_buffered_pullback_study.json)

## Reproduce

```sh
export PYTHONPATH=.:research/rotation_challenger
.venv/bin/python research/rotation_challenger/portfolio_research.py \
  --buffered-pullback-study "$HOME/SwingTradingAIAssistantData"
```
