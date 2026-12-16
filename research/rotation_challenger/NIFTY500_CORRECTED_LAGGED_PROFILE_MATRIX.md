# Nifty 500 profile comparison on corrected lagged membership

16 December 2026 IST · 1 January 2015–14 December 2026 · ₹10 lakh initial NAV · 25 and 50 bps round-trip

This report preserves the first matched matrix. The [IRCTC successor repair](NIFTY500_IRCTC_HIGH_PROXIMITY_STUDY.md) supersedes its provisional Fast rows.

## Matched conditions

All eight profiles use the same retained NSE price panel, 2,960 scored sessions, reconstructed lagged Nifty 500 membership, entry eligibility on the actual session, prior-close order commitments and the same costs. Corporate-action accounting, raw execution records, Dixon's close-time custody transfer, announced exits and treatment of missing held marks are shared. V3 and V4 recompute the shared strategy's ranks using the matched eligible universe on each decision date and keep their native single-account position sizing and stop and target rules. Rotation families retain their four staggered sleeves and native exposures, ranks and exits. Buffered Breadth adds the existing position adjustment buffer. The two industry controls use the same within-industry rank and buffer with different ordering for cash reservations.

The Dixon transfer carries an existing control position's adjusted shares, entry cost, stop, target and exit state, plus the old line's observed trailing-price history in successor units. It uses the real successor close on the transfer date and preserves the trade ban on that session. It leaves the stock-ranking histories for both ISINs separate. The two industry replay rows are checked against the separately archived Dixon-corrected portfolio results.

## Leadership under matched conditions

**Industry rank-first led net CAGR and closed-instrument win rate at both costs.** At 25 bps it earned 14.53% net CAGR, 51.77% win rate and 24.27% drawdown. At 50 bps those figures were 13.80%, 50.85% and 24.78%. It remained below the 15% fallback return floor at both costs. Defensive posted the lowest drawdown, at 16.54% and 17.35%, with materially lower CAGR.

| Profile | 25 bps CAGR | Win rate | Drawdown | 50 bps CAGR | Win rate | Drawdown |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Industry rank-first | 14.53% | 51.77% | 24.27% | 13.80% | 50.85% | 24.78% |
| Industry alphabetical | 13.82% | 50.88% | 26.07% | 12.80% | 50.53% | 27.17% |
| Buffered Breadth | 13.20% | 50.62% | 29.09% | 12.14% | 49.50% | 30.15% |
| Breadth | 12.65% | 50.56% | 28.93% | 11.59% | 49.57% | 30.06% |
| Fast† | 12.30% | 45.81% | 40.27% | 11.23% | 44.71% | 42.92% |
| V3 | 8.52% | 39.28% | 34.02% | 6.28% | 38.23% | 36.57% |
| Defensive | 8.41% | 50.52% | 16.54% | 7.78% | 49.54% | 17.35% |
| V4 | 5.08% | 37.58% | 37.79% | 3.64% | 37.63% | 41.74% |

Compared with both V3 and V4, industry rank-first improved all three metrics by at least one point at both costs. Compared with industry alphabetical, the CAGR gain is 0.71 points at 25 bps and 0.9974 at 50 bps, both practical ties under the exact one-point rule. The drawdown improvements, 1.80 and 2.39 points, are material. At 25 bps, the rank-first worst rolling 252-session return was −15.67%, versus −17.18% with alphabetical cash reservation and −9.84% for Defensive.

### Regimes and trade counts

| Profile | 25 bps new / closed positions | Rally mean daily bps | Sideways mean daily bps | Bear mean daily bps |
| --- | ---: | ---: | ---: | ---: |
| Industry rank-first | 835 / 821 | 9.50 | 3.16 | 4.17 |
| Industry alphabetical | 871 / 857 | 8.17 | 3.63 | 4.56 |
| Buffered Breadth | 820 / 806 | 8.49 | 3.13 | 4.00 |
| Breadth | 821 / 807 | 8.22 | 2.93 | 3.88 |
| Fast† | 899 / 884 | 8.24 | 3.83 | 2.94 |
| V3 | 842 / 835 | 6.83 | 1.17 | 2.42 |
| Defensive | 877 / 863 | 5.46 | 1.56 | 2.71 |
| V4 | 751 / 745 | 5.05 | 0.94 | 0.44 |

All accounts use 1,193 rally, 944 sideways and 823 bear labels on the same days. At 25 bps, rank-first leads rally, while industry alphabetical earns more on sideways and bear days than rank-first. Fast’s reported sideways result exceeds both and remains provisional because of the position below. V3 has 11,504 pre-portfolio ranked signals on 1,583 sessions, and V4 has 10,586 on 1,414. The rotation strategies use 592 review dates. These signal and review counts differ from instrument openings.

**† Fast has an unresolved IRCTC successor holding.** Both Fast accounts leave 1,271 instrument-sessions unpriced on predecessor ISIN INE335Y01012. At 25 bps the open position has ₹76,784 cost basis and zero liquidation mark under the inherited missing-price rule. The retained 28 October 2021 NSE print still uses the old ISIN after the split, and the 29 October EQ print uses INE335Y01020. The engine applies the verified Dixon transition only. The Fast result is a provisional zero-mark sensitivity, and the resulting performance difference cannot be assigned to strategy selection. The other seven profiles have no held-unpriced sessions in either cost replay. [Retained share-action evidence](action_matrix.json) · [Historical identity coverage](historical_quote_announced_exit_coverage.csv)

## Evidence limits

The lagged membership is an exploratory sensitivity. The monthly PDF publication dates are assumed, archived CSV captures are sparse, notice coverage is incomplete and some roster names lack retained trading identities or bars. These are paired observations under those constraints. The cost grid models fixed round-trip charges. The retained action handling applies supported share changes and overrides. Unbooked dividends and unsupported entitlements are outside these returns. The comparison does not establish deployment performance.

## Reproduce

```bash
PYTHONPATH=.:research/rotation_challenger .venv/bin/python research/rotation_challenger/portfolio_research.py --nifty500-corrected-lagged-profiles "$HOME/SwingTradingAIAssistantData"
PYTHONPATH=.:research/rotation_challenger .venv/bin/pytest -q --no-cov research/rotation_challenger tests/market_data/test_nse_bhavcopy.py
```

[All profile metrics, regime data and annual instrument reconciliation](nifty500_corrected_lagged_profile_matrix.json) · [Membership and Dixon evidence](NIFTY500_DIXON_SUCCESSOR_REPLAY.md)
