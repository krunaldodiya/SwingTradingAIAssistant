# Daily Rank-First rally switching-cost experiment

**17 December 2026 IST · Exploratory historical comparison**

The preregistered rule at PRD commit `1bd0d12c` adds one condition to the frozen daily downside account. On a rally close, with the eligible liquid cohort median 20-session return strictly above +2%, give an incumbent in the reviewed sleeve priority only if it is still in today's eligible full top 20 and appeared in the immediately preceding verified trading session's native industry-capped top ten. The previous shortlist always comes from the native ranking, even when that day's executed account used retention or smaller weights. An absent or empty preceding shortlist gives no priority. The strategy never skips over a missing prior ranking, uses calendar-day subtraction, or reads the next open when ranking.

The other regimes keep their frozen policy. Bear closes below −2% keep the 0.8 native-weight multiplier, and sideways closes keep the existing top-20 retention. Today’s native industry caps, allocation size, whole-share limits, exits, safety checks and cash rules still apply. The corrected Nifty 500 EQ window uses 2,961 sessions, four sleeves, ₹10 lakh initial capital and 25 or 50 bps round-trip modeled costs.

## Measurement

A **new portfolio company** is a buy of a dated issuer absent across all four sleeves at the original decision close, counted once per opening even if multiple securities of that issuer were bought. Distinct companies count each issuer once across the reporting period, while company entries can recur after the issuer leaves the portfolio. A **new allocation of an existing company** adds a position in the reviewed sleeve when the issuer is already held elsewhere. An **allocation add** buys more of an existing position in the reviewed sleeve. Issuer identity uncertainty is tracked separately. Paired allocation replacements retain the control study's definition, one new sleeve entry paired with one full removal on the same reviewed sleeve and opening.

Fees per NAV divide each session's actual paid fees by prior-close NAV and average over all observed openings, including days with zero fills. Decision-regime reporting assigns that opening's fees and fills to the immediately preceding verified review. An optional annualized fee rate multiplies the mean by 252 sessions. This is an arithmetic estimate, not a forecast of future costs.

## Result

**The rally rule reduced fees and replacements but weakened the account.** Full-window fees per prior-close NAV fell by 4.27% at 25 bps and 4.15% at 50 bps. Win rate fell by 1.46 and 1.60 pp, and maximum drawdown rose to 25.22% and 26.37%. Both costs breached the 25% ceiling. At 25 bps the trial also crossed the ceiling from the previously passing 24.48% control. Full net CAGR fell by 0.25 pp at 25 bps and was practically unchanged at 50 bps. Both cases remained below the 15% fallback CAGR. The longest completed recovery shortened even though the worst drawdowns deepened. Keep the rule exploratory.

Rally decisions accounted for most of the reduction in paired allocation replacements. At 25 bps they fell from 2,057 to 1,701, and at 50 bps from 2,062 to 1,721. Mean daily rally fees per NAV fell from 1.047 to 0.956 bps and from 2.098 to 1.920 bps. Total paid fees fell ₹43,487 and ₹58,933, but more of the remaining purchases were additions to positions already held in the same sleeve.

The rule evaluated 1,355 rally closes with a verified native prior shortlist at each cost. It reordered or changed targets on 1,192 reviews at 25 bps and 1,196 at 50 bps. In both accounts it retained 527 slots outside the contemporaneous native top ten. Every other regime used the frozen selection policy.

| Window | Cost | Account | Net CAGR | Net profit ₹L | Win rate | Max drawdown | Worst peak to recovery | Longest completed recovery | Mean fees / prior NAV (bps/day) | Fees ₹L |
|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 2015–25 | 25 bps | Downside control | 14.06% | 32.50 | 49.41% | 24.48% | 396 | 493 | 0.892 | 5.27 |
| 2015–25 | 25 bps | Rally retention | 13.74% | 31.22 | 47.95% | 25.22% | 403 | 489 | 0.853 | 4.88 |
| 2015–25 | 50 bps | Downside control | 11.38% | 22.72 | 47.49% | 25.71% | 424 | 496 | 1.786 | 8.94 |
| 2015–25 | 50 bps | Rally retention | 11.27% | 22.39 | 45.85% | 26.37% | 426 | 496 | 1.709 | 8.39 |
| 2015–Dec 14 2026 | 25 bps | Downside control | 14.77% | 41.88 | 49.10% | 24.48% | 396 | 578 | 0.887 | 6.15 |
| 2015–Dec 14 2026 | 25 bps | Rally retention | 14.52% | 40.55 | 47.64% | 25.22% | 403 | 489 | 0.849 | 5.71 |
| 2015–Dec 14 2026 | 50 bps | Downside control | 12.16% | 29.44 | 47.36% | 25.71% | 424 | 702 | 1.775 | 10.28 |
| 2015–Dec 14 2026 | 50 bps | Rally retention | 12.17% | 29.45 | 45.76% | 26.37% | 426 | 578 | 1.701 | 9.69 |

## Company entries and allocation changes

The entry count includes re-entries after an issuer leaves the entire portfolio. The distinct company count deduplicates those events over the window. Buy dates are decision closes that produced at least one fill at the verified next open. The final close of each reporting window has no in-window next open and remains a review only.

| Window | Cost | Account | Paired allocation replacements | Company entry events | Distinct companies | Existing company, new allocation | Adds to existing allocation | Buy decision dates | Company entry decision dates |
|---|---:|---|---:|---:|---:|---:|---:|---:|---:|
| 2015–25 | 25 bps | Downside control | 3,887 | 1,461 | 380 | 3,379 | 2,450 | 2,531 | 1,147 |
| 2015–25 | 25 bps | Rally retention | 3,546 | 1,403 | 372 | 3,085 | 2,588 | 2,523 | 1,105 |
| 2015–25 | 50 bps | Downside control | 3,886 | 1,467 | 379 | 3,373 | 2,452 | 2,532 | 1,145 |
| 2015–25 | 50 bps | Rally retention | 3,564 | 1,397 | 372 | 3,098 | 2,618 | 2,530 | 1,107 |
| 2015–Dec 14 2026 | 25 bps | Downside control | 4,186 | 1,573 | 399 | 3,630 | 2,709 | 2,739 | 1,237 |
| 2015–Dec 14 2026 | 25 bps | Rally retention | 3,824 | 1,513 | 392 | 3,316 | 2,857 | 2,732 | 1,194 |
| 2015–Dec 14 2026 | 50 bps | Downside control | 4,189 | 1,577 | 398 | 3,624 | 2,714 | 2,741 | 1,234 |
| 2015–Dec 14 2026 | 50 bps | Rally retention | 3,843 | 1,505 | 392 | 3,333 | 2,887 | 2,736 | 1,196 |

## Verification

Both cost-matched downside controls reproduced their frozen NAV and fill digests and their complete-year metrics exactly. The native ordered shortlist and its verified predecessor links have separate digests in the evidence. The four full and four complete-year account summaries reconciled their annual NAV chains, paid fees, close frequencies and issuer counts. There were zero unresolved held events, unpriced held sessions or unresolved company-entry fills. The 286 rotation-challenger tests passed, including missing-prior, weekend, changed-rank, exit, +2% boundary and fee-accounting checks.

Evidence SHA-256 `d5a040917d8765a7cdac7a69ad32b017162eae6730911d8cbb73453a41629606`. Holdings reconstruction SHA-256 `bab3ccf53729773a39593c74d8bb23541eb1ac536b3e4f7baf83aaa61adb4a94`. [Sanitized matched accounts](nifty500_rank_first_daily_switching_2026-12-17_v1.json) · [Frozen downside controls](nifty500_rank_first_daily_downside_2026-12-17_v1.json)

## Reproduction

```sh
PYTHONHASHSEED=0 PYTHONPATH=.:src .venv/bin/python research/rotation_challenger/portfolio_research.py \
  --nifty500-rank-first-daily-switching "$HOME/SwingTradingAIAssistantData"
```

The 2015–25 comparison cuts the continuous account at 31 December 2025. The full comparison extends through 14 December 2026. The study remains constrained by the retained historical membership and industry classifications and the modeled next-open fills. It applies to the historical research runner only.
