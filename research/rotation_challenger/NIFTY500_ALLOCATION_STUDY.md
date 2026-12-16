# Nifty 500 cash-reservation priority

Retrospective backtest · 1 January 2015 through 14 December 2026 · ₹10 lakh initial capital

## Fixed comparison

The original shared offline planner reserved limited buy cash by alphabetical ticker. The Buffered Breadth strategy already produces an ordered shortlist from descending industry-adjusted momentum, with the symbol used only to break equal scores. The runner verifies that the actual ordered target names equal the original ranked selection after the industry cap. The existing size-adjustment wrapper preserves that order.

Test one change. Use the shortlist order for buy reservations. Keep sell quantities and sale ordering, the sizing formula, whole-share rounding, 2% size buffer, 3% opening ceiling, next-open execution and breadth scaling. Sale proceeds at that open cannot finance reservations computed at the review close. The frozen comparison replays industry-ranked Buffered Breadth, plain Buffered Breadth, and the V3/V4 controls with 25/35/50/100 bps round-trip costs.

At each review, independently create both buy plans with the same holdings, cash, closing prices and target list before advancing the account along its assigned path. Record every changed quantity. This measures immediate priority sensitivity without portfolio path dependence. The separate full-period account captures the downstream effects of differing fills and holdings. The identifier test reverses tickers for unequal scores and verifies that the top-ranked candidate still receives the available buy cash. Equal-score ticker tie breaks are unchanged.

## Cash accounting

Partition observed sleeve cash after the review's next opening attempt. Allocate up to half of the review NAV to intended breadth cash on narrow sessions, then allocate cash to unfilled target slots, missed reservations, net sale proceeds received at that open, opening price improvement, and the remaining balance. The categories are applied in order and capped at observed cash so each rupee appears once. Amounts are repeated review snapshots across sleeves. They measure prevalence at decision points and do not represent unique annual cash flow.

Separately count desired order notional removed by whole-share rounding and the 2% buffer, clipped by cash at the review despite eligible demand, or affected by missing closes. This is a demand diagnostic and should not be added to the cash partition. A sale-proceeds amount in the partition identifies cash available after opening fills. It does not establish that recycling those proceeds would have produced feasible or superior orders. The next-open buy limit can still block a properly reserved order.

## How often ticker order mattered

On the original account path at 25 bps, rank priority would have changed buy quantities in **371 of 592 reviews (62.7%)** across 1,515 stock-at-review rows. The range across costs was 371–373 reviews. The ranked-cash account path showed 361–366 sensitive reviews. For example, on 1 January 2015 WOCKPHARMA ranked eighth and the alphabetical plan reserved 18 shares. Rank priority reserved 24 shares, and reservation for tenth-ranked ADANIENT fell from 51 to 40. Total cash was held fixed for that comparison.

| Share of measured post-open review cash, 25 bps | Alphabetical | By rank |
| --- | ---: | ---: |
| Intentional breadth reserve | 52.00% | 53.06% |
| Net same-open sale proceeds after earlier categories | 44.73% | 43.26% |
| Missed buy reservations | 1.74% | 2.17% |
| Better opening prices than the reserved limit | 1.42% | 1.37% |
| Empty slots | 0.04% | 0.04% |
| Unassigned cash | 0.07% | 0.09% |

Review post-open cash was 39.00% of total reviewed sleeve NAV on the alphabetical path and 38.21% using rank order, weighted by review NAV. Across the original path at 25 bps, lack of review-time cash clipped ₹6.05 crore of ₹16.85 crore in post-buffer buy demand (35.92%). Before that cash check, whole-share rounding removed ₹47.83 lakh of theoretical demand and the size buffer removed another ₹27.89 lakh in the same cumulative snapshot units. All target names had review closes. Over-limit openings accounted for roughly 92% of gross missed reservation value before attribution caps. Eligibility blocks, share actions and locks explain the remainder. Neither arm credited same-open sales before reserving cash.

## Portfolio results

Each arm ran across the same 2,960 scored sessions. The matched comparison reproduced alphabetical industry-ranked Breadth, plain Buffered Breadth and V3/V4 from the saved cost audit.

| Round-trip cost | Net CAGR, alphabetical → rank | Instrument win rate | Closing drawdown | Mean invested | Instrument entries |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 25 bps | 16.03% → 17.78% | 52.20% → 52.98% | 24.29% → 24.86% | 61.17% → 61.97% | 809 → 769 |
| 35 bps | 15.53% → 17.50% | 51.32% → 52.59% | 24.24% → 24.80% | 61.19% → 61.94% | 809 → 767 |
| 50 bps | 14.85% → 16.93% | 51.26% → 51.86% | 24.25% → 24.86% | 61.17% → 61.93% | 809 → 766 |
| 100 bps | 12.79% → 14.81% | 48.99% → 49.01% | 25.92% → 25.02% | 61.19% → 61.99% | 806 → 771 |

At 25 bps, trough-to-recovery took 162 sessions versus 161, time underwater declined from 91.52% to 90.88%, and the worst rolling 252-session return improved from −15.12% to −14.05%. Mean daily net returns rose from 9.38 to 10.66 bps in rallies (1,193 sessions), 5.04 to 5.29 sideways (944 sessions) and 4.03 to 4.18 in bear conditions (823 sessions). Mean daily returns improved in all three states at the higher costs too. Median invested exposure rose from 60.98% to 63.33% at 25 bps. Modeled charges rose from ₹2.57 lakh to ₹2.72 lakh even though the count of new instrument positions fell.

Applying the one-point materiality rule to each metric, rank order materially improved net CAGR at every tested cost relative to alphabetical order. Win rate materially improved at 35 bps and was a practical tie at 25, 50 and 100 bps. Drawdown differences were practical ties. Rank priority clears the numerical fallback and comparative gates at 25, 35 and 50 bps, with only 0.14–0.20 percentage points of headroom under the hard 25% cap. At 100 bps it misses the fallback floor and exceeds the drawdown ceiling by 0.01944 points. At 25 bps it remains 7.22 points below the primary 25% hurdle. Retain rank priority as a stronger offline candidate on current evidence. Independent chronological validation, more complete point-in-time data and adequate drawdown margin remain open. Scheduled V3 is unchanged.

[Full cash partitions, reservation changes, costs, regime and return evidence](nifty500_buffered_allocation_study.json)

## Reproduce

```sh
export PYTHONPATH=.:research/rotation_challenger
.venv/bin/python research/rotation_challenger/portfolio_research.py \
  --buffered-allocation-study "$HOME/SwingTradingAIAssistantData"
```
