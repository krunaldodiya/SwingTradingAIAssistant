# Did the abbreviated splits affect the daily controls?

18 December 2026 · [Source cases](delivery_abbreviated_actions_v1.md) · [Replay](delivery_split_controls.py) · [Results](delivery_split_controls_v1.json) · [Reference](delivery_bear_hold_capacity_v2.md)

**All four corrected accounts reproduced every original daily NAV and fill digest.** The original six-account reference also matched in full. No gain or reduction in risk is attributable to these repairs. Keep the 25% drawdown gate closed.

| Daily profile | Extra round-trip cost | Net CAGR | Win rate | Max decline | Earlier JSW Steel fills |
|---|---:|---:|---:|---:|---:|
| Original | 0 bp | 12.56% | 45.42% | 26.81% | 31 |
| Weak-market retention | 0 bp | 13.66% | 46.75% | 26.95% | 22 |
| Original | 25 bp | 9.77% | 43.74% | 30.40% | 32 |
| Weak-market retention | 25 bp | 11.22% | 45.15% | 29.66% | 22 |

Daily Nifty 500, ₹10 lakh, 1 January 2015 through 14 December 2026, 2,961 scored sessions, modeled Angel One fees and 0.5% participation. All 48 annual balances including partial 2026 reconciled to cash plus marked holdings and compounded returns within ₹0.01.

## Scope and safeguards

Eight exact pairs had both predecessor and successor in the replay. SOLARINDS, CAPLIPOINT, ICIL, KARURVYSYA, CGCL, KPRMILL, KNRCON and JSWSTEEL received the isolated correction. None had units carried into the split or fills on either boundary date. Only JSW Steel had prior fills under the predecessor. The direction-group experiment [did hold shares](delivery_direction_groups_v1.md), so this finding does not generalize to other strategies.

Each correction checks three raw EQ prices and requires the predecessor's last quote on the split date and the successor's first quote on the next session. The rule locks both identities on both dates, applies the share multiplier once and transfers ownership without extending the successor's feature history. Existing earlier adjusted prices must match. Only the terminal predecessor observation changes. The replay recomputes cross-sectional data, checks that breadth and market-state changes are confined to affected dates, then rebuilds those dates' rankings and decisions. Three breadth values, one underlying market-state measurement and one ordered target list or weight changed. No market-state label changed. The original and corrected runs maintain separate review counters.

VIJIFIN, BHAGERIA, GULPOLY and STERTOOLS had neither ID in the replay. The two disputed notices remain excluded. ALANKIT had neither ID and DAAWAT only the successor. No ticker-based entitlement was inferred. The isolated overlay is retrospective, with no new permission for paper entries. Keep the source archive and frozen engine unchanged. Require the same accounting and feature checks for new experiments that could carry one of these stocks across the event.
