# Bear-only supplemental entries · Nifty 500

**Keep the native four-sleeve rule.** Bear-only entries recovered the win-rate loss and reduced drawdown versus unrestricted daily entries. Against the native rule, the CAGR and win-rate gains were below 1 percentage point at both costs. Drawdown rose slightly, exceeded the 25% ceiling at 50 bps, and left only 0.25 pp of headroom at 25 bps. Both net CAGRs fell short of the 15% fallback floor. This is an exploratory replay motivated by the earlier regime results. [Replay evidence and reservation ledger](nifty500_daily_fresh_entries_bear_only_2026-12-16.json)

## Matched results

All six accounts use ₹10 lakh, the same 2,961 Nifty 500 sessions from 1 January 2015 to 14 December 2026, and sleeve phases 0/5/10/15 on a 20-session cycle. Win rate counts fee-inclusive closed instrument episodes from flat to flat across sleeves. Recovery counts sessions from the worst drawdown's peak to its recovery. Turnover is total buy and sell value. Costs are 25 or 50 bps round trip, split across both sides.

| Cost | Entry rule | Net CAGR | Win rate | Max drawdown | Peak recovery | Worst rolling 252 sessions | Mean invested | New positions | Turnover | Fees |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 25 bps | Native reviews | 14.15% | 52.62% | 24.54% | 478 | −15.65% | 62.18% | 815 | ₹19.03Cr | ₹2.38L |
| 25 bps | Unrestricted daily | 14.01% | 51.33% | 25.87% | 501 | −15.89% | 66.18% | 1,068 | ₹21.70Cr | ₹2.71L |
| 25 bps | Bear-only daily | 14.29% | 53.46% | 24.75% | 479 | −15.80% | 62.72% | 851 | ₹19.50Cr | ₹2.44L |
| 50 bps | Native reviews | 13.12% | 51.98% | 25.22% | 491 | −16.69% | 62.21% | 821 | ₹17.82Cr | ₹4.45L |
| 50 bps | Unrestricted daily | 12.86% | 50.62% | 25.76% | 501 | −15.58% | 65.87% | 1,055 | ₹19.58Cr | ₹4.90L |
| 50 bps | Bear-only daily | 13.21% | 52.19% | 25.40% | 491 | −16.68% | 62.68% | 855 | ₹18.21Cr | ₹4.55L |

Bear-only versus native at 25/50 bps respectively gained 0.13/0.10 pp in CAGR and 0.84/0.21 pp in win rate. Drawdown increased by 0.21/0.19 pp. The three metrics therefore tie under the strict `<1 pp` rule at both costs. Versus unrestricted daily, CAGR gained 0.28/0.35 pp, win rate gained 2.13/1.57 pp, and drawdown fell by 1.13/0.36 pp. Bear-only recovered its worst peak one session later than native at 25 bps and on the same date at 50 bps.

## Regime and fill audit

The gate opens only on off-review closes when the dated cohort's median 20-session return is strictly below −2% at that close. The first possible fill is the next session's EQ open, within the price and quantity already reserved. The regime filter leaves native review and exit rules, ranks, capacity and sizing in place. It blocks missing regime data and cannot use the next open to approve a reservation.

Of 2,368 off-review closes, 684 passed the regime gate. They yielded 6,821 shortlist observations at either cost. Of these, 5,956/5,932 were already held or reserved, 744/767 lacked slot, cash or exposure room, and eight were blocked by a known action or lock at each cost. The remaining 113/114 reservations yielded 109/111 fills on 88/89 distinct sessions. The 593 native review closes still used the native decision path. Counts are observations or fills as labeled. The same instrument can appear repeatedly across dates.

Mean net bps per session below use the same dated cohort and prior-close convention as the gate. Bear is below −2%, rally above +2%, and sideways includes both boundaries. Portfolio returns in later regimes include the effect of holdings acquired earlier. The JSON also retains the original regime table with its older complete-history cohort, which yields different session counts.

| Regime | Sessions | 25 bps native | 25 daily | 25 bear-only | 50 bps native | 50 daily | 50 bear-only |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Bear | 864 | 2.24 | 2.57 | 2.36 | 1.89 | 2.57 | 2.02 |
| Sideways | 953 | 5.39 | 5.03 | 5.30 | 5.05 | 4.50 | 4.93 |
| Rally | 1,144 | 9.03 | 9.06 | 9.15 | 8.62 | 8.42 | 8.73 |

## Annual net returns

| Year | 25 bps native | 25 daily | 25 bear-only | 50 bps native | 50 daily | 50 bear-only |
|---|---:|---:|---:|---:|---:|---:|
| 2015 | 18.28% | 15.76% | 18.46% | 17.26% | 14.25% | 17.31% |
| 2016 | −7.86% | −8.90% | −8.32% | −8.71% | −10.72% | −8.98% |
| 2017 | 19.15% | 25.30% | 19.63% | 18.55% | 23.32% | 18.03% |
| 2018 | 1.03% | −1.00% | 1.00% | 0.33% | −1.53% | 0.52% |
| 2019 | 6.74% | 4.88% | 6.12% | 5.81% | 4.81% | 4.97% |
| 2020 | 21.70% | 26.57% | 23.96% | 20.06% | 24.62% | 23.00% |
| 2021 | 47.33% | 45.36% | 46.79% | 46.00% | 38.81% | 46.41% |
| 2022 | −0.16% | −0.05% | 0.18% | −0.92% | −0.96% | −0.67% |
| 2023 | 36.64% | 37.39% | 36.62% | 35.34% | 34.81% | 34.01% |
| 2024 | 10.65% | 9.99% | 10.86% | 9.39% | 11.68% | 9.44% |
| 2025 | 6.48% | 5.32% | 6.07% | 5.31% | 5.67% | 5.13% |
| 2026 through 14 Dec | 20.60% | 19.37% | 21.03% | 19.64% | 20.04% | 20.19% |

2016 was the worst calendar year for each account. The bear-only rule's largest calendar-year improvement versus native came in 2020 at both costs. Annual instrument wins, drawdowns, positions and utilization are in the replay evidence.

## Verification and limits

Both controls reproduced their frozen closing NAVs, headline metrics, counts, fees, turnover and supplemental reservation ledgers. All accounts reconciled, with zero held-unpriced sessions and zero flagged unresolved held events under retained data. The dated membership reconstruction still has static-roster fallback and incomplete historical membership and industry evidence. The comparison is conditional on that reconstruction. Modeled EQ opens and flat cost stresses leave auction impact and real fill capacity unmeasured. Inspected history informed the hypothesis, so the result supplies no independent validation.

The replay checked reservation uniqueness, next-open timing, quantity and limit, and EQ-only execution. The selected regression suite passed 597 tests. [Native and unrestricted trial](NIFTY500_DAILY_FRESH_ENTRIES.md) · [Research PRD](../../docs/prd/2026-12-15-long-horizon-swing-research-prd.md#16-december-2026-ist--exploratory-bear-only-fresh-entries)

```sh
PYTHONPATH=.:research/rotation_challenger .venv/bin/python research/rotation_challenger/portfolio_research.py \
  --nifty500-daily-fresh-entries-bear-only "$HOME/SwingTradingAIAssistantData"
```
