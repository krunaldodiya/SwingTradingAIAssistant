# Can entry type predict a winning purchase?

17 December 2026 IST · [Aggregate evidence](nifty500_daily_delivery_and_calibration_v1.json) · [Outcome definitions](NIFTY500_DAILY_COMPANY_OUTCOMES_V1.md) · [Delivery model](NSE_DELIVERY_COSTS.md)

The historical probability estimates failed to beat a fixed 50% forecast at either cost level. Keep the forecasts out of stock selection and sizing. Missing labels stay unscored. These results describe actual simulated purchases conditional on filling, so they cannot be assigned to the entire evening watchlist.

| Original round trip | Observed / purchased | Scored after warm-up | Wins | Fixed Brier | Pooled Brier | By entry type Brier |
|---|---:|---:|---:|---:|---:|---:|
| 25 bps | 7,445 / 7,912 | 7,110 | 3,675 | 0.25000 | 0.25143 | 0.25208 |
| 50 bps | 7,449 / 7,915 | 7,110 | 3,613 | 0.25000 | 0.25164 | 0.25228 |

Lower Brier scores indicate smaller squared forecast errors. For each review, admit only labels whose twentieth-session close preceded the review date. Require at least 100 prior observed fills from ten distinct reviews in the relevant group. Compare the same observations against all earlier eligible fills and a fixed half probability. The three groups are new companies, companies already held in another allocation, and additions to the same allocation. Overlapping horizons and repeated companies make the observations dependent. Publication times for historical adjustments remain incomplete. This retrospective exercise does not demonstrate predictive value on new data.

## Repricing without changing trades

| Flat rate | Simulated orders | Sell orders | Assumed demat debits | Original fees | Standard delivery estimate | Implied round trip |
|---|---:|---:|---:|---:|---:|---:|
| 25 bps | 14,874 | 6,962 | 6,928 | ₹6,14,710 | ₹9,98,082 | 40.59 bps |
| 50 bps | 14,879 | 6,964 | 6,930 | ₹10,27,971 | ₹9,01,379 | 43.84 bps |

Both controls had zero security-days with opposite sides. Each simulated allocation order pays brokerage, with one debit per security per sale day. The implied rate is twice total estimated costs divided by combined buy and sell turnover, scaled to basis points. The higher-cost control turned over less money, which explains why the two order sets imply different totals. These are fixed-order estimates only. Cash-aware replay must reprice and resize the portfolio at every step.

## Verification

Run from the research directory after generating the private evidence as described in the outcome report. No market rows, account identifiers or broker credentials are included in the aggregate evidence.

```python
import json
from pathlib import Path

from daily_calibration import audit_saved_accounts

actual = audit_saved_accounts(
    Path("nifty500_daily_company_outcomes_v1.json"),
    Path.home() / "SwingTradingAIAssistantData",
)
saved = Path("nifty500_daily_delivery_and_calibration_v1.json")
assert json.loads(json.dumps(actual, default=str)) == json.loads(saved.read_text())
```
