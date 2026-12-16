# Nifty 500 rank-priority capital and liquidity sensitivity

Retrospective backtest · 1 January 2015 through 14 December 2026 · ₹10 lakh to ₹10 crore

## Matched setup

Both allocation policies start from the same industry-ranked Buffered Breadth shortlist. One reserves cash alphabetically and the other follows shortlist rank. Use five starting balances, two base costs and four execution scenarios at each base cost. The uncapped arms at 25 and 50 bps isolate starting-capital scaling. The uncapped 45 and 70 bps arms isolate the extra cost. Applying 1% and 0.5% caps at those same elevated costs isolates the additional participation effect. There is no leverage or reuse of same-open sale proceeds for buy reservations.

The reference amount is the median raw close times volume over the preceding 20 exchange sessions. A missing print contributes zero to its trailing window. The execution-day volume is excluded even when the retained archive contains it. Both buys and sells spend the same gross security/session budget in observed opening-price notional. One account-wide budget serves the four staggered sleeves in fixed phase order. The audit aggregates the actual fills again from the ledger by security and date, including both sides and every sleeve. All executable quantities are whole shares. Fractional units arising from a verified corporate action remain marked as unresolved holdings, with no synthetic fill or unsupported cash entitlement.

Capped buy residuals expire. A capped sell can retry at a later eligible observed open. Repeated attempts can contribute to clipping counts and notionals. The comparison has no auction queue, order-book depth or market-impact calibration. A fraction of past full-day turnover is a scenario limit. Open fills and the extra 20 bps are model assumptions. The accounts use the same incomplete historical membership reconstruction, October 2026 industry labels and retained corporate-action terms as prior replays.

## Capital and cost sensitivity

The 80 accounts cover 2,960 scored sessions each. They reproduce all four saved ₹10 lakh, 25/50 bps baselines, including closed-position accuracy, turnover, fees and instrument-entry counts. The saved fills already used whole shares in those four paths. The capacity runs generated zero fractional fills and had zero marked fractional residuals at the cutoff.

Net CAGR in each cell is **alphabetical → rank-first**. The cap columns use the same charged cost as the stressed uncapped column.

| Capital | Base cost | Base uncapped | +20 bps uncapped | 1% cap +20 bps | 0.5% cap +20 bps |
| --- | ---: | ---: | ---: | ---: | ---: |
| ₹10 lakh | 25 bps | 16.03% → 17.78% | 15.08% → 17.11% | 15.08% → 17.11% | 15.08% → 17.11% |
| ₹10 lakh | 50 bps | 14.85% → 16.93% | 14.20% → 16.04% | 14.20% → 16.04% | 14.20% → 16.04% |
| ₹25 lakh | 25 bps | 16.07% → 17.80% | 15.24% → 16.97% | 15.24% → 16.97% | 15.24% → 16.97% |
| ₹25 lakh | 50 bps | 15.04% → 16.71% | 14.18% → 15.94% | 14.18% → 15.94% | 14.18% → 15.94% |
| ₹1 crore | 25 bps | 16.11% → 17.74% | 15.27% → 16.95% | 15.27% → 16.95% | 15.26% → 16.91% |
| ₹1 crore | 50 bps | 15.05% → 16.73% | 14.22% → 15.91% | 14.22% → 15.91% | 14.21% → 15.91% |
| ₹5 crore | 25 bps | 16.06% → 17.76% | 15.22% → 16.94% | 15.46% → 17.10% | 15.57% → 16.91% |
| ₹5 crore | 50 bps | 15.02% → 16.75% | 14.20% → 15.93% | 14.40% → 16.12% | 14.54% → 15.99% |
| ₹10 crore | 25 bps | 16.05% → 17.76% | 15.22% → 16.95% | 15.57% → 16.92% | 14.27% → 15.31% |
| ₹10 crore | 50 bps | 15.02% → 16.74% | 14.19% → 15.93% | 14.56% → 15.99% | 13.53% → 14.58% |

Rank-first raised net CAGR by **1.04–2.08 percentage points** in the 40 paired conditions. Its instrument win rate had no material regression versus alphabetical under the one-percentage-point rule. This performance advantage did not ensure the absolute drawdown requirement. Of the 40 rank-first arms, 30 breached 25% closing drawdown, versus 24 alphabetical arms. The highest rank-first CAGR was 17.80% at ₹25 lakh and 25 bps uncapped, with **25.09%** drawdown. No account reached the primary 25–30% target.

### Rank-first maximum closing drawdown

| Capital | Base cost | Base uncapped | +20 bps uncapped | 1% cap +20 bps | 0.5% cap +20 bps |
| --- | ---: | ---: | ---: | ---: | ---: |
| ₹10 lakh | 25 bps | 24.86% | 24.82% | 24.82% | 24.82% |
| ₹10 lakh | 50 bps | 24.86% | 24.84% | 24.84% | 24.84% |
| ₹25 lakh | 25 bps | 25.09% | 25.08% | 25.08% | 25.08% |
| ₹25 lakh | 50 bps | 25.10% | 25.14% | 25.14% | 25.14% |
| ₹1 crore | 25 bps | 25.23% | 25.27% | 25.27% | 25.27% |
| ₹1 crore | 50 bps | 25.26% | 25.27% | 25.27% | 25.27% |
| ₹5 crore | 25 bps | 25.25% | 25.26% | 25.27% | 25.59% |
| ₹5 crore | 50 bps | 25.26% | 25.27% | 25.28% | 25.45% |
| ₹10 crore | 25 bps | 25.25% | 25.26% | 25.59% | 23.56% |
| ₹10 crore | 50 bps | 25.26% | 25.36% | 25.45% | 23.76% |

All eight rank-first tests at ₹10 lakh cleared the return fallback and the drawdown ceiling, with 24.82–24.86% drawdown. None at ₹25 lakh, ₹1 crore or ₹5 crore cleared both. The ₹10 crore 0.5% cap at 45 bps was the only larger-capital result to clear both, with 15.31% CAGR and 23.56% drawdown. At 70 bps the same cap left 23.76% drawdown and 14.58% CAGR. This isolated pass is not a stable capacity conclusion.

## ₹10 crore under matched stressed costs

| Cost and cap | Net CAGR | Instrument win | Drawdown | Mean invested | Clipped buys / sells | Trough to recovery |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 45 bps uncapped | 16.95% | 51.45% | 25.26% | 62.74% | — | 167 sessions |
| 45 bps, 1% | 16.92% | 50.85% | 25.59% | 61.07% | 524 / 860 | 162 sessions |
| 45 bps, 0.5% | 15.31% | 50.38% | 23.56% | 57.72% | 1,175 / 1,630 | 119 sessions |
| 70 bps uncapped | 15.93% | 49.93% | 25.36% | 62.79% | — | 167 sessions |
| 70 bps, 1% | 15.99% | 49.87% | 25.45% | 61.35% | 473 / 767 | 163 sessions |
| 70 bps, 0.5% | 14.58% | 49.42% | 23.76% | 58.11% | 1,128 / 1,550 | 120 sessions |

At ₹10 crore, higher cost alone reduced rank-first CAGR by about 0.81 points at either cost. Applying the 0.5% rule at the same higher cost reduced CAGR a further 1.64 points at 45 bps and 1.35 points at 70 bps. The 1% cap was a practical tie on CAGR versus the same-cost uncapped account, despite many changed fills and lower exposure. The cap does not produce a monotonic return path, since each missed or deferred fill changes future holdings. Across all arms the largest uncapped gross execution reached 12.36% of trailing daily traded value.

Prior-close cohort regimes cover 1,193 rally, 944 sideways and 823 bear sessions. At ₹10 crore and 45 bps, adding the 0.5% cap lowered the mean daily net returns from 10.46 to 9.58 bps in rallies, 5.00 to 4.29 sideways and 3.81 to 3.56 in bears. At 70 bps, these shifted from 10.05 to 9.32, 4.67 to 4.04 and 3.52 to 3.33, respectively. At ₹10 lakh the caps do not change the stressed results. At ₹1 crore they changed a small number of exit attempts, with at most 0.04 points of rank-first CAGR impact across the cap scenarios.

## Cross-sleeve verification

All 40 capped accounts reconciled gross executed notional to the shared cap ledger and total turnover. The capped results contain 59 account/security/session observations with more than one participating sleeve, including one with fills on both sides. Maximum execution stayed below 1% and 0.5% at the corresponding limits. No capped fill used a missing turnover reference, and no cap-deferred sale remained at the cutoff. Uncapped paths remain scaling evidence only. The fixed phase priority, modeled past-volume limits, recognized corporate actions and assumed opening execution require separate validation before inferring executable capital capacity.

[Full 80-account CSV](nifty500_rank_priority_capacity.csv) · [Exact metrics, regime breakdowns, fee and liquidity deltas, and legacy reconciliation](nifty500_rank_priority_capacity.json)

## Reproduce

```sh
export PYTHONPATH=.:research/rotation_challenger
.venv/bin/python research/rotation_challenger/portfolio_research.py \
  --rank-priority-capacity "$HOME/SwingTradingAIAssistantData"
```
