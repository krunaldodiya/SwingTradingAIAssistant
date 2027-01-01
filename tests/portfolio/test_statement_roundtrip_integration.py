from __future__ import annotations

import copy
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from statement_test_helpers import (
    SERIAL_2026_12_18,
    csv_bytes,
    single_sheet_xlsx,
    smartapi_section_document,
    smartapi_trade_row,
)

from swing_trading_ai_assistant.portfolio import angel_one_trades_xlsx as trades_xlsx
from swing_trading_ai_assistant.portfolio import cli as cli_module
from swing_trading_ai_assistant.portfolio import statement_reconciliation as recon
from swing_trading_ai_assistant.portfolio.errors import PortfolioError

FORMATS = ("csv", "xlsx")

BASE_VALUES: dict[str, Any] = {
    "Scrip/Contract": "SYNTH1",
    "Buy/Sell": "BUY",
    "Buy Price": "100.00",
    "Sell Price": "",
    "Quantity": 10,
    "Brokerage": "20.00",
    "GST": "3.60",
    "STT": "10.00",
    "Sebi Tax": "0.00",
    "Exchange Turnover Charges": "0.00",
    "Stamp Duty": "0.00",
    "Other Charges": "0.00",
    "IPFT Charges": "0.00",
    "Order Type": "LIMIT",
    "Segment": "CAPITAL",
    "Exchange": "NSE",
    "Order ID": "ORD1",
    "Trade ID": "TRD1",
    "Date": "2026-12-18",
    "Product": "CNC",
}


def _report_bytes(
    rows: list[dict[str, Any]],
    *,
    source_format: str,
    include_product_column: bool = True,
) -> bytes:
    header = [*trades_xlsx.REQUIRED_COLUMNS]
    if include_product_column:
        header.append("Product")
    table_rows: list[list[Any]] = []
    for overrides in rows:
        values = {**BASE_VALUES, **overrides}
        if source_format == "xlsx":
            values = {**values, "Date": SERIAL_2026_12_18}
        table_rows.append([values.get(column, "") for column in header])
    if source_format == "csv":
        return csv_bytes([header, *table_rows])
    assert source_format == "xlsx"
    return single_sheet_xlsx([header, *table_rows], sheet_name="TradeBook And Charges")


def _parse_report(
    rows: list[dict[str, Any]],
    *,
    source_format: str,
    include_product_column: bool = True,
) -> dict[str, Any]:
    payload = _report_bytes(
        rows,
        source_format=source_format,
        include_product_column=include_product_column,
    )
    return trades_xlsx.parse_trades_report(payload, source_format=source_format)


def _smartapi_document(*records: dict[str, Any]) -> dict[str, Any]:
    return smartapi_section_document(records=list(records))


@pytest.mark.parametrize("source_format", FORMATS)
@pytest.mark.parametrize("product", ("MIS", "NRML", "MTF", "XX_UNKNOWN"))
def test_external_products_roundtrip_reconcile_as_external(
    product: str, source_format: str
) -> None:
    report = _parse_report([{"Product": product}], source_format=source_format)
    trade = report["trades"][0]
    order = report["orders"][0]
    assert trade["classification"] == "EXTERNAL"
    assert trade["product"] == product
    assert trade["order_type"] == "LIMIT"
    assert order["product"] == product
    assert order["order_type"] == "LIMIT"

    reconciled = recon.reconcile_statement_sources(
        trades_reports=[report],
        smartapi_trade_documents=[
            _smartapi_document(smartapi_trade_row(product_type="MIS"))
        ],
    )
    assert reconciled["status"] == "RECONCILED"
    assert reconciled["non_equity_external_count"] == 2
    assert reconciled["equity_cost_calibration"]["sample_groups"] == 0
    assert reconciled["non_equity_cost_diagnostic"]["sample_groups"] == 1
    assert reconciled["single_source_groups"] == []
    group = reconciled["matched_groups"][0]
    assert group["classification"] == "EXTERNAL"
    assert group["is_external"] is True
    assert group["mismatch_flags"] == []
    assert group["allocation"] is None
    for member in group["members"]:
        assert member["allocation"] is None


def test_cli_import_trades_report_json_roundtrip_reconciles(
    tmp_path: Path,
) -> None:
    tmp_path.chmod(0o700)
    source_path = tmp_path / "trades.csv"
    source_path.write_bytes(_report_bytes([{"Product": "MIS"}], source_format="csv"))
    report_path = tmp_path / "trades-report.json"
    assert (
        cli_module.main(
            [
                "import-trades-report",
                "--input",
                str(source_path),
                "--output",
                str(report_path),
            ]
        )
        == 0
    )
    emitted = json.loads(report_path.read_text(encoding="utf-8"))
    assert emitted["trades"][0]["product"] == "MIS"
    assert emitted["trades"][0]["order_type"] == "LIMIT"
    assert emitted["trades"][0]["classification"] == "EXTERNAL"
    assert emitted["orders"][0]["product"] == "MIS"
    assert emitted["orders"][0]["order_type"] == "LIMIT"

    reconciled = recon.reconcile_statement_sources(
        trades_reports=[emitted],
        smartapi_trade_documents=[
            _smartapi_document(smartapi_trade_row(product_type="MIS"))
        ],
    )
    assert reconciled["status"] == "RECONCILED"
    group = reconciled["matched_groups"][0]
    assert group["classification"] == "EXTERNAL"
    assert group["is_external"] is True
    assert group["mismatch_flags"] == []
    assert reconciled["equity_cost_calibration"]["sample_groups"] == 0


def test_mixed_equity_and_external_roundtrip_reconciles() -> None:
    report = _parse_report(
        [
            {
                "Product": "CNC",
                "Order ID": "ORD-EQ",
                "Trade ID": "TRD-EQ",
            },
            {
                "Product": "MIS",
                "Order ID": "ORD-MIS",
                "Trade ID": "TRD-MIS",
            },
        ],
        source_format="csv",
    )
    trades_by_id = {row["trade_id"]: row for row in report["trades"]}
    assert trades_by_id["TRD-EQ"]["product"] == "CNC"
    assert trades_by_id["TRD-EQ"]["classification"] == "EQUITY_CASH_DELIVERY"
    assert trades_by_id["TRD-MIS"]["product"] == "MIS"
    assert trades_by_id["TRD-MIS"]["classification"] == "EXTERNAL"

    reconciled = recon.reconcile_statement_sources(
        trades_reports=[report],
        smartapi_trade_documents=[
            _smartapi_document(
                smartapi_trade_row(
                    trade_id="TRD-EQ",
                    order_id="ORD-EQ",
                    product_type="CNC",
                ),
                smartapi_trade_row(
                    trade_id="TRD-MIS",
                    order_id="ORD-MIS",
                    product_type="MIS",
                ),
            )
        ],
    )
    assert reconciled["status"] == "RECONCILED"
    assert reconciled["single_source_groups"] == []
    assert reconciled["non_equity_external_count"] == 2
    assert reconciled["counts"]["total_input_fills"] == 4
    assert reconciled["counts"]["matched_groups"] == 2
    assert reconciled["equity_cost_calibration"]["sample_groups"] == 1
    assert reconciled["equity_cost_calibration"]["total_fee_paise"] == 3_360
    assert reconciled["non_equity_cost_diagnostic"]["sample_groups"] == 1
    assert reconciled["equity_allocation_assigned"] is False

    classifications = {
        group["classification"]: group for group in reconciled["matched_groups"]
    }
    assert set(classifications) == {"EQUITY_CASH_DELIVERY", "EXTERNAL"}
    equity = classifications["EQUITY_CASH_DELIVERY"]
    external = classifications["EXTERNAL"]
    assert equity["is_external"] is False
    assert equity["cross_source_verified"] is True
    assert equity["mismatch_flags"] == []
    assert external["is_external"] is True
    assert external["cross_source_verified"] is True
    assert external["mismatch_flags"] == []
    for group in reconciled["matched_groups"]:
        assert group["allocation"] is None
        for member in group["members"]:
            assert member["allocation"] is None


@pytest.mark.parametrize("source_format", FORMATS)
@pytest.mark.parametrize(
    ("overrides", "include_product_column", "expected_product", "expected_order_type"),
    [
        ({"Product": "CNC"}, True, "CNC", "LIMIT"),
        ({"Product": ""}, True, "", "LIMIT"),
        ({}, False, "", "LIMIT"),
        ({"Order Type": ""}, True, "CNC", ""),
    ],
)
def test_equity_product_variants_roundtrip_reconcile(
    overrides: dict[str, Any],
    include_product_column: bool,
    expected_product: str,
    expected_order_type: str,
    source_format: str,
) -> None:
    report = _parse_report(
        [overrides],
        source_format=source_format,
        include_product_column=include_product_column,
    )
    trade = report["trades"][0]
    assert trade["product"] == expected_product
    assert trade["order_type"] == expected_order_type
    assert trade["classification"] == "EQUITY_CASH_DELIVERY"
    assert report["orders"][0]["product"] == expected_product
    assert report["orders"][0]["order_type"] == expected_order_type

    reconciled = recon.reconcile_statement_sources(
        trades_reports=[report],
        smartapi_trade_documents=[
            _smartapi_document(smartapi_trade_row(product_type="CNC"))
        ],
    )
    assert reconciled["status"] == "RECONCILED"
    assert reconciled["non_equity_external_count"] == 0
    assert reconciled["equity_cost_calibration"]["sample_groups"] == 1
    group = reconciled["matched_groups"][0]
    assert group["classification"] == "EQUITY_CASH_DELIVERY"
    assert group["is_external"] is False
    assert group["mismatch_flags"] == []


@pytest.mark.parametrize("source_format", FORMATS)
def test_futures_nfo_product_roundtrip_reconciles_without_exchange_mismatch(
    source_format: str,
) -> None:
    report = _parse_report(
        [
            {
                "Scrip/Contract": "SYNTHFUT",
                "Product": "FUTSTK",
                "Order Type": "LIMIT",
                "Segment": "FUTURES",
                "Exchange": "NFO",
                "Order ID": "ORD-FUT",
                "Trade ID": "TRD-FUT",
            }
        ],
        source_format=source_format,
    )
    trade = report["trades"][0]
    assert trade["product"] == "FUTSTK"
    assert trade["order_type"] == "LIMIT"
    assert trade["segment"] == "FUTURES"
    assert trade["exchange"] == "NFO"
    assert trade["classification"] == "EXTERNAL"
    assert report["orders"][0]["product"] == "FUTSTK"

    reconciled = recon.reconcile_statement_sources(
        trades_reports=[report],
        smartapi_trade_documents=[
            _smartapi_document(
                smartapi_trade_row(
                    trade_id="TRD-FUT",
                    order_id="ORD-FUT",
                    symbol="SYNTHFUT",
                    exchange="NFO",
                    product_type="NRML",
                )
            )
        ],
    )
    assert reconciled["status"] == "RECONCILED"
    assert reconciled["equity_cost_calibration"]["sample_groups"] == 0
    group = reconciled["matched_groups"][0]
    assert group["classification"] == "EXTERNAL"
    assert group["is_external"] is True
    assert "EXCHANGE_MISMATCH" not in group["mismatch_flags"]
    assert group["mismatch_flags"] == []


@pytest.mark.parametrize(
    "mutate",
    [
        lambda row: row.pop("product"),
        lambda row: row.pop("order_type"),
        lambda row: row.__setitem__("product", 123),
        lambda row: row.__setitem__("product", None),
        lambda row: row.__setitem__("order_type", None),
        lambda row: row.__setitem__("order_type", 123),
        lambda row: row.__setitem__("product_type", "MIS"),
        lambda row: row.__setitem__("product_type", None),
    ],
)
def test_forged_emitted_equity_rows_fail_closed(
    mutate: Callable[[dict[str, Any]], object],
) -> None:
    report = _parse_report([{"Product": "CNC"}], source_format="csv")
    assert report["trades"][0]["product"] == "CNC"
    forged = copy.deepcopy(report)
    mutate(forged["trades"][0])
    with pytest.raises(PortfolioError) as exc:
        recon.reconcile_statement_sources(
            trades_reports=[forged],
            smartapi_trade_documents=[
                _smartapi_document(smartapi_trade_row(product_type="CNC"))
            ],
        )
    assert exc.value.code == "MALFORMED_RESPONSE"


def test_matching_optional_product_type_is_accepted() -> None:
    report = _parse_report([{"Product": "CNC"}], source_format="csv")
    report["trades"][0]["product_type"] = "CNC"
    reconciled = recon.reconcile_statement_sources(
        trades_reports=[report],
        smartapi_trade_documents=[
            _smartapi_document(smartapi_trade_row(product_type="CNC"))
        ],
    )
    assert reconciled["status"] == "RECONCILED"


@pytest.mark.parametrize(
    "mutate",
    [
        lambda row: row.__setitem__("classification", "EXTERNAL"),
        lambda row: row.__setitem__("is_external", True),
    ],
)
def test_forged_emitted_equity_classification_fails_closed(
    mutate: Callable[[dict[str, Any]], object],
) -> None:
    report = _parse_report([{"Product": "CNC"}], source_format="csv")
    forged = copy.deepcopy(report)
    mutate(forged["trades"][0])
    with pytest.raises(PortfolioError) as exc:
        recon.reconcile_statement_sources(trades_reports=[forged])
    assert exc.value.code == "MALFORMED_RESPONSE"
    assert exc.value.message == "trade classification is inconsistent"


def test_forged_external_row_hiding_product_fails_closed() -> None:
    report = _parse_report([{"Product": "MIS"}], source_format="csv")
    assert report["trades"][0]["classification"] == "EXTERNAL"
    forged = copy.deepcopy(report)
    forged["trades"][0]["product"] = "CNC"
    with pytest.raises(PortfolioError) as exc:
        recon.reconcile_statement_sources(trades_reports=[forged])
    assert exc.value.code == "MALFORMED_RESPONSE"
    assert exc.value.message == "trade classification is inconsistent"

    deleted = copy.deepcopy(report)
    del deleted["trades"][0]["product"]
    with pytest.raises(PortfolioError) as exc:
        recon.reconcile_statement_sources(trades_reports=[deleted])
    assert exc.value.code == "MALFORMED_RESPONSE"
