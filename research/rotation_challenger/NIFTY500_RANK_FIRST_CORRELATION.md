# Rank-first shortlist correlation test

Predeclared 17 December 2026 IST before replay. Hypothesis: excluding highly correlated names at selection can reduce drawdown without materially hurting net CAGR or instrument win rate.

Use the corrected 2,961-session Nifty 500 account from 1 January 2015 to 14 December 2026, ₹10 lakh and ordinary 25/50 bps round-trip costs. Compare unchanged native Rank-first against one variant. At each native review walk the full native ranking in the same order, with the existing two-per-industry limit. Skip a candidate if its Pearson correlation with any already accepted name is at least 0.70. Use 60 daily simple returns from 61 consecutive action-normalized EQ closes ending at the review close. Track missing or misaligned windows, constant returns and dated unresolved price-basis events separately. Pairs without a measurable correlation cannot veto a candidate. Use the next eligible name in ranked order, stop after ten, and leave any empty slot in cash. Keep per-slot exposure, four sleeves, cash reservation, fills, holdings and exits unchanged. No additional issuer cap.

Compare net CAGR, closed instrument win rate, drawdown, recovery, exposure, costs, turnover, annual and regime results, and shortlist changes including cross-industry vetoes. Reproduce the native controls and fail closed on unresolved held events or missing marks. The 25% drawdown ceiling and the one-percentage-point materiality rule apply. The replay uses retained historical membership and action inputs with their previously documented limits.

## Result

**Reject this fixed filter.** It passed the 25% drawdown ceiling at both costs. Net CAGR improved by only 0.1465 and 0.1751 points and stayed below the 15% fallback. The closed-instrument win rate fell by 1.2245 and 1.6152 points, a material regression at each cost. Drawdown improvements of 0.9961 and 0.6909 points are both practical ties using the exact figures. [Matched accounts and review audit](nifty500_rank_first_correlation_2026-12-17.json)

| Round-trip cost | Arm | Net CAGR | Instrument win | Max drawdown | Peak to recovery | Mean exposure | New positions | Turnover | Fees |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 25 bps | Native | 14.15% | 52.62% | 24.54% | 478 sessions | 62.18% | 815 | ₹19.03Cr | ₹2.38L |
| 25 bps | Correlation filter | 14.30% | 51.39% | 23.54% | 507 sessions | 61.74% | 838 | ₹19.31Cr | ₹2.41L |
| 50 bps | Native | 13.12% | 51.98% | 25.22% | 491 sessions | 62.21% | 821 | ₹17.82Cr | ₹4.45L |
| 50 bps | Correlation filter | 13.29% | 50.36% | 24.53% | 539 sessions | 61.80% | 835 | ₹18.12Cr | ₹4.53L |

Both native accounts reproduced on checked metrics and ending NAV, and all four accounts reconciled. Zero held sessions lacked valuation, and the replay flagged zero unresolved held events. Closed instrument episodes were 802 → 825 at 25 bps and 808 → 822 at 50 bps.

The worst episode shifted from the July 2024 peak and March 2025 trough to the September 2018 peak and March 2020 trough. Measured from their respective troughs, the candidate recovered in 130/162 sessions against 319/332 for native. Its peak-to-recovery durations were longer by 29/48 sessions. Worst rolling 252-session return declined from −15.65% to −16.43% at 25 bps and from −16.69% to −17.36% at 50 bps. Through full-year 2025, CAGR was 13.52% → 13.61% at 25 bps and 12.48% → 12.60% at 50 bps. The JSON retains all annual returns, including the partial 2026 year.

The filter changed 137 of 593 shortlists. Relative to 5,930 original slots, it removed 187 names and added 177, leaving ten slots empty. It rejected 223 candidates during the ranking walk, including candidates outside the native top ten. At least one cross-industry comparison triggered 163 of those rejections. It measured 27,919 pairs and encountered zero missing, constant or uncertain pairs on the actual walk.

| Prior-close regime | Review closes | Changed shortlists | Rejected candidates | Rejections with a cross-industry veto | Scored sessions | Mean daily net bps at 25 bps, native → filter | At 50 bps |
|---|---:|---:|---:|---:|---:|---:|---:|
| Rally | 221 | 52 | 99 | 78 | 1,193 | 8.28 → 8.37 | 7.88 → 7.87 |
| Sideways | 201 | 33 | 47 | 34 | 945 | 3.78 → 3.94 | 3.44 → 3.63 |
| Bear | 171 | 52 | 77 | 51 | 823 | 4.81 → 4.64 | 4.45 → 4.43 |

The regime label uses the preceding close’s cohort median 20-session return, above +2% for rally and below −2% for bear. The filter rejected more candidates per review in bear than sideways, while mean net daily returns in bear were slightly lower at both costs. This is a matched historical attribution with overlapping investment exposures.

The JSON SHA-256 is `e47a8ba25741e796001712427c150b963d1529954244f063dfe755266b13e440`. All 195 focused tests passed, including tests for the threshold boundary, a measurement gap, a constant series, an uncertain action and future-price isolation. The experiment remains research-only.

## Reproduction

From the repository root with the existing dedicated market-data root:

```sh
PYTHONPATH=.:research/rotation_challenger .venv/bin/python research/rotation_challenger/portfolio_research.py \
  --nifty500-rank-first-correlation "$HOME/SwingTradingAIAssistantData"
```

The runner rebuilds the existing corrected EQ panel, with BE marks for valuation only and the verified VTL transfer and feature scale repairs. It checks that the full-order hook exactly reproduces the native shortlist at each review and verifies native net NAV and the key trade and risk metrics against the frozen phase-0 accounts. The same native runner and account parameters then price both sets of target weights. It checks daily NAV against a fill-ledger reconstruction and terminal NAV against the instrument-level round-trip ledger. The study rejects unexpected execution or earlier evidence mismatches.

The pair counts distinguish incomplete EQ windows, effectively constant vectors and dated unresolved non-dividend events from the recovered identity data. A pair can have multiple limitations and is counted once in the total unmeasurable count. Calculations consume the 61 sessions ending at the decision close. The original adjusted series and historical action review remain subject to archive completeness and release-time limits, so the run is a retrospective comparison rather than a prospective validation claim.

The source for older freezes is unchanged in Git at `d5a97cd4d0919876ee7415ed4c9aa3ef289dbf58`. Earlier receipts retain their original hashes and timing scope.
