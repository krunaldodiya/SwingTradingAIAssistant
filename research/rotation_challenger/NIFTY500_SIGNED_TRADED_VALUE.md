# Signed traded value did not improve Rank-first enough

Adding 25% signed traded-value rank raised full-period net CAGR by **0.46 points at 25 bps** and **0.40 points at 50 bps**. Both changes are ties under the one-point rule. Maximum drawdown worsened by **3.02 points at each cost**, breached 25% at both costs, and took longer to recover. CAGR fell by 0.11/0.14 points when the same continuous portfolios were scored only through 2025. The candidate fails the joint criteria, and the fixed paper profile stays in place. [Matched portfolio and review ledger](nifty500_volume_confirmation_2026-12-16.json)

| Cost | Arm | Net CAGR | Closed instrument win | Drawdown | Peak-to-recovery sessions | New positions | Gross turnover | Fees |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| 25 bps | Corrected control | 14.15% | 52.62% | 24.54% | 478 | 815 | ₹19.03Cr | ₹2.38L |
| 25 bps | Signed traded value | 14.61% | 52.92% | 27.56% | 543 | 957 | ₹20.86Cr | ₹2.61L |
| 50 bps | Corrected control | 13.12% | 51.98% | 25.22% | 491 | 821 | ₹17.82Cr | ₹4.45L |
| 50 bps | Signed traded value | 13.52% | 51.48% | 28.24% | 550 | 960 | ₹19.40Cr | ₹4.85L |

The change replaced 1,590 shortlist slots across 553 of 593 review closes. Both arms used the same eligible names and original industry-relative cap. No name needed the neutral fallback. The turnover rise was 9.62% at 25 bps and 8.90% at 50 bps. Mean invested exposure fell about 1.63 and 1.67 points respectively. Both ledgers reconciled without held unpriced sessions or flagged held-action events.

| Prior-known regime, full period | Sessions | 25 bps control → candidate, mean net daily bps | 50 bps control → candidate |
|---|---:|---:|---:|
| Sideways | 945 | 3.78 → 4.75 | 3.44 → 4.44 |
| Bear | 823 | 4.81 → 4.66 | 4.45 → 4.29 |
| Rally | 1,193 | 8.28 → 7.90 | 7.88 → 7.43 |

Through 2025, control versus candidate CAGR was 13.52% versus 13.41% at 25 bps and 12.48% versus 12.35% at 50 bps. The candidate's drawdown stayed 27.56%/28.24%. This prefix uses the same continuous fills and only the actions effective by its terminal mark. The two peak-to-recovery durations refer to different drawdown episodes. The underlying regime and membership reconstruction limits remain in force. This ranking is separate from the earlier conditional volume-breakout follow-up, which altered deferred entry timing. [Prior breakout trial](NIFTY500_SALE_FOLLOWUP_STUDY.md)

From the existing checkout:

```sh
PYTHONPATH=.:research/rotation_challenger .venv/bin/python research/rotation_challenger/portfolio_research.py \
  --nifty500-signed-volume-confirmation "$HOME/SwingTradingAIAssistantData"
```
