# Rank-first original-limit cash-shortfall retry

Policy frozen 17 December 2026 IST before replay. Use the corrected Nifty 500 EQ calendar, 1 January 2015 to 14 December 2026, ₹10 lakh and native Rank-first at 25 and 50 bps round trip. Keep four sleeves, review phases, ranking, target weights and all native orders and exits.

Record the post-buffer requested quantity and limit at native review T. The retry budget for a name is the positive difference between that quantity and shares actually reserved at T. This includes partially reserved new positions and retained adds. Ordinary reserved shares that subsequently miss the opening are excluded from the retry quantity. After the T+1 opening, identify net proceeds from the scheduled sell plan actually completed in that sleeve. At T+1 close walk the original rank, allowing one reservation per originally short-funded name, capped at its original shortfall and original price limit. Charge reservations against the lesser of cash above the original target's reserve, the unused exposure under that original target, and net proceeds from those actual scheduled sales. Use the T+1 close only to check those constraints. Preserve the original target weights and apply the ten-position and two-per-industry sleeve limits. No redistribution, repricing, momentum re-evaluation, same-open reuse, repeat retry or funding from another sleeve.

Require the same dated identity, admitted EQ close, current eligibility and action and exit safety. Veto scheduled exits, unknown or changed units and custody transitions, pending restricted units and same-sleeve queued sales. Keep the original ceiling at the T+2 EQ open. Expire orders after that attempt. Original positions and cash may diverge after retry fills. Compare execution counts, net CAGR, win rate, drawdown, recovery, fees, exposures, annual results and regimes. Reject scores with unresolved held actions or missing marks and verify both native accounts against frozen evidence.

The earlier sale-funded study used a 2,960-session panel, retried only wholly denied new names, and recalculated limits from the T+1 close. Its measured mechanical arm is a separate experiment. [Earlier study](NIFTY500_SALE_FOLLOWUP_STUDY.md)

## Results

The retry materially lifted net CAGR by **1.83 points at 25 bps** and **1.80 points at 50 bps**. Drawdown rose by **1.22 and 1.77 points**, breaching the 25% ceiling in both accounts. The win-rate changes were practical ties under the one-point rule. The variant reached the 15% fallback at 25 bps and missed it at 50 bps. It fails the drawdown gate at both costs. [Matched accounts and per-order evidence](nifty500_rank_first_cash_shortfall_retry_2026-12-17.json)

| Round-trip cost | Arm | Net CAGR | Closed instrument win rate | Max drawdown | Peak to recovery | Mean exposure | New instrument entries | Gross turnover | Fees |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 25 bps | Native | 14.15% | 52.62% | 24.54% | 478 sessions | 62.18% | 815 | ₹19.03Cr | ₹2.38L |
| 25 bps | Retry | 15.99% | 53.43% | 25.76% | 494 sessions | 71.40% | 887 | ₹26.86Cr | ₹3.36L |
| 50 bps | Native | 13.12% | 51.98% | 25.22% | 491 sessions | 62.21% | 821 | ₹17.82Cr | ₹4.45L |
| 50 bps | Retry | 14.91% | 52.34% | 26.99% | 496 sessions | 71.59% | 888 | ₹24.93Cr | ₹6.23L |

Both native controls reproduced on all compared metrics and ending NAV. All four accounts reconciled on the 2,961 sessions, with zero unpriced held sessions and zero flagged unresolved held actions under the corrected replay's evidence. The final review lacked an in-window continuation and the retry funnel includes 592 completed review openings.

| Cost | Original reservation | Original shortfalls audited | Retry fills | Opening above original limit | Filled shares | Filled notional |
|---|---|---:|---:|---:|---:|---:|
| 25 bps | Partial | 650 | 436 | 99 | 64,369 | ₹1.63Cr |
| 25 bps | Wholly denied | 1,104 | 812 | 112 | 73,537 | ₹3.88Cr |
| 50 bps | Partial | 653 | 448 | 95 | 62,780 | ₹1.63Cr |
| 50 bps | Wholly denied | 1,099 | 813 | 113 | 68,966 | ₹3.58Cr |

There were 1,248 and 1,261 retry buy fills, including 130 and 125 fills that added to a position already held in that sleeve at the original review. These are sleeve fills. Their counts exceed the changes of 72 and 67 new account-wide instrument entries because retries can add to positions or share an instrument with another sleeve, and the later account paths diverge. A further 284 and 272 opportunities lacked an admitted EQ close or complete sleeve valuation at the retry decision. The original limits blocked 211 and 208 openings. The retry added about nine percentage points of average invested exposure and raised turnover by roughly 40–41%. The higher return reflects the whole continuous account, including greater exposure and changed later holdings.

| Prior-close regime | Sessions | Mean daily net bps at 25 bps, native → retry | At 50 bps |
|---|---:|---:|---:|
| Rally | 1,193 | 8.28 → 9.12 | 7.88 → 8.66 |
| Sideways | 945 | 3.78 → 3.70 | 3.44 → 3.19 |
| Bear | 823 | 4.81 → 6.53 | 4.45 → 6.45 |

Bear session averages improved even though the deepest loss moved from July 2024–March 2025 to September 2018–March 2020. Recovery measured from each account's worst peak took 16 and 5 additional sessions. From the trough, recovery took 117 and 119 sessions for the retry against 319 and 332 for native. Worst rolling 252-session returns improved from −15.65% to −15.33% and from −16.69% to −16.12%. Those measures do not override the maximum-drawdown gate. Full calendar-year returns and the partial 2026 results are in the evidence.

The replay started at 18:13 IST after the scheduled service exited. Evidence SHA-256 `5861dabe5b2a003caca1f67d4e2554cc6b809fd24dc60872b82b72f9eb93db03`.

## Verification

The focused suite passed 204 tests. Synthetic cases verify that a 5-share request with 3 shares reserved can retry only 2 shares, even when its first 3 shares miss the opening. They also verify the original opening price limit, zero-sale funding, custody and bonus restrictions, and rejection of a duplicate retry fill. The full run waited for the scheduled scan to release the machine. The two prior corrected native receipts agree exactly at 25 and 50 bps on ending NAV and all reported metrics. The new runner also requires native parity before it admits a variant result. [Corrected native reference](nifty500_daily_fresh_entries_2026-12-16.json) · [Independent native reproduction in the execution study](nifty500_rank_first_execution_durability_2026-12-17.json)

## Reproduction

```sh
PYTHONPATH=.:research/rotation_challenger .venv/bin/python research/rotation_challenger/portfolio_research.py \
  --nifty500-rank-first-cash-shortfall-retry "$HOME/SwingTradingAIAssistantData"
```

Run only while the scheduled scan is idle and enough memory is available. The command reads the existing historical data and writes the derived research evidence in this directory. Archive freezes that require the previous exact runner or planner source can still use Git revision `136c3759dd6b6c218473a32f723bce4dda882f75`. Modeled next-session reuse of completed proceeds follows the research ledger convention. Live settlement and auction liquidity require separate evidence.
