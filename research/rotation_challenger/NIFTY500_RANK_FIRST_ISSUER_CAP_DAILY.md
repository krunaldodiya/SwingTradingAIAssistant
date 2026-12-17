# 5% issuer cap with daily fresh entries · Nifty 500

17 December 2026 IST · ₹10 lakh · corrected 2,961-session grid · 1 January 2015–14 December 2026

## Matched comparison

The interaction replay uses the fixed industry-ranked Buffered Breadth Rank-first selection and four sleeves at phases 0, 5, 10 and 15. The four accounts are native reviews, unrestricted daily supplementation, native reviews with the 5% portfolio-wide issuer cap, and daily supplementation with the same cap. The first three must reproduce their frozen controls. All accounts use the same raw EQ opening fills, verified mark and custody rules, whole shares and 25/50 bps round-trip costs. [Daily-entry control](NIFTY500_DAILY_FRESH_ENTRIES.md) · [Issuer-cap control](NIFTY500_RANK_FIRST_ISSUER_CAP.md) · [Research PRD](../../docs/prd/2026-12-15-long-horizon-swing-research-prd.md)

All sleeves advance once per session before the research rules see their closing state. The ordinary daily rule checks fresh opportunities on off-review sessions and leaves native reviews intact. The combined account applies the issuer cap to every new reservation at its original limit after constructing the original order list. It resolves custody aliases as their effective close is reached and blocks a supplemental entry if any sleeve already holds or has reserved the issuer. The caps and available cash include existing reservations and give capacity back after actual sales. Cash freed by clipping stays unused at that close. Each filled buy must match one distinct reservation and execute at the following session's EQ open. Historical membership and industry coverage remain incomplete.

## Results

**Keep daily eligibility assessment and the native portfolio rule.** The combined account stayed below the 25% drawdown ceiling at both costs. It gave up 1.59 and 2.30 percentage points of net CAGR versus native reviews, and both results fell below the 15% fallback floor. Adding daily buys to the cap-only account increased drawdown materially for a 0.60 pp CAGR gain at 25 bps and a 0.50 pp decline at 50 bps. The combined rule failed the joint criteria against every control. [Reconciled accounts, annual and regime results, and reservation ledger](nifty500_rank_first_issuer_cap_daily_2026-12-17.json)

| Cost | Account | Net CAGR | Instrument win | Max drawdown | Peak to recovery, sessions | Mean invested | New positions | Turnover | Fees |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 25 bps | Native | 14.15% | 52.62% | 24.54% | 478 | 62.18% | 815 | ₹19.03Cr | ₹2.38L |
| 25 bps | Daily only | 14.01% | 51.33% | 25.87% | 501 | 66.18% | 1,068 | ₹21.70Cr | ₹2.71L |
| 25 bps | Cap only | 11.97% | 53.64% | 19.67% | 135 | 50.20% | 849 | ₹13.66Cr | ₹1.71L |
| 25 bps | Combined | 12.57% | 54.28% | 22.61% | 501 | 54.97% | 1,067 | ₹16.44Cr | ₹2.06L |
| 50 bps | Native | 13.12% | 51.98% | 25.22% | 491 | 62.21% | 821 | ₹17.82Cr | ₹4.45L |
| 50 bps | Daily only | 12.86% | 50.62% | 25.76% | 501 | 65.87% | 1,055 | ₹19.58Cr | ₹4.90L |
| 50 bps | Cap only | 11.32% | 52.86% | 19.91% | 489 | 50.17% | 852 | ₹13.11Cr | ₹3.28L |
| 50 bps | Combined | 10.82% | 51.89% | 24.71% | 503 | 54.94% | 1,073 | ₹14.70Cr | ₹3.68L |

Win rate uses fee-inclusive instrument episodes closed flat to flat across all sleeves. Recovery measures time from each account's own worst peak. The combined account's deepest decline ran from 31 August 2018 to 23 March 2020 at both costs. The native account's deepest decline ended 3 March 2025. The 25 bps combined run recovered the 2018 peak on 14 September 2020, two sessions ahead of the 50 bps run.

### Daily coverage and the source of the risk change

| Off-review activity | 25 bps daily only | 25 bps combined | 50 bps daily only | 50 bps combined |
|---|---:|---:|---:|---:|
| Off-review sessions assessed | 2,368 | 2,368 | 2,368 | 2,368 |
| Qualified shortlist observations | 23,658 | 23,658 | 23,658 | 23,658 |
| Already held or reserved | 21,200 | 21,359 | 21,186 | 21,318 |
| Insufficient slot, cash or risk room | 1,835 | 1,702 | 1,861 | 1,729 |
| Known action or lock | 15 | 15 | 15 | 15 |
| Supplemental reservations | 608 | 582 | 596 | 596 |
| Supplemental fills | 597 | 574 | 587 | 587 |
| Distinct supplemental fill sessions | 479 | 480 | 464 | 480 |

**The issuer cap clipped zero off-review orders at either cost.** The fresh-entry rule already blocked held and pending issuers. The cap did bind on 1,695/1,685 native reservations in the combined account, including 866/867 full cancellations. Changing native allocations altered the later supplemental opportunities. At 50 bps the combined account filled the same number of supplemental orders as daily-only across 16 more sessions. Relative to cap-only, daily supplementation put about 4.77 pp more capital to work at either cost.

As a descriptive interaction, compare the change from cap-only to combined with the change from native to daily-only. The incremental CAGR effect shifted by +0.75/−0.24 pp at 25/50 bps. The incremental drawdown penalty increased by 1.61/4.26 pp. These are differences between continuous, path-dependent accounts.

| Prior-close regime | Sessions | 25 bps cap only → combined, mean net bps/session | 50 bps cap only → combined |
|---|---:|---:|---:|
| Bear | 864 | 2.62 → 2.86 | 2.33 → 2.37 |
| Sideways | 953 | 4.23 → 3.95 | 4.09 → 3.41 |
| Rally | 1,144 | 7.16 → 7.91 | 6.90 → 7.10 |

All frozen controls reproduced at both costs. The daily-only reservation ledgers and cap-only order audits also matched. All eight accounts reconciled and had zero held-unpriced sessions and zero flagged unresolved held events under the retained evidence. The combined accounts linked 3,116 and 3,119 total buys to distinct prior-close reservations, including every supplemental fill above. All 608 regression tests passed.

## Reproduce

```sh
PYTHONHASHSEED=0 PYTHONPATH=.:research/rotation_challenger .venv/bin/python \
  research/rotation_challenger/portfolio_research.py --nifty500-rank-first-issuer-cap-daily \
  "$HOME/SwingTradingAIAssistantData"
```

For reproduction after a source change, restore the archived runner as `portfolio_research.py` in an isolated copy of the derived research directory. [Exact runner, gzip](portfolio_research.rank_first_issuer_cap_daily_2026-12-17.py.gz)
