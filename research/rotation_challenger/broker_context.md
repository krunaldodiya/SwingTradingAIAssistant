# Read-only account context for Rank-First Daily

Run broker_context.py manually from the project root with PYTHONPATH=.:src and the registered account environment injected by the private credentials manager. Use a private terminal with no logging. No scheduled login, local snapshot, broker mutation or change to paper custody. The script requires exactly one account and a current IST sealed ranking matching the archived inputs.

[Angel One funds and margins](https://smartapi.angelone.in/docs/MarketData) supplies RMS cash and net. Use the lesser nonnegative amount, never add collateral, borrowing, intraday pay-ins or expected sale proceeds. Read twice and abort on changed cash. This ceiling does not prove settled delivery buying power. The authenticated connection checks the registered credential identity and any returned client code. These sequential reads are not atomic.

One quarter of cash illustrates a fresh allocation only. Exclude held tickers and matching ISINs, recent fills, positions and possible standing orders. An outstanding order blocks all sizing. Do not add fills, positions and holding quantities together. Do not interpret zero illustrative shares as a rejection by the historical strategy. The account may contain unrelated investments.

Before recommending any change, reconcile broker and exchange identities including BSE aliases, settlement, active trigger reservations, existing positions, actual allocation attribution and entry history. Reuse the historical planner to compare target shares with owned and pending units. Separate new entries from increases, partial reductions from full exits, and unchanged holdings from missing evidence. Require portfolio-wide risk limits, confirmed action coverage, timely calendar, morning reread and price checks. A missing shortlist rank alone never authorizes an exit. Keep each recommendation explainable and subject to human review.

## Sizing safeguards

Suppress the whole hypothetical sizing column when the connector flags a missing trigger status or truncated trigger list, a potentially active buy trigger could consume cash, an order is open or has pending quantity, or relevant activity cannot be mapped directly to an NSE equity ticker. Block cross-exchange inference until a dated instrument identifier mapping exists. Keep broker limitations visible. A null quantity indicates an unavailable calculation. A zero may reflect exclusion or rounding. Neither is an instruction to transact.

Next verify cross-exchange aliases by dated token and ISIN and recheck unresolved standing instructions using read-only broker evidence. Never infer that an absent status means a cancelled rule.

For exactly one missing status in a listing with distinct IDs, the account review also checks [SmartAPI GTT Rule Details](https://smartapi.angelone.in/docs/Edis/). Accept only a complete parsed response identical to the listed record apart from its status. An incomplete or conflicting response leaves the original limitation in force. Normal portfolio listing does not issue this additional lookup.

## Dated BSE identities

The [18 December BSE equity file](https://www.bseindia.com/download/BhavCopy/Equity/BhavCopy_BSE_CM_0_0_0_20261218_F_0000.CSV) is retained locally under agent-research/bse-identity in the dedicated root. Its pinned digest, trade and business dates, exchange, segment and 5,126 distinct instrument IDs were checked. It was acquired after the scan and is used for the current read-only comparison only. No earlier decision or historical simulation uses it.

Require a matching numeric instrument ID and exact BSE symbol before mapping a stock through ISIN to the same-session roster. For a trade also require a unique order by broker order ID, matching side, product, exchange, symbol, sufficient filled quantity and no conflicting token. Preserve the separate unique order identifier. This is an identity check only, not a reconstruction of settled quantities. Mapping applies only to temporary activity flags. Missing or unpinned dates cannot reuse this file. See the automated capture procedure below.

## Automatic public reference

With SWING_BSE_IDENTITY=1, the existing after-close service requests the full public BSE equity reference after publishing the Rank-First Daily report. No holdings, credentials or individual symbols enter this request. A failure leaves the research ranking intact and emits a warning. The interactive broker review independently checks a fresh public response before login. The service has no new brokerage access.

Use the existing bounded HTTP transport. Require a successful exact URL response on the same India date, consistent trade and business dates, BSE cash segment, distinct numeric IDs and a nonempty roster intersection. Retain the first bytes, checksum and scheduled capture receipt in the dedicated private root. Reject changed bytes. The original Friday pin remains enforced. A first observation on a new day is a local checksum of the HTTPS response, not an exchange signature. Roster overlap does not imply complete coverage.

Friday's manual capture and retry matched all 5,126 instrument IDs, with 494 rows mapping to the supported roster. The installed service configuration was verified. The next natural scheduled capture remains to be observed. The unresolved standing instruction continues to block quantities.

Only positive settled quantity rows appear in the active holdings view. Preserve zero-quantity records as activity flags and track T1 separately. Compare weights excluding cash, unrealized return against cost and matching dated quotes. Missing or nonzero RMS payout usage blocks hypothetical budgets and share quantities until the broker field is reconciled. Do not infer a withdrawal, subtract the field again or treat the cash ceiling as guaranteed purchasing power. Both reads must match on cash, net and payout fields.
