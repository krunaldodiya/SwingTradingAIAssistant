# How much does the rally peer result depend on the period?

[Full statistics](delivery_peer_reliability_v1.json) · [Reproduction script](delivery_peer_reliability.py) · [Original comparison](delivery_sector_hold_v1.md)

The 15.13% annualized trial result is descriptive. The capped weak-market retention comparator earned 13.66%. The apparent lead is not robust enough for adoption, and both breach the drawdown ceiling.

| Paired CAGR difference in percentage points | Standard costs | Extra 25 bp |
|---|---:|---:|
| 2015–2026 through December 14, 20-session blocks | −1.27 to +4.13 | −1.45 to +3.93 |
| Same, 60-session blocks | −1.73 to +4.72 | −2.06 to +4.51 |
| 2015–2025 complete years, 20-session blocks | −1.72 to +4.01 | −1.87 to +3.86 |
| Same, 60-session blocks | −2.05 to +4.47 | −2.13 to +4.34 |
| 2016–2025 fund comparison, 20-session blocks | −1.97 to +4.12 | −2.09 to +3.98 |
| Same, 60-session blocks | −2.68 to +4.67 | −2.85 to +4.52 |

Each interval uses the middle 95% of 2,000 paired resamples with seed 500. Drawdown differences also straddle zero in every comparison. Returns were resampled together after trading costs. A resample does not rerun order sizing or market impact on a new history.

The 11 complete years comprise 2,726 sessions including one initial session and 98 weak, 212 sideways and 118 rally episodes tagged by the preceding decision. Episodes and overlapping windows are not independent observations. Six of seven rolling five-year windows favored the trial, but the latest (2021–25) favored the control by 0.26 points at standard costs. Excluding the best trial year, 2021, the remaining ten years compounded to 9.46% versus 8.79% standard and 6.98% versus 6.37% stressed. These omissions retain subsequent holdings and exclude only the specified year's return.

The runner used the frozen ffaeec2d engine first on the import path, reproduced all underlying accounts and validated annual returns against paired daily balances. Results remain retrospective. The original membership timing gaps and incomplete 2026 prevent any claim of ten unseen scored years.
