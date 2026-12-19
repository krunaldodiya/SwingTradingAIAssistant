# Retain a profitable holding for 1 extra allocation review

## Protocol · 19 December 2026 IST

Follow up the [matched sales study](delivery_sale_outcomes_v1.md) with a full account test. Use the unchanged daily allocation review and actual cost-inclusive remaining basis. For a discretionary full sale of a profitable, still ranked security at positions 21–30, look for the lowest priority funded newcomer in the same known industry. Consider incumbents in rank order. Keep at most the old shares and at most the displaced reservation's notional at closing prices. Cancel only that incoming reservation. Keep every other purchase and trim. No new buy or top-up of the retained stock. Require no previous deferral at the preceding review, no outstanding sale, no known restrictions and a verifiable closing price. Scheduled forced sales and opening constraints retain priority. Do not change original ranking, pricing, or settlement. Compare 2015 through partial 2026 at standard and +25 bps, 2016–2025 and both halves, and excluding 2021. Require material gains of at least 1 percentage point in both CAGR and win rate with drawdown at most 25% under both costs. Check utilization and recovery independently. This is retrospective research only.

## Decision · 19 December 2026 IST

**Reject.** Keeping 149 positions across 142 changed reviews at standard costs reduced turnover, but CAGR and win rate slipped and drawdown increased. The stressed trial retained 146 positions on 139 dates and lost 1.55 percentage points of wins. The stressed drawdown improvement of 0.11 points is inside the 1-point tolerance. Neither cost passed the 25% drawdown ceiling. No scheduled or broker logic uses this rule.

| Simulated metric | Daily | Delay | Daily +25 bps | Delay +25 bps |
|---|---:|---:|---:|---:|
| Net CAGR | 13.66% | 13.57% | 11.22% | 11.11% |
| Closed-trade wins | 46.75% | 46.18% | 45.15% | 43.60% |
| Maximum drawdown | 26.95% | 27.62% | 29.66% | 29.55% |
| Mean investment | 69.07% | 68.96% | 69.02% | 68.92% |
| Peak to recovery, sessions | 496 | 502 | 546 | 546 |
| Trough to recovery, sessions | 119 | 120 | 169 | 169 |
| 2016–2020 CAGR | 7.44% | 7.05% | 4.93% | 4.98% |
| 2021–2025 CAGR | 20.86% | 21.00% | 18.46% | 18.15% |
| 2016–2025 CAGR | 13.95% | 13.81% | 11.49% | 11.37% |
| Excluding 2021 | 9.49% | 9.10% | 6.99% | 6.70% |

The earlier matched-sale diagnostic conditioned on completed fills, including holdings outside the eligible ranking. Here only 445 of 863 screened full sales were profitable at the preceding close and 149 qualified for intervention. This is a decision count, not a fill count. The 20-session price comparison did not measure subsequent capital constraints or the next review's decision. None of the 6 overlapping 5-year windows showed a 1-point improvement at either cost. Removing 2021 removes its return factor only. Historical membership and industry evidence remain incomplete.

## Verification

[Replay](delivery_winner_delay.py) · [Trial accounts](delivery_winner_delay_v1.json) · [Checks](delivery_winner_audit.py) · [Comparison](delivery_winner_audit_v1.json) · [Planner tests](test_delivery_winner_delay.py) · [Audit tests](test_delivery_winner_audit.py)

Use the original repository with the frozen delivery-capacity modules first on the Python path, as in the matched sales study. The replay runs through the corrected split framework and requires the frozen controls to match before assessment. The separate audit checks both original balance and fill histories, plus each reviewed allocation's purchase cost and gain classification against daily accounting. It verified 28,944 and 28,925 position observations over 2,961 sessions per account. The runner receipt does not include a separate rotation-module digest. The audit checks that module against the prior pinned peer replay. All outcomes are simulated.

The next useful comparison is the actual lifetime of deferred holdings versus the 20-session premise, using the unchanged strategy as a control and measuring the impact on later purchases. Do not infer that holding for 20 sessions is safe.
