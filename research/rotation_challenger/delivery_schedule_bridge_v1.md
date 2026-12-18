# Comparing the original schedules under matched delivery fees

18 December 2026 · [Eight accounts](delivery_schedule_bridge_v1.json) · [Isolated runner](delivery_schedule_bridge.py) · [Original profiles](NIFTY500_RANK_FIRST_DAILY_ONLY_V1.md)

Both original schedules exceed 25% maximum drawdown with modeled Angel One charges. Continue daily research. Keep the five-session version as a benchmark. Plain daily here predates the newer daily retention and sizing rules.

Initial ₹10 lakh, Nifty 500, 2,961 sessions from 1 January 2015 through 14 December 2026. Win rate combines allocations for each completed instrument position. Recovery counts sessions from the peak of the worst decline to regaining it.

| Cost | Review | Net CAGR | Wins / closed | Win rate | Max decline | Recovery | Orders | Fees ₹ |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Flat 25 bps | Fifth | 14.15% | 422 / 802 | 52.62% | 24.54% | 478 | 5,648 | 237,894 |
| Flat 25 bps | Daily | 13.44% | 905 / 1,829 | 49.48% | 28.70% | 496 | 15,995 | 617,452 |
| Flat 50 bps | Fifth | 13.12% | 420 / 808 | 51.98% | 25.22% | 491 | 5,679 | 445,473 |
| Flat 50 bps | Daily | 10.86% | 864 / 1,826 | 47.32% | 31.37% | 545 | 15,957 | 1,033,772 |
| Delivery | Fifth | 13.29% | 406 / 806 | 50.37% | 25.32% | 510 | 5,657 | 377,259 |
| Delivery | Daily | 10.92% | 834 / 1,826 | 45.67% | 32.55% | 549 | 15,921 | 927,332 |
| Delivery + 25 bps | Fifth | 12.44% | 398 / 801 | 49.69% | 26.69% | 539 | 5,647 | 576,737 |
| Delivery + 25 bps | Daily | 7.82% | 784 / 1,821 | 43.05% | 35.35% | 576 | 15,901 | 1,244,788 |

All four flat controls reproduce saved NAV and fill digests. All annual factors compound to ending balances within one paisa. With holdings carried through 2016–25, flat 25 bps gives 13.06% fifth versus 13.20% daily, a practical tie. Delivery gives 12.15% versus 10.64%. Stress gives 11.35% versus 7.47%. This difference includes altered affordability, exposure and trade paths. Order count alone cannot explain it.

The comparison applies the [current modeled tariff](NSE_DELIVERY_COSTS.md) throughout, before personal tax, without the later shared volume constraint. Do not compare these directly to capacity-limited results. Run from the [frozen capacity checkout](https://github.com/krunaldodiya/SwingTradingAIAssistant/tree/ffaeec2df0ded6079730a9578310cc0b4abce6bb) with its root, src and research/rotation_challenger first on PYTHONPATH. Pass --original-repo with the main checkout retaining index evidence. Use a fresh output location alongside a copy of the runner and original daily-only receipt. Only the offline five-session fee arm binds the delivery planner and executor to the native schedule. Existing daily guards and scheduled workflows stay intact.
