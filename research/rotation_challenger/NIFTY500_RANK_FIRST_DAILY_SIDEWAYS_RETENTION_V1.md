# Daily Rank-First top-20 retention in sideways markets

**17 December 2026 IST · Exploratory historical comparison**

Compare plain daily, top-20 incumbent retention on every review, and the same retention restricted to sideways decision closes. The rule was specified in [the research PRD](../../docs/prd/2026-12-15-long-horizon-swing-research-prd.md) at commit `d1ba8b6c`, after seeing the prior daily accounts. This study is retrospective.

## Frozen rule

One of four ₹2.5 lakh sleeves reviews each exchange close. For the decision regime, take the median 20-session return on action-adjusted EQ closes across the native liquid cohort. The cohort uses dated membership, the native price and liquidity checks, and aligned history before trend and momentum selection. Each measured name needs 21 aligned closes through the decision. A median from −2% through +2%, inclusive, enables the existing top-20 incumbent rule for the reviewed sleeve. Bear, rally and unknown closes use plain daily selection. The filtered ranking still requires native eligibility and preserves the existing industry cap and slot weights.

All six accounts share the corrected 2,961-session Nifty 500 grid, initial ₹10 lakh, whole shares, close-time sizing, next-open limits, corporate-action handling, mandatory exits, cash limits and the option to make no purchase. Costs are 25 and 50 bps round trip. The 2015–25 view cuts the continuous account at its last 2025 close. It keeps the original inception and sleeve cycle and uses only fills and corporate actions through that cutoff. The full view extends through 14 December 2026.

The gate and the execution audit use the same **decision-close** classification. The existing portfolio return statistics separately group daily portfolio returns by the preceding session's benchmark cohort state. Those statistics reflect pre-existing holdings and do not isolate the effect of a switch.

## Measuring switches and fees

A paired target switch counts one removed incumbent and one proposed new name within the same sleeve and review. A paired filled switch requires a full removal and a new entry for the same sleeve at the following open. Partial reductions, adds and risk exits are counted in the fee reconciliation separately. The paired count is the smaller of that review's entry and full-removal leg counts. It measures simultaneous leg activity without assuming which sale funded which buy. All fill fees are grouped by the decision close, including zero-fill sessions in the review denominator.

## Result

**Keep the profile exploratory.** Sideways-only retention raised net CAGR versus plain daily by 1.45 pp at 25 bps and 1.62 pp at 50 bps. Maximum drawdown improved by 2.45 and 2.69 pp. Win rate improved by 0.52 and 0.90 pp, within the one-point tie band. The variant still missed the 15% fallback CAGR and breached the 25% maximum drawdown ceiling at both costs.

Compared with always retaining, sideways-only increased instrument win rate by 3.03 and 3.85 pp at 25 and 50 bps. The full-window growth differences of 0.70 and 0.17 pp were practical ties. Drawdown improved by 1.90 pp at 25 bps and worsened by 0.12 pp at 50 bps. The worst rolling 252-session returns were −19.76% and −21.21%, versus −23.54% and −25.22% for plain daily.

All six accounts and their 2015–25 cutoffs reconciled. Every held session had an admitted NAV mark and none had flagged unresolved held actions. The 2015–25 cutoff contains 2,726 trading sessions and values the account through 31 December 2025. Recovery is measured from the prior peak of the worst drawdown. Win rate uses completed instrument-wide round trips after modeled costs.

| Window | Round-trip bps | Profile | Net CAGR | Win rate | Max drawdown | Peak to recovery | Mean invested | Fees |
|---|---:|---|---:|---:|---:|---:|---:|---:|
| 2015–25 | 25 | Plain daily | 12.46% | 49.71% | 28.70% | 496 | 69.94% | ₹529,456 |
| 2015–25 | 25 | Always retain | 13.09% | 46.91% | 28.14% | Unrecovered | 73.67% | ₹358,981 |
| 2015–25 | 25 | Sideways only | 14.07% | 50.10% | 26.25% | 494 | 70.56% | ₹535,604 |
| 2015–25 | 50 | Plain daily | 9.90% | 47.52% | 31.37% | 545 | 69.93% | ₹898,385 |
| 2015–25 | 50 | Always retain | 11.23% | 44.22% | 28.56% | Unrecovered | 73.50% | ₹634,678 |
| 2015–25 | 50 | Sideways only | 11.71% | 48.21% | 28.68% | 496 | 70.57% | ₹921,795 |
| 2015–Dec 14 2026 | 25 | Plain daily | 13.44% | 49.48% | 28.70% | 496 | 69.82% | ₹617,452 |
| 2015–Dec 14 2026 | 25 | Always retain | 14.19% | 46.97% | 28.14% | 591 | 73.54% | ₹418,695 |
| 2015–Dec 14 2026 | 25 | Sideways only | 14.89% | 50.00% | 26.25% | 494 | 70.46% | ₹626,354 |
| 2015–Dec 14 2026 | 50 | Plain daily | 10.86% | 47.32% | 31.37% | 545 | 69.79% | ₹1,033,772 |
| 2015–Dec 14 2026 | 50 | Always retain | 12.31% | 44.36% | 28.56% | 583 | 73.37% | ₹733,235 |
| 2015–Dec 14 2026 | 50 | Sideways only | 12.49% | 48.21% | 28.68% | 496 | 70.48% | ₹1,064,455 |

## Switches and fees by decision regime

The gate classified 871 closes as sideways, 1,355 as rally and 735 as bear. All 622,598 observed eligible name-sessions had aligned return evidence, with 67 to 372 names per close. The sideways rule actually changed the shortlist on 707 closes at 25 bps and 712 at 50 bps.

Relative to plain daily, sideways paired fills fell from 1,447 to 575 at 25 bps and from 1,445 to 576 at 50 bps. Sideways fees fell by ₹52,237 and ₹83,625, while total fees rose by ₹8,903 and ₹30,683 as fees on rally and bear decisions increased. These are portfolio-path effects. Holdings retained on one review affect the next review even when it uses plain selection.

Cells give paired filled switches / total fees. The underlying target switches, opening legs, full removals and fee categories are in the aggregate evidence.

| Window | Round-trip bps | Decision regime | Reviews | Plain daily | Always retain | Sideways only |
|---|---:|---|---:|---:|---:|---:|
| 2015–25 | 25 | Sideways | 795 | 1,326 / ₹166,244 | 585 / ₹120,515 | 531 / ₹123,314 |
| 2015–25 | 25 | Rally | 1,272 | 1,871 / ₹256,844 | 862 / ₹165,239 | 1,931 / ₹291,510 |
| 2015–25 | 25 | Bear | 659 | 1,369 / ₹106,367 | 715 / ₹73,227 | 1,390 / ₹120,779 |
| 2015–25 | 50 | Sideways | 795 | 1,327 / ₹281,467 | 601 / ₹214,982 | 532 / ₹211,198 |
| 2015–25 | 50 | Rally | 1,272 | 1,870 / ₹436,260 | 863 / ₹289,565 | 1,958 / ₹502,272 |
| 2015–25 | 50 | Bear | 659 | 1,359 / ₹180,659 | 710 / ₹130,131 | 1,384 / ₹208,325 |
| 2015–Dec 14 2026 | 25 | Sideways | 871 | 1,447 / ₹199,033 | 635 / ₹142,332 | 575 / ₹146,796 |
| 2015–Dec 14 2026 | 25 | Rally | 1,355 | 1,977 / ₹292,516 | 896 / ₹190,263 | 2,043 / ₹334,590 |
| 2015–Dec 14 2026 | 25 | Bear | 735 | 1,506 / ₹125,903 | 795 / ₹86,100 | 1,533 / ₹144,969 |
| 2015–Dec 14 2026 | 50 | Sideways | 871 | 1,445 / ₹331,810 | 649 / ₹250,793 | 576 / ₹248,185 |
| 2015–Dec 14 2026 | 50 | Rally | 1,355 | 1,975 / ₹491,320 | 893 / ₹331,431 | 2,063 / ₹570,022 |
| 2015–Dec 14 2026 | 50 | Bear | 735 | 1,495 / ₹210,642 | 790 / ₹151,012 | 1,528 / ₹246,247 |

All four control accounts reproduced the frozen NAV and fill digests, metrics, review counts and recovery exactly. The 267 rotation-challenger tests passed, including cutoff causality, exact regime boundaries, and next-open switch and fee attribution. The JSON contains aggregate evidence and dated cohort counts without source quotes, fill rows or account data.

Evidence SHA-256 `d2738d37a71f00e42b965f597c6bb8fb81e6e17627e89d89b4cda3c49bf0075a`. [Versioned matched accounts](nifty500_rank_first_daily_sideways_retention_2026-12-17_v1.json) · [Frozen daily comparison](nifty500_rank_first_daily_only_2026-12-17_v1.json)

## Reproduction

```sh
PYTHONHASHSEED=0 PYTHONPATH=.:src .venv/bin/python research/rotation_challenger/portfolio_research.py \
  --nifty500-rank-first-daily-sideways-retention "$HOME/SwingTradingAIAssistantData"
```

The runner requires the immutable daily comparison and engine hashes and exact control NAV and fill digests. It uses retained archive inputs and writes aggregate research evidence within the repository. Historical membership and industry classifications remain constrained by the retained evidence and the matched historical runner's fallback rules. Auction market impact, independent forward validation and live trading are outside this comparison. The PRD, installed timers and operational data were left untouched.
