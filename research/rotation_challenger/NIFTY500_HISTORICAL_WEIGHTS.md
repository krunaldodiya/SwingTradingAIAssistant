# Historical index weights and industry labels

17 December 2026 IST · Descriptive end-of-month data only

The [monthly archive inventory](industry_archive_audit_v1.json) covers December 2014 to November 2026. The opening reference plus 87 scored months contain 44,072 constituent rows. The remaining 56 archives lack a usable Nifty 500 table. No later roster is used to fill them.

[Extraction](industry_archive_audit.py) verifies the PDF digest and date, uses the printed column positions, checks row alignment on wrapped names, and compares each printed weight with its share of aggregate index market value. An independent roster comparison uses the existing membership loader, including its layout-based parser for wrapped rows. Published index market value is an index-weight proxy. It does not establish a full-market-cap category.

Within the available reports, the largest ten weights totaled 34.37% in November 2016 and 44.38% in April 2020, the minimum and maximum. Industry label counts fell from 70 in June 2017 to 18 in July. Compare contemporaneous groupings only. A changed grouping alone is insufficient evidence of sector rotation.

[Identity binding](industry_month_end.py) uses the last trading session in each scored month and the existing verified Bhavcopy adapter. A ticker must map to one instrument and series and the instrument cannot be shared by two tickers. [Binding evidence](industry_month_end_v1.json) matches 43,570 of 43,572 scored rows. All rows matched in 85 months. The maximum unmatched index weight was 0.011%. Missing identities remain separate. Each aggregate receipt includes source hashes. The original PDFs and exchange records remain in the local data directory.

The reports were retrieved retrospectively. No original publication timestamp is established, and these classifications must never feed historical decisions without dated availability evidence. For comparisons, keep portfolio cash and unmatched holdings in total NAV, show unmatched percentages independently and report weight differences without inferring their contribution to returns. [Parser and identity tests](test_industry_archive_audit.py) cover missing or shifted fields, duplicate identifiers and offsetting weight errors.
