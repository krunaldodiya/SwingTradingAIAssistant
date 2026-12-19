# Dated corrections for 2 Nifty 500 membership changes

[Historical exceptions](delivery_membership_exceptions_v1.md) · [Source validation](delivery_notice_supplement.py) · [Replay](delivery_notice_trial.py) · [Boundary tests](test_delivery_notice_supplement.py)

The [official release archive](https://www.niftyindices.com/press-release) identifies 2 changes missing from the frozen ledger. This isolated supplement applies to the Nifty 500 only. Keep both the ledger and reference portfolios unchanged.

| Announcement | First effective session | Previous session | Removed | Added |
|---|---|---|---|---|
| [17 Oct 2016, section 10](https://www.niftyindices.com/Press_Release/ind_prs17102016.pdf) | 15 Nov 2016 | 11 Nov 2016 | CAIRN | CROMPTON |
| [31 Aug 2018, section 1](https://www.niftyindices.com/Press_Release/ind_prs31082018.pdf) | 28 Sep 2018 | 27 Sep 2018 | KPIT | SHILPAMED |

The first release contains multiple effective dates. Its section C applies the November date to this index. The second release also revises smaller indices. Only the explicit Nifty 500 pair is used. Both changes agree with the independently retained [exchange workbook](nifty500_workbook_notice_crosscheck.json). The dates establish the published day without relying on an intraday release time.

Store each linked PDF under its original basename in the dedicated data root under `universe_snapshots/nifty500-notice-supplement-v1`. The supplement pins both PDFs and checks outgoing and incoming security identifiers against the original exchange archives on both sides of each boundary. Match by security identifier when the replay uses a different ticker. Neither the 2016 replacement nor the 2018 replacement should influence decisions before its effective date.

Apply these changes to active reference rosters older than the relevant event, stopping when a later roster takes over. Remove the outgoing identifier from the eligible set while keeping valuation history and normal exit logic. Admit a missing incoming stock only with 241 consecutive observed price sessions in the retained panel. Count unsupported additions separately. This focused test cannot establish completeness for other events or gaps between observations.

Run the trial using the capacity checkout first on the import path, followed by the original research directory and source tree, with the original repository argument. Reproduce split-adjusted controls, the volatility conditions and selective-sizing NAV and fill fingerprints. Recompute market breadth, relative ranks, regime labels and the daily control's volatility history for the modified universe. Apply the same selective sizing rules using that revised history. Compare daily and selective portfolios at both cost levels. No policy promotion or live use follows from this check.
