# Nifty 500 drawdown, recovery and return attribution

Retrospective backtest · 1 January 2015 through 14 December 2026 · ₹10 lakh initial capital

## Fixed test

The retained month-end histories showed large, distinct declines into February 2016, March 2020, February 2023 and February 2025. The prior 15% peak-close exit hurt returns in the older fixed momentum study. Predeclare one different stock-level exit on the original industry-ranked Buffered Breadth account. On the first completed close below the lowest close of the prior 20 contiguous exchange sessions, freeze that price floor. A second consecutive close below the same floor confirms a full exit. A missing or locked session clears unconfirmed evidence. A close back at or above the floor also clears it. The sell uses the next available raw open. A verified share action, lock or missing open can defer a confirmed order. Confirmed exits cancel an overlapping sleeve buy. After sale, ordinary eligibility and the next scheduled sleeve review govern re-entry without an additional cooldown.

The reference ranking, sizing, industry caps, breadth exposure and ordinary review exits are common to both industry-ranked accounts. Plain Buffered Breadth and V3/V4 remain matched controls. The test compares 25, 35, 50 and 100 bps round-trip costs. The signals use the forward-normalized feature series for continuity through verified share changes. Simulated fills use observed raw prices.

## Measurement

Drawdown episodes start at a closing NAV peak, bottom at their lowest closing NAV, and end at the first recovery to that peak. The audit includes the five deepest distinct episodes and the longest episode at each cost, plus exact issuer and industry contribution for the strongest completed trough-to-peak recovery by percentage gain. Loss and recovery contributions reconcile to changes in account NAV, including modeled trade and liquidation friction.

Re-entry analysis follows the same instrument in the same sleeve after an executed floor exit. The five-session mark measures the stock's forward-normalized move from the exit open to the close five sessions later. A positive mark is a missed rise over that horizon and a negative mark is an avoided fall. The actual re-entry open measures relative repurchase cost where an eligible purchase occurred. These are price-path comparisons. They do not estimate what the ordinary sell rule, cash allocation or exposure would have done for that individual counterfactual position.

Benchmark attribution links each active return to an exact additive log-return contribution across 2,959 close-to-close intervals. The comparison uses the same 2,960 closes as the official gross Nifty 500 total-return index (TRI). The uninvested share of prior-close equity gets zero cash yield, creating relative drag when the index rises and a benefit when it falls. Book modeled fill charges and the change in estimated liquidation costs separately. The invested residual compares the gross portfolio return to the benchmark weighted by prior-close invested exposure. It combines stock selection, open trading and intraday exposure changes, exit timing, unsettled distributions and data coverage. Modeled fill charges are scenario inputs. The replay cannot infer realized execution impact or a pure security-selection effect.

The membership overlay and October 2026 industry labels are incomplete point-in-time evidence. The gross TRI credits dividend reinvestment, and the strategy replay does not credit every cash entitlement. A historical comparison on these inputs cannot establish out-of-sample robustness or live capacity.

## Results at matched costs

| Round-trip cost | Net CAGR, industry → exit | Instrument win rate | Max closing drawdown | Instrument entries | Trough to recovery |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 25 bps | 16.03% → 13.30% | 52.20% → 34.06% | 24.29% → 22.43% | 809 → 1,436 | 161 → 216 sessions |
| 35 bps | 15.53% → 12.67% | 51.32% → 34.09% | 24.24% → 22.92% | 809 → 1,428 | 163 → 222 sessions |
| 50 bps | 14.85% → 11.90% | 51.26% → 33.50% | 24.25% → 23.50% | 809 → 1,432 | 167 → 253 sessions |
| 100 bps | 12.79% → 8.95% | 48.99% → 32.09% | 25.92% → 26.01% | 806 → 1,430 | 175 → 280 sessions |

At 25 bps, the worst rolling 252-session return went from −17.85% for plain Buffered Breadth to −15.12% for industry-ranked Breadth and −17.94% for the exit trial. The corresponding shares of time underwater were 92.13%, 91.52% and 92.94%. The longest underwater streaks were 397, 422 and 646 sessions. The exit trial's worst drawdown shifted from March 2020 to a 22.43% drawdown ending 7 April 2025. It reduced the worst depth by 1.86 points at 25 bps while lengthening the recovery and materially regressing in CAGR and win rate. At 100 bps it failed the 25% drawdown ceiling as well. **Reject the fixed exit.** It missed even the 15% fallback floor at every cost.

The rule executed 2,287 sleeve-level exits at 25 bps. Of 2,284 with five-session marks, 1,202 were followed by a rise, 1,081 by a fall and one was flat. The median move was +0.42%. The trial later bought the same instrument in the same sleeve after 1,686 of these exits, with a median delay of 17 sessions. Of those repurchases, 1,179 came at a higher action-normalized open and 506 at a lower one, with one unchanged. The median repurchase premium was 5.60%, before fees. The full account's modeled charges rose from ₹2.57 lakh to ₹3.30 lakh while average exposure fell from 61.17% to 52.12%. These observed price paths show the cost of repeated exits and later repurchases under the fixed rule.

## Drawdowns and recoveries at 25 bps

| Industry peak → trough | Industry depth | Industry recovery | Plain depth at same trough | Plain recovery | Largest industry-ranked issuer losses |
| --- | ---: | --- | ---: | --- | --- |
| 10 Feb → 23 Mar 2020 | 24.29% | 13 Nov 2020 · 161 sessions | 24.89% | 23 Nov 2020 · 167 sessions | AVANTIFEED, ADANIENT, ADANIGREEN |
| 19 Aug 2015 → 12 Feb 2016 | 20.73% | 10 May 2017 · 304 sessions | 22.31% | 31 Mar 2017 · 279 sessions | CEATLTD, IDBI, TATAELXSI |
| 15 Jul 2024 → 3 Mar 2025 | 20.19% | 22 Jul 2025 · 95 sessions | 23.99% | 12 Nov 2025 · 171 sessions | HUDCO, DEEPAKFERT, GODFRYPHLP |
| 17 Jan → 20 Jun 2022 | 16.41% | 16 Aug 2023 · 287 sessions | 15.72% | 13 Sep 2022 · 58 sessions | KPITTECH, HFCL, GMDCLTD |
| 8 Feb → 13 Mar 2024 | 14.15% | 21 May 2024 · 44 sessions | 15.38% | 4 Jul 2024 · 75 sessions | ITI, GMDCLTD, HBLENGINE |

The strongest completed recovery for both original accounts started on 23 March 2020. Industry-ranked Breadth gained 32.23% by 13 November, a ₹3.89 lakh rise in NAV. Chemicals contributed about ₹98,162, Power ₹86,824, Healthcare ₹53,982 and Capital Goods ₹52,462. ADANIGREEN, DEEPAKNTR, ESCORTS and GRANULES were the largest positive issuer contributors. The ordinary buffered rank recovered 33.96% by 23 November. These are marked contributions within distinct portfolios that held different instruments and weights.

## What explains the return gap

At 25 bps, industry-ranked Buffered Breadth earned 16.03% net CAGR versus 15.82% for the plain rank and 12.44% for the gross Nifty 500 TRI. The industry rank beat the TRI in 57.42% of the overlapping three-year windows. Its weakest three-year excess CAGR was −7.59 points. The result sits **8.97 percentage points below 25% and 13.97 below 30%**, the primary target. Its history passes the numerical fallback band at 25 and 35 bps only. The primary range is the research goal, with 15% to below 25% considered only as the fallback. The hard 25% drawdown cap and separate win-rate and materiality gates remain in effect.

| Industry rank, 25 bps | Matched intervals | Mean prior-close invested | Cash exposure | Invested selection and timing residual | Modeled fill charges | Reserve change | Active vs TRI |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| All | 2,959 | 61.11% | −52.08 | +100.54 | −10.69 | −0.24 | +37.53 |
| Rally | 1,193 | 65.14% | −28.45 | +61.96 | −4.61 | −0.84 | +28.06 |
| Sideways | 943 | 63.39% | −20.04 | +15.22 | −3.06 | −0.05 | −7.93 |
| Bear | 823 | 52.64% | −3.58 | +23.35 | −3.02 | +0.65 | +17.40 |

Contributions are additive log-return points over the period. To reach 25–30% CAGR on this matched span would require roughly another 89–136 log-return points. Modeled fill charges are about 11 log points over the entire span, so execution-cost savings alone cannot bridge the gap. Cash exposure had its largest opportunity cost in rallies. The account still beat the TRI on those labeled sessions because its invested residual was strong. Sideways was the only regime where it lagged the TRI in aggregate. The short-horizon bear label can include TRI gains on the following day, which explains the negative cash contribution there.

Relative to the plain rank, the industry rank added about 2.22 active log points overall. It improved sideways active contribution from −13.62 to −7.93 and bear from +14.04 to +17.40, while rally contribution dropped from +34.89 to +28.06. The tested exit then cut active return to +9.04 log points, with a larger cash drag and modeled cost, and a smaller invested residual. Its worst drawdown improvement did not compensate for the loss in return and accuracy.

**Next return hypothesis.** Test a separate, causal source of fresh entries between the staggered reviews. Start with stocks already passing the liquidity, trend and leadership universe, and predeclare a distinct close-based acceleration or relative-strength trigger. Evaluate the new events for incremental coverage, no duplicate exposure and after-cost quality where idle sleeve cash actually exists. Hold current risk budgets and exits fixed initially. Use the rally and sideways opportunity gaps to judge the source of return, then require the full comparative gates. This run changes neither ranking nor deployment.

[Full matched results, issuer and recovery attribution, TRI components, and exit/re-entry ledger](nifty500_buffered_downside_study.json)

## Reproduce

```sh
export PYTHONPATH=.:research/rotation_challenger
.venv/bin/python research/rotation_challenger/portfolio_research.py \
  --buffered-downside-study "$HOME/SwingTradingAIAssistantData"
```
