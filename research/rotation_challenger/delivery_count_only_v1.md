# Two issuers per industry and the effect of incomplete labels

[Count-only results](delivery_count_only_v1.json) · [Identity reconciliation](delivery_count_identity_v1.json) · [Known-label sensitivity](delivery_known_industry_v1.json) · [Earlier controls](delivery_group_cap_v1.md)

**Decision.** The two-issuer rule reduced risk with and without the 10% issuer and 25% industry ceilings. Growth fell below the 15% floor and stressed drawdown exceeded 25% in every count-limited run. Retain as research evidence only. Resolve industry history before further tuning.

| Entry constraints | Net CAGR | Win rate | Maximum decline | Stressed CAGR | Stressed decline |
|---|---:|---:|---:|---:|---:|
| Original industry retention | 15.13% | 45.45% | 27.35% | 12.49% | 29.22% |
| Two per industry alone | 14.28% | 44.69% | 24.56% | 11.88% | 27.23% |
| Two and both size limits | 14.03% | 44.48% | 24.35% | 11.86% | 26.89% |
| Exclude unknown proposals | 14.82% | 47.19% | 26.64% | 12.82% | 28.17% |
| Exclude unknown plus two | 13.48% | 44.48% | 24.38% | 11.81% | 26.14% |
| Exclude unknown plus two and both size limits | 13.54% | 45.01% | 24.53% | 11.72% | 26.06% |

Daily simulation from January 2015 through 14 December 2026 with modeled delivery fees and 25 extra basis points round trip under stress. The count-only account reached 21.03% in one issuer versus 13.51% with both size limits. Ten-year carried CAGR for 2016–25 was 14.17% for count alone, 13.84% with both ceilings and 13.37% for count alone after excluding unknown proposals.

## Displaced purchases

The standard count-only rule blocked 1,451 proposed orders on 1,206 evenings, including 1,432 portfolio-new issuer proposals and 19 different-security proposals sharing an existing issuer key. The combined rule blocked 1,424 and 19 respectively. In 400 count-only cases the industry would have had room if all planned sales filled. No sale was assumed and no pending proceeds were credited. Blocks count proposals, including repeated signals, not unique stocks or foregone fills.

**Correction to earlier concentration reports.** The industry field can contain the literal placeholder Unclassified. Earlier grouped results included this as one category. Their apparent completeness, industry caps and frequency of excess weights describe model buckets only. Even issuer matches can cross buckets. All 19 apparent blocked additions (17 stressed) involved one distinct pair, IN9155A01020 and INE155A01022. The proposed instrument was unclassified while the held instrument had an automotive label. No blocked addition was an exact held security. An issuer key alone does not authorize copying sector labels across securities.

## Sensitivity and limits

Filtering after funding removed 3,501 orders across 1,946 evenings in the standard uncapped industry trial and raised mean cash from 29.5% to 37.65%. With the count limit, 861 additional proposals were blocked, all new issuers. Unknown proposals were rejected before the count check. The earlier ranking and retention logic still saw its original labels. This is a missing-input sensitivity, not a repaired point-in-time classification or proof that the remaining data were available on decision day. All three stressed filtered accounts ended underwater.

Run [count alone](delivery_count_only.py), [identity audit](delivery_count_identity.py) and [known-label filter](delivery_known_industry.py) with the synchronized checkout first on the module path as in the issuer ceiling experiment. All prior combined accounts and blocked counts reproduced. Identity details print locally. No raw orders or broker records are included. The known-label trial leaves cash idle and never substitutes another stock.

Next measure recoverable classification from dated sources before ranking, separated by publication evidence, issuer transitions and industry taxonomy. Do not backfill from today's list or use missing labels as a genuine industry.
