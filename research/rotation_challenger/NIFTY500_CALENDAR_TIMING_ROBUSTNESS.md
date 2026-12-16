# Rank-first results vary with the calendar phase

Offset 0 reproduced the restored baseline at 25 and 50 bps under explicit whole-share execution. Among the four scoreable phase offsets, CAGR varied by **1.66 points at 25 bps** and **1.60 points at 50 bps**. Drawdown varied by **4.69 and 4.46 points**, respectively. Three of four scoreable offsets exceeded the hard 25% drawdown ceiling at 50 bps. Offset 2 and the 20-sleeve account each encountered 65 held but unpriced sessions at both costs. Their NAV-derived results are unscored. No calendar phase was selected from these results. [Immutable timing matrix](nifty500_calendar_timing_robustness_2026-12-16.json)

## ₹10 lakh, Nifty 500, 1 January 2015 through 14 December 2026

Drawdown is shown as loss magnitude. Recovery counts exchange sessions from the peak that produced maximum drawdown to its recovery. Fees and turnover reflect all recorded gross fills. The instrument win rate counts flat-to-flat realized instrument episodes across sleeves.

| Round-trip cost | Phase | Net CAGR | Win rate | Max drawdown | Mean invested | Peak recovery | Gross fees | Gross turnover | New instrument positions |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 25 bps | 0 | 14.32% | 52.83% | 24.3078% | 60.95% | 150 | ₹2.38L | ₹19.04Cr | 842 |
| 25 bps | 1 | 13.35% | 52.24% | 26.4093% | 60.36% | 224 | ₹2.05L | ₹16.39Cr | 841 |
| 25 bps | 2 | — | — | — | — | — | ₹2.17L | ₹17.35Cr | — |
| 25 bps | 3 | 15.01% | 49.75% | 21.8884% | 61.04% | 649 | ₹2.49L | ₹19.93Cr | 825 |
| 25 bps | 4 | 14.41% | 52.74% | 26.5801% | 61.21% | 545 | ₹2.37L | ₹18.97Cr | 818 |
| 25 bps | 20 sleeves | — | — | — | — | — | ₹2.12L | ₹16.94Cr | — |
| 50 bps | 0 | 13.18% | 51.28% | 25.0058% | 60.96% | 538 | ₹4.42L | ₹17.70Cr | 834 |
| 50 bps | 1 | 12.31% | 50.49% | 26.7689% | 60.39% | 225 | ₹3.81L | ₹15.24Cr | 836 |
| 50 bps | 2 | — | — | — | — | — | ₹4.06L | ₹16.23Cr | — |
| 50 bps | 3 | 13.91% | 49.39% | 23.3005% | 61.07% | 651 | ₹4.63L | ₹18.53Cr | 831 |
| 50 bps | 4 | 13.43% | 51.42% | 27.7651% | 61.21% | 549 | ₹4.44L | ₹17.74Cr | 825 |
| 50 bps | 20 sleeves | — | — | — | — | — | ₹3.94L | ₹15.74Cr | — |

| Scored four-sleeve phases only | 25 bps min / median / max | 50 bps min / median / max |
|---|---:|---:|
| Net CAGR | 13.35 / 14.36 / 15.01% | 12.31 / 13.30 / 13.91% |
| Closed instrument win rate | 49.75 / 52.49 / 52.83% | 49.39 / 50.88 / 51.42% |
| Maximum drawdown magnitude | 21.89 / 25.36 / 26.58% | 23.30 / 25.89 / 27.77% |
| Mean invested | 60.36 / 60.99 / 61.21% | 60.39 / 61.02 / 61.21% |
| Peak-to-recovery sessions | 150 / 384.5 / 649 | 225 / 543.5 / 651 |
| Worst rolling 252-session return | −16.97 / −16.65 / −15.41% | −17.90 / −17.21 / −16.51% |
| Time underwater | 92.47 / 92.67 / 93.62% | 93.01 / 93.35 / 93.89% |
| Entries | 818 / 833 / 842 | 825 / 832.5 / 836 |
| Gross fees | ₹2.05 / ₹2.38 / ₹2.49L | ₹3.81 / ₹4.43 / ₹4.63L |
| Gross turnover | ₹16.39 / ₹19.00 / ₹19.93Cr | ₹15.24 / ₹17.72 / ₹18.53Cr |

The 25 bps offset-3 result reaches the 15% fallback return threshold by 0.01 points and has a materially lower win rate than offset 0. Offset 3 also took more than two years of sessions from its worst drawdown’s peak to recover. The phase variation and gaps give no basis for selecting an offset. The primary 25–30% CAGR objective remains unachieved by any scored phase. Detailed annual and regime results, closed episodes, utilization and return quality are retained for scored accounts.

## Matching and fill checks

The five accounts use phase `p,p+5,p+10,p+15`, for `p=0..4`. The evenly staggered account uses every offset from 0 to 19 and ₹50,000 per sleeve. The native phase-0 control and explicit whole-share phase 0 match the frozen baseline exactly at both costs, with zero fractional fills. All buy fills mapped to the next open following that sleeve’s scheduled close. The 0 phase has 593 scheduled reviews, including the terminal close. The other four phases each have 592. Twenty sleeves have 2,961 scheduled reviews. The 20-sleeve account also changes the cash and whole-share granularity and is a distinct account.

There were zero same-security same-open opposing fills in every arm on these data. Gross measured fees were paid in all arms. No netting, financing relief or capacity savings were assumed. In the unscored arms, gross fees and turnover describe recorded fills only and do not imply a reliable account return.

```sh
PYTHONPATH=.:research/rotation_challenger .venv/bin/python research/rotation_challenger/portfolio_research.py \
  --nifty500-calendar-timing-robustness "$HOME/SwingTradingAIAssistantData"
```

## Exact blocker for the four unscored accounts

All 65 held unpriced sessions trace to **Affle (AFFLE, ISIN INE00WC01019)** from **9 June through 9 September 2021**. Offset 2 carried eight shares and the 20-sleeve account carried one at both cost assumptions. The retained 8 June quote was in EQ. all 65 retained Bhavcopies in the missing interval show the same ISIN trading in BE with positive volume, and EQ resumes in the 13 September print. The EQ-only recovered price path used in these accounts lacks admitted marks in that interval. A separate mark-and-exit treatment for the BE interval needs evidence and testing before either account can be ranked. The diagnosis reproduced the original unscored counts without altering the matrix. [Exact unpriced sessions](nifty500_calendar_timing_unpriced_2026-12-16.json)
