"""Angel One NSE cash delivery sensitivity, tariff observed 2026-12-17.

https://www.angelone.in/exchange-transaction-charges
One call per executed order, after aggregating partial fills. DP is per
actual ISIN debit. No intraday netting, promotional pricing or income tax.
Retain unrounded estimates until reporting, not contract-note settlement.
"""

from decimal import Decimal

D = Decimal
TARIFF = "angel-one-nse-delivery-2026-12-17"


def delivery_charges(
    value: Decimal, side: str, *, debit: bool, quantity: int
) -> dict[str, Decimal]:
    if (
        side not in ("BUY", "SELL")
        or type(debit) is not bool
        or (side == "BUY" and debit)
    ):
        raise ValueError("invalid delivery side or debit")
    if not value.is_finite() or value <= 0:
        raise ValueError("positive executed order value required")
    brokerage = min(D(20), max(D(5), value * D("0.001")))
    if type(quantity) is not int or quantity < 1:
        raise ValueError("positive whole shares required")
    brokerage = min(brokerage, max(value * D("0.025"), quantity * D("0.25")))
    fees = {
        "brokerage": brokerage,
        "exchange": value * D("0.000030699"),
        "ipft": value * D("0.000000001"),
        "sebi": value * D("0.000001"),
        "demat": D(20 if debit else 0),
    }
    fees["gst"] = sum(fees.values()) * D("0.18")
    fees["stt"] = value * D("0.001")
    fees["stamp"] = value * D("0.00015") if side == "BUY" else D(0)
    return fees
