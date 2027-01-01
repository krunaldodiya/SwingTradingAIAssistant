"""Pure offline cross-source broker statement reconciliation and cost checks.

This module validates the frozen ``broker-contract-note-report@v1`` schema,
normalizes offline Trades & Charges reports, contract-note JSON and SmartAPI
trade-book JSON into one fill model, reconciles distinct sources one-to-one,
compares session-level fee totals only within matching fee scopes, and emits
evidence-only cost calibration.  It never mutates a ledger, never assigns an
allocation and never calls a broker or network service.
"""

from __future__ import annotations

import argparse
import math
import re
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from fractions import Fraction
from pathlib import Path
from typing import Any, Final, cast

from .angel_one_ledger_statement import (
    LEDGER_STATEMENT_SCHEMA,
)
from .angel_one_ledger_statement import (
    RECEIPT_PREFIX as LEDGER_RECEIPT_PREFIX,
)
from .angel_one_trades_xlsx import (
    CANONICAL_FEE_KEYS,
    TRADES_REPORT_SCHEMA,
)
from .angel_one_trades_xlsx import (
    RECEIPT_PREFIX as TRADES_RECEIPT_PREFIX,
)
from .errors import PortfolioError
from .statement_common import (
    EQUITY_CASH_DELIVERY_CLASSIFICATION,
    EXTERNAL_CLASSIFICATION,
    MAX_AMOUNT_PAISE,
    MAX_TEXT_LENGTH,
    StatementArgumentParser,
    canonical_json,
    canonical_sha256,
    classify_statement_fill,
    classify_trade_row,
    execute_cli,
    is_non_equity_external,
    parse_iso_aware_datetime,
    parse_iso_date_strict,
    parse_paise_exact,
    parse_quantity_exact,
    read_json_object,
    sanitize_text,
    to_ist,
    tokenize_label,
    validate_account_label,
    write_immutable_receipt,
)

CONTRACT_NOTE_REPORT_SCHEMA: Final = "broker-contract-note-report@v1"
CONTRACT_NOTE_INGESTION_SCHEMA: Final = "broker-contract-note-ingestion@v1"
RECONCILIATION_REPORT_SCHEMA: Final = "statement-reconciliation-report@v1"
MAX_CONTRACT_NOTE_FILLS: Final = 20_000
SHA256_PATTERN: Final = re.compile(r"^[0-9a-f]{64}$")
_ISIN_PATTERN: Final = re.compile(r"^[A-Z]{2}[A-Z0-9]{9}[0-9]$")
_SYMBOL_PATTERN: Final = re.compile(r"^[A-Z0-9][A-Z0-9._-]{0,63}$")
_PARSER_VERSION_PATTERN: Final = re.compile(r"^[A-Za-z0-9._-]{1,32}$")
_CONTRACT_NOTE_TOP_KEYS: Final[frozenset[str]] = frozenset(
    {
        "schema",
        "source_type",
        "source_sha256",
        "source_format",
        "statement_session",
        "account_label",
        "fills",
        "charges",
        "parser_version",
        "no_cloud_upload",
    }
)
_CONTRACT_NOTE_FILL_KEYS: Final[frozenset[str]] = frozenset(
    {
        "broker_order_id",
        "broker_trade_id",
        "session",
        "isin",
        "symbol",
        "segment",
        "series_or_product",
        "side",
        "quantity",
        "price_paise",
        "trade_timestamp_ist",
        "date_only",
        "classification",
        "allocation",
    }
)
_CONTRACT_NOTE_CHARGE_KEYS: Final[frozenset[str]] = frozenset(
    {
        "fee_scope",
        "brokerage_paise",
        "stt_paise",
        "gst_paise",
        "stamp_paise",
        "sebi_exchange_paise",
        "dp_paise",
        "other_paise",
        "total_fee_paise",
        "fees_complete",
    }
)
_CONTRACT_NOTE_CHARGE_COMPONENTS: Final[tuple[str, ...]] = (
    "brokerage_paise",
    "stt_paise",
    "gst_paise",
    "stamp_paise",
    "sebi_exchange_paise",
    "dp_paise",
    "other_paise",
)
_IST_OFFSET_SECONDS: Final = 5 * 3600 + 30 * 60
_FEE_COMPONENT_FLAGS: Final[dict[str, str]] = {
    "brokerage_paise": "BROKERAGE",
    "stt_paise": "STT",
    "gst_paise": "GST",
    "stamp_paise": "STAMP",
    "sebi_exchange_paise": "SEBI_EXCHANGE",
    "other_paise": "OTHER_FEE",
}
_SOURCE_TYPES: Final = frozenset(
    {"smartapi", "trades_report", "contract_note", "ledger_report"}
)
_FILL_SOURCE_TYPES: Final = frozenset({"smartapi", "trades_report", "contract_note"})
_SESSION_FEE_SCOPE_NOTE: Final = "ACCOUNT_SESSION_TOTAL_ALL_SEGMENTS"
_COST_REFERENCE_BPS: Final[tuple[float, float]] = (20.13, 34.06)


@dataclass(frozen=True)
class NormalizedFill:
    """One normalized statement or SmartAPI fill used for reconciliation."""

    fill_key_id: str
    source_type: str
    source_sha256: str
    session: str | None
    session_unknown: bool
    broker_order_id: str | None
    broker_trade_id: str | None
    symbol: str
    isin: str | None
    exchange: str
    segment_or_product: str
    is_external: bool
    classification: str
    side: str
    quantity: int
    price_paise: int
    notional_paise: int
    trade_timestamp_ist: str | None
    precision: str
    fee_total_paise: int | None
    fee_components: dict[str, int] | None
    fee_components_complete: bool
    fee_scope: str | None
    settlement_date: str | None


@dataclass(frozen=True)
class _ContractNoteInfo:
    statement_session: str
    fees_complete: bool
    total_fee_paise: int
    charges_signature: str


@dataclass(frozen=True)
class _PendingArtifact:
    source_type: str
    source_sha256: str
    source_format: str
    doc: Mapping[str, object]


@dataclass(frozen=True)
class _MatchGroup:
    indices: tuple[int, ...]
    ambiguous: bool


def _require_mapping(value: object, message: str) -> Mapping[str, object]:
    if not isinstance(value, Mapping):
        raise PortfolioError("MALFORMED_RESPONSE", message)
    return cast("Mapping[str, object]", value)


def _require_exact_keys(
    mapping: Mapping[str, object], expected: frozenset[str], message: str
) -> None:
    if set(mapping.keys()) != set(expected):
        raise PortfolioError("UNSUPPORTED_SCHEMA", message)


def _require_int_value(value: object, message: str, *, minimum: int = 0) -> int:
    if not isinstance(value, int) or isinstance(value, bool):
        raise PortfolioError("MALFORMED_RESPONSE", message)
    if value < minimum or value > MAX_AMOUNT_PAISE:
        raise PortfolioError("MALFORMED_RESPONSE", message)
    return value


def _require_text_field(
    value: object, message: str, *, max_length: int = MAX_TEXT_LENGTH
) -> str:
    if not isinstance(value, str) or not value or len(value) > max_length:
        raise PortfolioError("MALFORMED_RESPONSE", message)
    if value != value.strip():
        raise PortfolioError("MALFORMED_RESPONSE", message)
    for character in value:
        codepoint = ord(character)
        if codepoint < 32 or codepoint == 127:
            raise PortfolioError("MALFORMED_RESPONSE", message)
    return value


def _require_sha256(value: object, message: str) -> str:
    if not isinstance(value, str) or SHA256_PATTERN.fullmatch(value) is None:
        raise PortfolioError("MALFORMED_RESPONSE", message)
    return value


def _require_stripped_field(value: object, message: str, *, max_length: int) -> str:
    if not isinstance(value, str):
        raise PortfolioError("MALFORMED_RESPONSE", message)
    return _require_text_field(value.strip(), message, max_length=max_length)


def _require_iso_date_string(value: object, message: str) -> str:
    if not isinstance(value, str):
        raise PortfolioError("MALFORMED_RESPONSE", message)
    return parse_iso_date_strict(value).isoformat()


def _require_optional_contract_id(value: object, message: str) -> str | None:
    if value is None:
        return None
    return _require_text_field(value, message, max_length=128)


def _validate_contract_timestamp(
    value: object, *, date_only: bool, session: str
) -> str | None:
    message = "contract note timestamp is invalid"
    if date_only:
        if value is not None:
            raise PortfolioError("MALFORMED_RESPONSE", message)
        return None
    if not isinstance(value, str):
        raise PortfolioError("MALFORMED_RESPONSE", message)
    try:
        parsed = parse_iso_aware_datetime(value)
    except PortfolioError as exc:
        raise PortfolioError("MALFORMED_RESPONSE", message) from exc
    offset = parsed.utcoffset()
    if offset is None or int(offset.total_seconds()) != _IST_OFFSET_SECONDS:
        raise PortfolioError("MALFORMED_RESPONSE", message)
    if parsed.date().isoformat() != session:
        raise PortfolioError("MALFORMED_RESPONSE", message)
    return value


def _validate_contract_fill(value: object) -> dict[str, object]:
    fill = _require_mapping(value, "contract note fill is invalid")
    _require_exact_keys(
        fill, _CONTRACT_NOTE_FILL_KEYS, "contract note fill keys are invalid"
    )
    session = _require_iso_date_string(
        fill["session"], "contract note fill date is invalid"
    )
    date_only = fill["date_only"]
    if not isinstance(date_only, bool):
        raise PortfolioError("MALFORMED_RESPONSE", "contract note fill is invalid")
    trade_timestamp = _validate_contract_timestamp(
        fill["trade_timestamp_ist"], date_only=date_only, session=session
    )
    isin_raw = fill["isin"]
    if isin_raw is None:
        isin: str | None = None
    elif isinstance(isin_raw, str) and _ISIN_PATTERN.fullmatch(isin_raw) is not None:
        isin = isin_raw
    else:
        raise PortfolioError("MALFORMED_RESPONSE", "contract note ISIN is invalid")
    symbol = fill["symbol"]
    if not isinstance(symbol, str) or _SYMBOL_PATTERN.fullmatch(symbol) is None:
        raise PortfolioError("MALFORMED_RESPONSE", "contract note symbol is invalid")
    segment = _require_text_field(
        fill["segment"], "contract note segment is invalid", max_length=64
    )
    series = _require_text_field(
        fill["series_or_product"], "contract note series is invalid", max_length=64
    )
    side = fill["side"]
    if side not in {"BUY", "SELL"}:
        raise PortfolioError("MALFORMED_RESPONSE", "contract note side is invalid")
    classification = fill["classification"]
    if classification not in {
        EXTERNAL_CLASSIFICATION,
        EQUITY_CASH_DELIVERY_CLASSIFICATION,
    }:
        raise PortfolioError(
            "MALFORMED_RESPONSE", "contract note classification is invalid"
        )
    if fill["allocation"] is not None:
        raise PortfolioError(
            "MALFORMED_RESPONSE", "contract note allocation must be null"
        )
    if (
        classification == EQUITY_CASH_DELIVERY_CLASSIFICATION
        and classify_statement_fill(segment, series)
        != EQUITY_CASH_DELIVERY_CLASSIFICATION
    ):
        raise PortfolioError(
            "MALFORMED_RESPONSE", "contract note classification is invalid"
        )
    return {
        "broker_order_id": _require_optional_contract_id(
            fill["broker_order_id"], "contract note identifier is invalid"
        ),
        "broker_trade_id": _require_optional_contract_id(
            fill["broker_trade_id"], "contract note identifier is invalid"
        ),
        "session": session,
        "isin": isin,
        "symbol": symbol,
        "segment": segment,
        "series_or_product": series,
        "side": side,
        "quantity": _require_int_value(
            fill["quantity"], "contract note quantity is invalid", minimum=1
        ),
        "price_paise": _require_int_value(
            fill["price_paise"], "contract note price is invalid", minimum=1
        ),
        "trade_timestamp_ist": trade_timestamp,
        "date_only": date_only,
        "classification": classification,
        "allocation": None,
    }


def _validate_contract_charges(value: object) -> dict[str, object]:
    charges = _require_mapping(value, "contract note charges are invalid")
    _require_exact_keys(
        charges, _CONTRACT_NOTE_CHARGE_KEYS, "contract note charge keys are invalid"
    )
    if charges["fee_scope"] != "SESSION_TOTAL":
        raise PortfolioError("MALFORMED_RESPONSE", "contract note fee scope is invalid")
    fees_complete = charges["fees_complete"]
    if not isinstance(fees_complete, bool):
        raise PortfolioError("MALFORMED_RESPONSE", "contract note charges are invalid")
    components: dict[str, int] = {}
    for key in _CONTRACT_NOTE_CHARGE_COMPONENTS:
        components[key] = _require_int_value(
            charges[key], "contract note charge amount is invalid"
        )
    total = _require_int_value(
        charges["total_fee_paise"], "contract note total charge is invalid"
    )
    component_sum = sum(components.values())
    if fees_complete and total != component_sum:
        raise PortfolioError(
            "MALFORMED_RESPONSE", "contract note charges do not reconcile"
        )
    if not fees_complete and total < component_sum:
        raise PortfolioError(
            "MALFORMED_RESPONSE", "contract note charges do not reconcile"
        )
    return {
        "fee_scope": "SESSION_TOTAL",
        **components,
        "total_fee_paise": total,
        "fees_complete": fees_complete,
    }


def validate_contract_note_report(doc: Mapping[str, object]) -> dict[str, Any]:
    """Validate the frozen broker-contract-note-report@v1 schema strictly."""
    mapping = _require_mapping(doc, "contract note report is invalid")
    _require_exact_keys(
        mapping, _CONTRACT_NOTE_TOP_KEYS, "contract note report keys are invalid"
    )
    if mapping["schema"] != CONTRACT_NOTE_REPORT_SCHEMA:
        raise PortfolioError("UNSUPPORTED_SCHEMA", "unsupported contract note schema")
    if mapping["source_type"] != "contract_note":
        raise PortfolioError(
            "UNSUPPORTED_SCHEMA", "contract note source type is invalid"
        )
    if mapping["source_format"] != "pdf":
        raise PortfolioError(
            "UNSUPPORTED_SCHEMA", "contract note source format is invalid"
        )
    source_sha = _require_sha256(
        mapping["source_sha256"], "contract note digest is invalid"
    )
    statement_session = _require_iso_date_string(
        mapping["statement_session"], "contract note session is invalid"
    )
    account_label_raw = mapping["account_label"]
    try:
        account_label = validate_account_label(account_label_raw)
    except PortfolioError as exc:
        raise PortfolioError(
            "MALFORMED_RESPONSE", "contract note account label is invalid"
        ) from exc
    parser_version = mapping["parser_version"]
    if (
        not isinstance(parser_version, str)
        or _PARSER_VERSION_PATTERN.fullmatch(parser_version) is None
    ):
        raise PortfolioError(
            "MALFORMED_RESPONSE", "contract note parser version is invalid"
        )
    if mapping["no_cloud_upload"] is not True:
        raise PortfolioError(
            "MALFORMED_RESPONSE", "contract note no-cloud-upload flag is invalid"
        )
    fills_raw = mapping["fills"]
    if not isinstance(fills_raw, list):
        raise PortfolioError("MALFORMED_RESPONSE", "contract note fills are invalid")
    raw_fills = cast("list[object]", fills_raw)
    if len(raw_fills) > MAX_CONTRACT_NOTE_FILLS:
        raise PortfolioError(
            "MALFORMED_RESPONSE", "contract note fills exceed the safe bound"
        )
    fills = [_validate_contract_fill(item) for item in raw_fills]
    charges = _validate_contract_charges(mapping["charges"])
    return {
        "schema": CONTRACT_NOTE_REPORT_SCHEMA,
        "source_type": "contract_note",
        "source_sha256": source_sha,
        "source_format": "pdf",
        "statement_session": statement_session,
        "account_label": account_label,
        "fills": fills,
        "charges": charges,
        "parser_version": parser_version,
        "no_cloud_upload": True,
    }


def extract_contract_notes_from_ingestion(
    doc: Mapping[str, object],
) -> list[dict[str, Any]]:
    """Validate a contract-note ingestion document and return its reports."""
    mapping = _require_mapping(doc, "contract note ingestion document is invalid")
    if mapping.get("schema") != CONTRACT_NOTE_INGESTION_SCHEMA:
        raise PortfolioError(
            "UNSUPPORTED_SCHEMA", "unsupported contract note ingestion schema"
        )
    reports_raw = mapping.get("reports")
    if not isinstance(reports_raw, list):
        raise PortfolioError(
            "MALFORMED_RESPONSE", "contract note ingestion reports are invalid"
        )
    raw_reports = cast("list[object]", reports_raw)
    reports = [
        validate_contract_note_report(
            _require_mapping(item, "contract note ingestion report is invalid")
        )
        for item in raw_reports
    ]
    if "parsed_count" in mapping:
        parsed_count = mapping["parsed_count"]
        if (
            not isinstance(parsed_count, int)
            or isinstance(parsed_count, bool)
            or parsed_count != len(reports)
        ):
            raise PortfolioError(
                "MALFORMED_RESPONSE", "contract note ingestion count is invalid"
            )
    return reports


def _combine_contract_note_reports(
    contract_note_reports: Sequence[Mapping[str, object]],
    contract_note_ingestion_documents: Sequence[Mapping[str, object]],
) -> list[Mapping[str, object]]:
    combined = list(contract_note_reports)
    for raw_doc in contract_note_ingestion_documents:
        doc = _require_mapping(raw_doc, "contract note ingestion document is invalid")
        combined.extend(extract_contract_notes_from_ingestion(doc))
    return combined


def _normalize_optional_id(value: object, message: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise PortfolioError("MALFORMED_RESPONSE", message)
    text = value.strip()
    if not text or text == "0":
        return None
    if len(text) > 256:
        raise PortfolioError("MALFORMED_RESPONSE", message)
    for character in text:
        codepoint = ord(character)
        if codepoint < 32 or codepoint == 127:
            raise PortfolioError("MALFORMED_RESPONSE", message)
    return text


def _normalize_side(value: object, message: str, *, allow_short: bool) -> str:
    if not isinstance(value, str):
        raise PortfolioError("MALFORMED_RESPONSE", message)
    text = value.strip().upper()
    if allow_short and text == "B":
        return "BUY"
    if allow_short and text == "S":
        return "SELL"
    if text in {"BUY", "SELL"}:
        return text
    raise PortfolioError("MALFORMED_RESPONSE", message)


def _json_number_text(value: object, message: str) -> str:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise PortfolioError("MALFORMED_RESPONSE", message)
    if isinstance(value, float) and not math.isfinite(value):
        raise PortfolioError("MALFORMED_RESPONSE", message)
    return str(value)


def _normalize_smartapi_row(raw: object, source_sha: str) -> NormalizedFill:
    row = _require_mapping(raw, "trade record is invalid")
    for key in (
        "trade_id",
        "order_id",
        "symbol",
        "exchange",
        "product_type",
        "side",
        "quantity",
        "price",
    ):
        if key not in row:
            raise PortfolioError("MALFORMED_RESPONSE", "trade record field is invalid")
    trade_id = _normalize_optional_id(
        row["trade_id"], "trade record identifier is invalid"
    )
    order_id = _normalize_optional_id(
        row["order_id"], "trade record identifier is invalid"
    )
    symbol = _require_stripped_field(
        row["symbol"], "trade record symbol is invalid", max_length=128
    ).upper()
    exchange = _require_stripped_field(
        row["exchange"], "trade record exchange is invalid", max_length=64
    ).upper()
    product = _require_stripped_field(
        row["product_type"], "trade record product is invalid", max_length=64
    ).upper()
    side = _normalize_side(
        row["side"], "trade record side is invalid", allow_short=True
    )
    quantity = parse_quantity_exact(
        _json_number_text(row["quantity"], "trade record quantity is invalid")
    )
    price_paise = parse_paise_exact(
        _json_number_text(row["price"], "trade record price is invalid")
    )
    if price_paise <= 0:
        raise PortfolioError("MALFORMED_RESPONSE", "trade record price is invalid")
    session: str | None = None
    timestamp: str | None = None
    session_unknown = True
    precision = "DATE_ONLY"
    reported_raw = row.get("reported_at")
    if isinstance(reported_raw, str) and reported_raw.strip():
        try:
            parsed = parse_iso_aware_datetime(reported_raw)
        except PortfolioError:
            parsed = None
        if parsed is not None:
            ist = to_ist(parsed)
            session = ist.date().isoformat()
            timestamp = ist.isoformat(timespec="seconds")
            session_unknown = False
            precision = "INTRADAY"
    is_external = is_non_equity_external(exchange, product)
    return NormalizedFill(
        fill_key_id="",
        source_type="smartapi",
        source_sha256=source_sha,
        session=session,
        session_unknown=session_unknown,
        broker_order_id=order_id,
        broker_trade_id=trade_id,
        symbol=symbol,
        isin=None,
        exchange=exchange,
        segment_or_product=product,
        is_external=is_external,
        classification=(
            EXTERNAL_CLASSIFICATION
            if is_external
            else EQUITY_CASH_DELIVERY_CLASSIFICATION
        ),
        side=side,
        quantity=quantity,
        price_paise=price_paise,
        notional_paise=quantity * price_paise,
        trade_timestamp_ist=timestamp,
        precision=precision,
        fee_total_paise=None,
        fee_components=None,
        fee_components_complete=False,
        fee_scope=None,
        settlement_date=None,
    )


def _records_in_mapping(
    doc: Mapping[str, object], *, check_section: bool
) -> list[object]:
    if check_section and "section" in doc and doc["section"] != "trades":
        raise PortfolioError("UNSUPPORTED_SCHEMA", "unsupported trade document section")
    for key in ("records", "rows"):
        if key in doc:
            value = doc[key]
            if not isinstance(value, list):
                raise PortfolioError(
                    "MALFORMED_RESPONSE", "trade document rows are invalid"
                )
            return list(cast("list[object]", value))
    for key in ("tradebook_snapshot", "section_body"):
        if key in doc:
            nested = _require_mapping(doc[key], "trade document section is invalid")
            return _records_in_mapping(nested, check_section=False)
    raise PortfolioError("MALFORMED_RESPONSE", "trade document rows are missing")


def _extract_smartapi_rows(doc: Mapping[str, object]) -> list[object]:
    return _records_in_mapping(doc, check_section=True)


def _extract_trades_identity(
    doc: Mapping[str, object],
) -> tuple[str, str, str | None, str | None, list[object]]:
    if doc.get("schema") != TRADES_REPORT_SCHEMA:
        raise PortfolioError("UNSUPPORTED_SCHEMA", "unsupported trades report schema")
    source = _require_mapping(doc.get("source"), "trades report source is invalid")
    sha256 = _require_sha256(source.get("sha256"), "trades report digest is invalid")
    if source.get("receipt") != f"{TRADES_RECEIPT_PREFIX}{sha256}":
        raise PortfolioError("MALFORMED_RESPONSE", "trades report receipt is invalid")
    source_format = doc.get("source_format")
    if not isinstance(source_format, str) or source_format not in {"xlsx", "csv"}:
        raise PortfolioError("UNSUPPORTED_SCHEMA", "trades report format is invalid")
    summary = _require_mapping(doc.get("summary"), "trades report summary is invalid")
    from_date_raw = summary.get("from_date")
    to_date_raw = summary.get("to_date")
    from_date = (
        None
        if from_date_raw is None
        else _require_iso_date_string(from_date_raw, "trades report range is invalid")
    )
    to_date = (
        None
        if to_date_raw is None
        else _require_iso_date_string(to_date_raw, "trades report range is invalid")
    )
    if from_date is not None and to_date is not None and from_date > to_date:
        raise PortfolioError("MALFORMED_RESPONSE", "trades report range is invalid")
    trades_raw = doc.get("trades")
    if not isinstance(trades_raw, list):
        raise PortfolioError("MALFORMED_RESPONSE", "trades report rows are invalid")
    return (
        sha256,
        source_format,
        from_date,
        to_date,
        list(cast("list[object]", trades_raw)),
    )


def _require_fee_int(value: object) -> int:
    return _require_int_value(value, "trades report fee fields are invalid")


def _normalize_trades_product(row: Mapping[str, object]) -> str:
    if "product" not in row:
        raise PortfolioError("MALFORMED_RESPONSE", "trades report product is invalid")
    raw_product = row["product"]
    if type(raw_product) is not str:
        raise PortfolioError("MALFORMED_RESPONSE", "trades report product is invalid")
    product = sanitize_text(raw_product)
    if "product_type" in row:
        raw_product_type = row["product_type"]
        if type(raw_product_type) is not str or (
            sanitize_text(raw_product_type) != product
        ):
            raise PortfolioError(
                "MALFORMED_RESPONSE", "trades report product is invalid"
            )
    return product


def _normalize_trades_order_type(row: Mapping[str, object]) -> str:
    if "order_type" not in row:
        raise PortfolioError(
            "MALFORMED_RESPONSE", "trades report order type is invalid"
        )
    raw_order_type = row["order_type"]
    if type(raw_order_type) is not str:
        raise PortfolioError(
            "MALFORMED_RESPONSE", "trades report order type is invalid"
        )
    stripped = raw_order_type.strip()
    return (
        _require_text_field(
            stripped,
            "trades report order type is invalid",
            max_length=64,
        )
        if stripped
        else ""
    )


def _normalize_trades_row(row: Mapping[str, object]) -> NormalizedFill:
    trade_id_raw = _require_text_field(
        row.get("trade_id"), "trades report identifier is invalid", max_length=256
    )
    broker_trade_id = None if trade_id_raw == "0" else trade_id_raw
    broker_order_id = _normalize_optional_id(
        row.get("order_id"), "trades report identifier is invalid"
    )
    symbol = _require_text_field(
        row.get("scrip"), "trades report symbol is invalid", max_length=MAX_TEXT_LENGTH
    ).upper()
    session = _require_iso_date_string(
        row.get("session"), "trades report session is invalid"
    )
    exchange = _require_text_field(
        row.get("exchange"), "trades report exchange is invalid", max_length=64
    ).upper()
    segment = _require_text_field(
        row.get("segment"), "trades report segment is invalid", max_length=64
    ).upper()
    side = _normalize_side(
        row.get("side"), "trades report side is invalid", allow_short=False
    )
    classification = row.get("classification")
    if classification not in {
        EXTERNAL_CLASSIFICATION,
        EQUITY_CASH_DELIVERY_CLASSIFICATION,
    }:
        raise PortfolioError(
            "MALFORMED_RESPONSE", "trades report classification is invalid"
        )
    order_type = _normalize_trades_order_type(row)
    expected_classification = classify_trade_row(
        segment=segment,
        exchange=exchange,
        product=_normalize_trades_product(row),
        order_type=order_type,
    )[0]
    if classification != expected_classification:
        raise PortfolioError(
            "MALFORMED_RESPONSE", "trade classification is inconsistent"
        )
    if "is_external" in row:
        reported_external = row["is_external"]
        if not isinstance(reported_external, bool) or reported_external != (
            classification == EXTERNAL_CLASSIFICATION
        ):
            raise PortfolioError(
                "MALFORMED_RESPONSE", "trade classification is inconsistent"
            )
    quantity = _require_int_value(
        row.get("quantity"), "trades report quantity is invalid", minimum=1
    )
    price_paise = _require_int_value(
        row.get("price_paise"), "trades report price is invalid", minimum=1
    )
    fee_components = {key: _require_fee_int(row.get(key)) for key in CANONICAL_FEE_KEYS}
    total_fee = _require_fee_int(row.get("total_fee_paise"))
    if sum(fee_components.values()) != total_fee:
        raise PortfolioError(
            "MALFORMED_RESPONSE", "trades report fee fields are invalid"
        )
    if (
        row.get("fees_complete") is not True
        or row.get("fee_components_complete") is not True
        or row.get("fee_scope") != "PER_FILL"
    ):
        raise PortfolioError(
            "MALFORMED_RESPONSE", "trades report fee fields are invalid"
        )
    notional = quantity * price_paise
    if "notional_paise" in row:
        reported_notional = row["notional_paise"]
        if type(reported_notional) is not int or reported_notional != notional:
            raise PortfolioError(
                "MALFORMED_RESPONSE", "trades report notional is invalid"
            )
    settlement_raw = row.get("settlement_date")
    settlement_date = (
        None
        if settlement_raw is None
        else _require_iso_date_string(
            settlement_raw, "trades report settlement date is invalid"
        )
    )
    is_external = classification == EXTERNAL_CLASSIFICATION
    return NormalizedFill(
        fill_key_id="",
        source_type="trades_report",
        source_sha256="",
        session=session,
        session_unknown=False,
        broker_order_id=broker_order_id,
        broker_trade_id=broker_trade_id,
        symbol=symbol,
        isin=None,
        exchange=exchange,
        segment_or_product=segment,
        is_external=is_external,
        classification=cast("str", classification),
        side=side,
        quantity=quantity,
        price_paise=price_paise,
        notional_paise=notional,
        trade_timestamp_ist=None,
        precision="DATE_ONLY",
        fee_total_paise=total_fee,
        fee_components=fee_components,
        fee_components_complete=True,
        fee_scope="PER_FILL",
        settlement_date=settlement_date,
    )


def _normalize_trades_report(
    doc: Mapping[str, object],
) -> tuple[list[NormalizedFill], str | None, str | None, str]:
    sha256, source_format, from_date, to_date, rows = _extract_trades_identity(doc)
    fills: list[NormalizedFill] = []
    for raw in rows:
        row = _require_mapping(raw, "trades report row is invalid")
        normalized = _normalize_trades_row(row)
        fills.append(replace(normalized, source_sha256=sha256))
    return fills, from_date, to_date, source_format


def _normalize_contract_note(
    validated: Mapping[str, object],
) -> tuple[list[NormalizedFill], _ContractNoteInfo]:
    sha256 = cast("str", validated["source_sha256"])
    session = cast("str", validated["statement_session"])
    fills_raw = validated["fills"]
    if not isinstance(fills_raw, list):
        raise PortfolioError("MALFORMED_RESPONSE", "contract note fills are invalid")
    fills: list[NormalizedFill] = []
    for raw_fill in cast("list[object]", fills_raw):
        fill = _require_mapping(raw_fill, "contract note fill is invalid")
        classification = cast("str", fill["classification"])
        is_external = classification == EXTERNAL_CLASSIFICATION
        broker_order_id = _normalize_optional_id(
            fill["broker_order_id"], "contract note identifier is invalid"
        )
        broker_trade_id = _normalize_optional_id(
            fill["broker_trade_id"], "contract note identifier is invalid"
        )
        symbol = cast("str", fill["symbol"]).upper()
        series = cast("str", fill["series_or_product"]).upper()
        segment = cast("str", fill["segment"]).upper()
        quantity = cast("int", fill["quantity"])
        price_paise = cast("int", fill["price_paise"])
        date_only = cast("bool", fill["date_only"])
        fills.append(
            NormalizedFill(
                fill_key_id="",
                source_type="contract_note",
                source_sha256=sha256,
                session=cast("str", fill["session"]),
                session_unknown=False,
                broker_order_id=broker_order_id,
                broker_trade_id=broker_trade_id,
                symbol=symbol,
                isin=cast("str | None", fill["isin"]),
                exchange="",
                segment_or_product=series or segment,
                is_external=is_external,
                classification=classification,
                side=cast("str", fill["side"]),
                quantity=quantity,
                price_paise=price_paise,
                notional_paise=quantity * price_paise,
                trade_timestamp_ist=cast("str | None", fill["trade_timestamp_ist"]),
                precision="DATE_ONLY" if date_only else "INTRADAY",
                fee_total_paise=None,
                fee_components=None,
                fee_components_complete=False,
                fee_scope=None,
                settlement_date=None,
            )
        )
    charges = _require_mapping(
        validated["charges"], "contract note charges are invalid"
    )
    info = _ContractNoteInfo(
        statement_session=session,
        fees_complete=cast("bool", charges["fees_complete"]),
        total_fee_paise=cast("int", charges["total_fee_paise"]),
        charges_signature=canonical_sha256(dict(charges)),
    )
    return fills, info


def _validate_ledger_report_document(doc: Mapping[str, object]) -> tuple[str, str]:
    if doc.get("schema") != LEDGER_STATEMENT_SCHEMA:
        raise PortfolioError("UNSUPPORTED_SCHEMA", "unsupported ledger report schema")
    source = _require_mapping(doc.get("source"), "ledger report source is invalid")
    sha256 = _require_sha256(source.get("sha256"), "ledger report digest is invalid")
    if source.get("receipt") != f"{LEDGER_RECEIPT_PREFIX}{sha256}":
        raise PortfolioError("MALFORMED_RESPONSE", "ledger report receipt is invalid")
    source_format = doc.get("source_format")
    if source_format not in {"xlsx", "csv"}:
        raise PortfolioError("UNSUPPORTED_SCHEMA", "ledger report format is invalid")
    entries = doc.get("entries")
    if not isinstance(entries, list):
        raise PortfolioError("MALFORMED_RESPONSE", "ledger report entries are invalid")
    return sha256, cast("str", source_format)


def _fill_signature(fill: NormalizedFill) -> str:
    return canonical_sha256(
        {
            "source_type": fill.source_type,
            "source_sha256": fill.source_sha256,
            "session": fill.session,
            "session_unknown": fill.session_unknown,
            "broker_order_id": fill.broker_order_id,
            "broker_trade_id": fill.broker_trade_id,
            "symbol": fill.symbol,
            "isin": fill.isin,
            "exchange": fill.exchange,
            "segment_or_product": fill.segment_or_product,
            "is_external": fill.is_external,
            "classification": fill.classification,
            "side": fill.side,
            "quantity": fill.quantity,
            "price_paise": fill.price_paise,
            "trade_timestamp_ist": fill.trade_timestamp_ist,
            "precision": fill.precision,
            "fee_total_paise": fill.fee_total_paise,
            "fee_components": fill.fee_components,
            "fee_components_complete": fill.fee_components_complete,
            "fee_scope": fill.fee_scope,
            "settlement_date": fill.settlement_date,
        }
    )


def _finalize_artifact_fills(
    raw_fills: Sequence[NormalizedFill],
    *,
    artifact_index: int,
) -> tuple[list[NormalizedFill], int]:
    seen_signatures: set[str] = set()
    signature_by_trade_id: dict[str, str] = {}
    result: list[NormalizedFill] = []
    collapsed = 0
    for row_index, raw_fill in enumerate(raw_fills):
        fill = replace(
            raw_fill,
            fill_key_id=f"{raw_fill.source_type}:{artifact_index}:{row_index}",
        )
        signature = _fill_signature(fill)
        if signature in seen_signatures:
            collapsed += 1
            continue
        if fill.broker_trade_id is not None:
            existing = signature_by_trade_id.get(fill.broker_trade_id)
            if existing is not None and existing != signature:
                raise PortfolioError(
                    "RECONCILIATION_MISMATCH", "conflicting duplicate trade id"
                )
            signature_by_trade_id[fill.broker_trade_id] = signature
        seen_signatures.add(signature)
        result.append(fill)
    return result, collapsed


def _bucket_group(
    fills: Sequence[NormalizedFill],
    indices: Sequence[int],
    unmatched: set[int],
) -> tuple[list[int], bool] | None:
    active = [index for index in indices if index in unmatched]
    by_source: dict[str, list[int]] = {}
    for index in active:
        by_source.setdefault(fills[index].source_type, []).append(index)
    if len(by_source) < 2:
        return None
    chosen: list[int] = []
    ambiguous = False
    for source_type in sorted(by_source):
        bucket = sorted(
            by_source[source_type], key=lambda index: fills[index].fill_key_id
        )
        if len(bucket) > 1:
            ambiguous = True
        chosen.append(bucket[0])
    chosen.sort(key=lambda index: fills[index].fill_key_id)
    return chosen, ambiguous


def _accept_group(
    fills: Sequence[NormalizedFill],
    chosen: Sequence[int],
    ambiguous: bool,
    unmatched: set[int],
    groups: list[_MatchGroup],
) -> None:
    for index in chosen:
        unmatched.discard(index)
    ordered = tuple(sorted(chosen, key=lambda index: fills[index].fill_key_id))
    groups.append(_MatchGroup(indices=ordered, ambiguous=ambiguous))


def _process_buckets(
    fills: Sequence[NormalizedFill],
    buckets: Mapping[object, list[int]],
    unmatched: set[int],
    groups: list[_MatchGroup],
) -> None:
    for key in sorted(buckets, key=str):
        result = _bucket_group(fills, buckets[key], unmatched)
        if result is None:
            continue
        chosen, ambiguous = result
        _accept_group(fills, chosen, ambiguous, unmatched, groups)


def _match_tier1(
    fills: Sequence[NormalizedFill],
    unmatched: set[int],
    groups: list[_MatchGroup],
) -> None:
    buckets: dict[object, list[int]] = {}
    for index in sorted(unmatched, key=lambda item: fills[item].fill_key_id):
        fill = fills[index]
        if fill.session is None or fill.broker_trade_id is None:
            continue
        buckets.setdefault((fill.session, fill.broker_trade_id), []).append(index)
    _process_buckets(fills, buckets, unmatched, groups)


def _match_tier2(
    fills: Sequence[NormalizedFill],
    unmatched: set[int],
    groups: list[_MatchGroup],
) -> None:
    buckets: dict[object, list[int]] = {}
    for index in sorted(unmatched, key=lambda item: fills[item].fill_key_id):
        fill = fills[index]
        if fill.session is None or fill.broker_order_id is None:
            continue
        key = (
            fill.session,
            fill.broker_order_id,
            fill.side,
            fill.quantity,
            fill.price_paise,
            fill.symbol,
        )
        buckets.setdefault(key, []).append(index)
    _process_buckets(fills, buckets, unmatched, groups)


def _isin_compatible(first: NormalizedFill, second: NormalizedFill) -> bool:
    if first.isin is None or second.isin is None:
        return True
    return first.isin == second.isin


def _compatible_indices(
    fills: Sequence[NormalizedFill],
    active: Sequence[int],
    index: int,
) -> list[int]:
    source = fills[index].source_type
    return [
        other
        for other in active
        if other != index
        and fills[other].source_type != source
        and _isin_compatible(fills[index], fills[other])
    ]


def _pair_clean_tier3(
    fills: Sequence[NormalizedFill],
    active: set[int],
    unmatched: set[int],
    groups: list[_MatchGroup],
) -> bool:
    ordered = sorted(active, key=lambda item: fills[item].fill_key_id)
    for index in ordered:
        if index not in active:
            continue
        candidates = _compatible_indices(fills, list(active), index)
        if len(candidates) != 1:
            continue
        other = candidates[0]
        reverse = _compatible_indices(fills, list(active), other)
        if reverse == [index]:
            _accept_group(fills, [index, other], False, unmatched, groups)
            active.discard(index)
            active.discard(other)
            return True
    return False


def _pair_ambiguous_tier3(
    fills: Sequence[NormalizedFill],
    active: set[int],
    unmatched: set[int],
    groups: list[_MatchGroup],
) -> bool:
    ordered = sorted(active, key=lambda item: fills[item].fill_key_id)
    for index in ordered:
        candidates = sorted(
            _compatible_indices(fills, ordered, index),
            key=lambda item: fills[item].fill_key_id,
        )
        if not candidates:
            continue
        other = candidates[0]
        _accept_group(fills, [index, other], True, unmatched, groups)
        active.discard(index)
        active.discard(other)
        return True
    return False


def _match_tier3(
    fills: Sequence[NormalizedFill],
    unmatched: set[int],
    groups: list[_MatchGroup],
) -> None:
    buckets: dict[object, set[int]] = {}
    for index in sorted(unmatched, key=lambda item: fills[item].fill_key_id):
        fill = fills[index]
        if fill.session is None or fill.broker_order_id is not None:
            continue
        key = (fill.session, fill.symbol, fill.side, fill.quantity, fill.price_paise)
        buckets.setdefault(key, set()).add(index)
    for key in sorted(buckets, key=str):
        active = buckets[key]
        while _pair_clean_tier3(fills, active, unmatched, groups):
            pass
        while _pair_ambiguous_tier3(fills, active, unmatched, groups):
            pass


def _compare_numeric_flag(
    flags: set[str],
    values: Sequence[int],
    mismatch_flag: str,
    one_flag: str,
) -> None:
    if len(values) < 2:
        return
    low = min(values)
    high = max(values)
    if low != high:
        flags.add(mismatch_flag)
        if high - low == 1:
            flags.add(one_flag)


def _compare_optional_text_flag(
    flags: set[str],
    values: Sequence[str],
    flag: str,
) -> None:
    if len(values) >= 2 and len(set(values)) > 1:
        flags.add(flag)


def _fee_mismatch_flags(flags: set[str], members: Sequence[NormalizedFill]) -> None:
    fee_members = [
        member
        for member in members
        if member.fee_scope == "PER_FILL" and member.fee_total_paise is not None
    ]
    if len(fee_members) < 2:
        return
    _compare_numeric_flag(
        flags,
        [cast("int", member.fee_total_paise) for member in fee_members],
        "FEE_TOTAL_MISMATCH",
        "FEE_ONE_PAISA_MISMATCH",
    )
    for component_key, prefix in _FEE_COMPONENT_FLAGS.items():
        values = [
            member.fee_components[component_key]
            for member in fee_members
            if member.fee_components is not None
            and member.fee_components_complete
            and component_key in member.fee_components
        ]
        _compare_numeric_flag(
            flags,
            values,
            f"{prefix}_MISMATCH",
            f"{prefix}_ONE_PAISA_MISMATCH",
        )


def _group_mismatch_flags(
    members: Sequence[NormalizedFill], ambiguous: bool
) -> list[str]:
    flags: set[str] = set()
    if ambiguous:
        flags.add("AMBIGUOUS_MATCH")
    _compare_numeric_flag(
        flags,
        [member.price_paise for member in members],
        "PRICE_PAISA_MISMATCH",
        "PRICE_ONE_PAISA_MISMATCH",
    )
    _compare_numeric_flag(
        flags,
        [member.quantity for member in members],
        "QUANTITY_MISMATCH",
        "QUANTITY_ONE_SHARE_MISMATCH",
    )
    _compare_optional_text_flag(
        flags, [member.side for member in members], "SIDE_MISMATCH"
    )
    _compare_optional_text_flag(
        flags, [member.symbol for member in members], "SYMBOL_MISMATCH"
    )
    _compare_optional_text_flag(
        flags,
        [member.session for member in members if member.session is not None],
        "SESSION_MISMATCH",
    )
    _compare_optional_text_flag(
        flags,
        [
            exchange_token
            for exchange_token in (
                tokenize_label(member.exchange) for member in members
            )
            if exchange_token
        ],
        "EXCHANGE_MISMATCH",
    )
    _compare_optional_text_flag(
        flags,
        [
            member.broker_order_id
            for member in members
            if member.broker_order_id is not None
        ],
        "ORDER_ID_MISMATCH",
    )
    _compare_optional_text_flag(
        flags,
        [member.isin for member in members if member.isin is not None],
        "ISIN_MISMATCH",
    )
    _compare_optional_text_flag(
        flags,
        [
            member.settlement_date
            for member in members
            if member.settlement_date is not None
        ],
        "SETTLEMENT_DATE_MISMATCH",
    )
    if (
        len({member.classification for member in members}) > 1
        or len({member.is_external for member in members}) > 1
    ):
        flags.add("CLASSIFICATION_MISMATCH")
    _fee_mismatch_flags(flags, members)
    return sorted(flags)


def _group_fee_info(members: Sequence[NormalizedFill]) -> dict[str, object]:
    fee_members = [
        member
        for member in members
        if member.fee_scope == "PER_FILL" and member.fee_total_paise is not None
    ]
    if not fee_members:
        return {
            "fees_available": False,
            "fee_total_paise": None,
            "fee_components": None,
            "fee_source": None,
            "fee_scope": None,
            "fee_components_complete": False,
        }
    totals = {cast("int", member.fee_total_paise) for member in fee_members}
    components_complete = all(
        member.fee_components_complete and member.fee_components is not None
        for member in fee_members
    )
    components_list = [
        cast("dict[str, int]", member.fee_components) for member in fee_members
    ]
    consistent_components = components_complete and all(
        components == components_list[0] for components in components_list[1:]
    )
    if len(totals) != 1 or not consistent_components:
        return {
            "fees_available": False,
            "fee_total_paise": None,
            "fee_components": None,
            "fee_source": None,
            "fee_scope": None,
            "fee_components_complete": False,
        }
    sources = sorted({member.source_type for member in fee_members})
    return {
        "fees_available": True,
        "fee_total_paise": next(iter(totals)),
        "fee_components": dict(components_list[0]),
        "fee_source": (
            sources[0] if len(sources) == 1 else "MULTIPLE_MATCHING_SOURCES"
        ),
        "fee_scope": "PER_FILL",
        "fee_components_complete": True,
    }


def _member_output(fill: NormalizedFill) -> dict[str, object]:
    return {
        "fill_key_id": fill.fill_key_id,
        "source_type": fill.source_type,
        "source_sha256": fill.source_sha256,
        "session": fill.session,
        "session_unknown": fill.session_unknown,
        "broker_order_id": fill.broker_order_id,
        "broker_trade_id": fill.broker_trade_id,
        "symbol": fill.symbol,
        "isin": fill.isin,
        "exchange": fill.exchange,
        "segment_or_product": fill.segment_or_product,
        "side": fill.side,
        "quantity": fill.quantity,
        "price_paise": fill.price_paise,
        "notional_paise": fill.notional_paise,
        "trade_timestamp_ist": fill.trade_timestamp_ist,
        "precision": fill.precision,
        "settlement_date": fill.settlement_date,
        "classification": fill.classification,
        "is_external": fill.is_external,
        "allocation": None,
        "ownership_confirmation_required": False,
        "fee_scope": fill.fee_scope,
        "fee_total_paise": fill.fee_total_paise,
        "fee_components": (
            dict(fill.fee_components) if fill.fee_components is not None else None
        ),
        "fee_components_complete": fill.fee_components_complete,
        "fees_available": (
            fill.fee_scope == "PER_FILL"
            and fill.fee_total_paise is not None
            and fill.fee_components_complete
        ),
    }


def _group_classification(members: Sequence[NormalizedFill]) -> str:
    if all(member.is_external for member in members):
        return EXTERNAL_CLASSIFICATION
    if all(
        member.classification == EQUITY_CASH_DELIVERY_CLASSIFICATION
        for member in members
    ):
        return EQUITY_CASH_DELIVERY_CLASSIFICATION
    return members[0].classification


def _build_matched_group(
    fills: Sequence[NormalizedFill], group: _MatchGroup
) -> dict[str, object]:
    members = sorted(
        (fills[index] for index in group.indices),
        key=lambda member: member.fill_key_id,
    )
    representative = members[0]
    flags = _group_mismatch_flags(members, group.ambiguous)
    source_types = sorted({member.source_type for member in members})
    fee_info = _group_fee_info(members)
    group_id = (
        "grp-" + canonical_sha256(sorted(member.fill_key_id for member in members))[:16]
    )
    return {
        "group_id": group_id,
        "session": representative.session,
        "symbol": representative.symbol,
        "side": representative.side,
        "quantity": representative.quantity,
        "price_paise": representative.price_paise,
        "notional_paise": representative.notional_paise,
        "is_external": all(member.is_external for member in members),
        "classification": _group_classification(members),
        "allocation": None,
        "ownership_confirmation_required": False,
        "source_types": source_types,
        "ambiguous_multiplicity": group.ambiguous,
        "mismatch_flags": flags,
        "cross_source_verified": (
            len(source_types) >= 2 and not group.ambiguous and not flags
        ),
        **fee_info,
        "members": [_member_output(member) for member in members],
    }


def _build_single_source(fill: NormalizedFill) -> dict[str, object]:
    return {
        **_member_output(fill),
        "present_in_source_types": [fill.source_type],
        "reason": "ABSENT_IN_OTHER_PROVIDED_SOURCES",
    }


def _dedupe_trades_session_fees(
    fills: Sequence[NormalizedFill],
) -> tuple[dict[str, list[NormalizedFill]], set[str]]:
    seen: dict[object, str] = {}
    by_session: dict[str, list[NormalizedFill]] = {}
    conflicts: set[str] = set()
    for fill in fills:
        if fill.source_type != "trades_report" or fill.session is None:
            continue
        if fill.broker_trade_id is not None:
            key: object = (fill.session, fill.broker_trade_id)
        else:
            key = (
                fill.session,
                fill.symbol,
                fill.side,
                fill.quantity,
                fill.price_paise,
                fill.broker_order_id,
            )
        signature = canonical_sha256(
            {
                "fee_total": fill.fee_total_paise,
                "fee_components": fill.fee_components,
                "price": fill.price_paise,
                "quantity": fill.quantity,
                "side": fill.side,
                "symbol": fill.symbol,
            }
        )
        if key in seen:
            if seen[key] != signature:
                conflicts.add(fill.session)
            continue
        seen[key] = signature
        by_session.setdefault(fill.session, []).append(fill)
    return by_session, conflicts


def _session_is_covered(
    session: str,
    trades_ranges: Sequence[tuple[str, str | None, str | None]],
    artifact_sessions: Mapping[str, set[str]],
) -> bool:
    for sha256, from_date, to_date in trades_ranges:
        if from_date is not None and to_date is not None:
            if from_date <= session <= to_date:
                return True
        elif (
            from_date is None
            and to_date is None
            and session in artifact_sessions.get(sha256, set())
        ):
            return True
    return False


def _build_session_fee_totals(
    contract_infos: Sequence[_ContractNoteInfo],
    trades_fills: Sequence[NormalizedFill],
    trades_ranges: Sequence[tuple[str, str | None, str | None]],
    artifact_sessions: Mapping[str, set[str]],
) -> tuple[list[dict[str, object]], list[tuple[str, str]]]:
    by_session_fills, conflict_sessions = _dedupe_trades_session_fees(trades_fills)
    infos_by_session: dict[str, list[_ContractNoteInfo]] = {}
    for info in contract_infos:
        infos_by_session.setdefault(info.statement_session, []).append(info)
    entries: list[dict[str, object]] = []
    flags: list[tuple[str, str]] = []
    for session in sorted(infos_by_session):
        infos = infos_by_session[session]
        revision_conflict = len({info.charges_signature for info in infos}) > 1
        contract_fees_complete = all(info.fees_complete for info in infos)
        contract_total = None if revision_conflict else infos[0].total_fee_paise
        session_fills = by_session_fills.get(session, [])
        covered = _session_is_covered(session, trades_ranges, artifact_sessions)
        overlap_conflict = session in conflict_sessions
        fills_complete = covered and all(
            fill.fee_scope == "PER_FILL"
            and fill.fee_total_paise is not None
            and fill.fee_components_complete
            for fill in session_fills
        )
        if covered:
            trades_sum: int | None = sum(
                cast("int", fill.fee_total_paise) for fill in session_fills
            )
        else:
            trades_sum = None
        compared = (
            not revision_conflict
            and not overlap_conflict
            and contract_fees_complete
            and fills_complete
            and contract_total is not None
            and trades_sum is not None
        )
        difference = (
            contract_total - trades_sum
            if compared and contract_total is not None and trades_sum is not None
            else None
        )
        matched_zero = bool(compared and difference == 0)
        if revision_conflict:
            flags.append(("CONTRACT_NOTE_REVISION_CONFLICT", session))
        if overlap_conflict:
            flags.append(("TRADES_REPORT_OVERLAP_CONFLICT", session))
        if compared and difference not in (None, 0):
            flags.append(("SESSION_FEE_TOTAL_MISMATCH", session))
            if abs(difference) == 1:
                flags.append(("SESSION_FEE_ONE_PAISA_MISMATCH", session))
        if not compared and not revision_conflict and not overlap_conflict:
            flags.append(("INSUFFICIENT_FEE_COMPARISON", session))
        entries.append(
            {
                "session": session,
                "contract_note_count": len(infos),
                "contract_note_total_fee_paise": contract_total,
                "contract_note_fees_complete": contract_fees_complete,
                "contract_note_revision_conflict": revision_conflict,
                "trades_report_fill_count": len(session_fills),
                "trades_report_sum_fee_paise": trades_sum,
                "trades_report_coverage": covered,
                "difference_paise": difference,
                "compared": compared,
                "matched_zero_diff": matched_zero,
                "scope_note": _SESSION_FEE_SCOPE_NOTE,
            }
        )
    return entries, flags


def _linear_quantile(values: Sequence[Fraction], q: Fraction) -> float | None:
    ordered = sorted(values)
    if not ordered:
        return None
    if len(ordered) == 1:
        return round(float(ordered[0]), 6)
    position = Fraction(len(ordered) - 1) * q
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    if lower == upper:
        value = ordered[lower]
    else:
        fraction = position - lower
        value = ordered[lower] + (ordered[upper] - ordered[lower]) * fraction
    return round(float(value), 6)


def _empty_calibration(excluded: int, coverage_note: str) -> dict[str, object]:
    return {
        "status": "INSUFFICIENT_VERIFIED_FEE_SAMPLES",
        "sample_groups": 0,
        "distinct_sessions": 0,
        "min_session": None,
        "max_session": None,
        "excluded_unverified_or_missing_fee_groups": excluded,
        "total_notional_paise": None,
        "total_fee_paise": None,
        "aggregate_fee_bps_on_turnover": None,
        "aggregate_fee_bps_ratio_exact": None,
        "buy_side_fee_bps_on_turnover": None,
        "sell_side_fee_bps_on_turnover": None,
        "per_session_bps_distribution": None,
        "coverage_note": coverage_note,
    }


def _bps_float(fee_paise: int, notional_paise: int) -> float:
    return round(float(Fraction(fee_paise * 10000, notional_paise)), 6)


def _side_bps(groups: Sequence[Mapping[str, object]], side: str) -> float | None:
    selected = [group for group in groups if group["side"] == side]
    if not selected:
        return None
    fee_paise = sum(cast("int", group["fee_total_paise"]) for group in selected)
    notional_paise = sum(cast("int", group["notional_paise"]) for group in selected)
    return _bps_float(fee_paise, notional_paise)


def _calibrate_subset(
    selected: Sequence[Mapping[str, object]],
    *,
    excluded: int,
    coverage_note: str,
) -> dict[str, object]:
    if not selected:
        return _empty_calibration(excluded, coverage_note)
    total_notional = sum(cast("int", group["notional_paise"]) for group in selected)
    total_fee = sum(cast("int", group["fee_total_paise"]) for group in selected)
    aggregate = Fraction(total_fee * 10000, total_notional)
    session_totals: dict[str, list[int]] = {}
    for group in selected:
        session = cast("str | None", group["session"])
        if session is None:
            continue
        bucket = session_totals.setdefault(session, [0, 0])
        bucket[0] += cast("int", group["fee_total_paise"])
        bucket[1] += cast("int", group["notional_paise"])
    session_ratios = {
        session: Fraction(fee * 10000, notional)
        for session, (fee, notional) in session_totals.items()
    }
    values = list(session_ratios.values())
    distribution = {
        "count": len(values),
        "min": _linear_quantile(values, Fraction(0)),
        "p25": _linear_quantile(values, Fraction(1, 4)),
        "p50": _linear_quantile(values, Fraction(1, 2)),
        "p75": _linear_quantile(values, Fraction(3, 4)),
        "max": _linear_quantile(values, Fraction(1)),
    }
    sessions = sorted(session_ratios)
    return {
        "status": "VERIFIED_SAMPLES",
        "sample_groups": len(selected),
        "distinct_sessions": len(session_ratios),
        "min_session": sessions[0] if sessions else None,
        "max_session": sessions[-1] if sessions else None,
        "excluded_unverified_or_missing_fee_groups": excluded,
        "total_notional_paise": total_notional,
        "total_fee_paise": total_fee,
        "aggregate_fee_bps_on_turnover": round(float(aggregate), 6),
        "aggregate_fee_bps_ratio_exact": (
            f"{aggregate.numerator}/{aggregate.denominator}"
        ),
        "buy_side_fee_bps_on_turnover": _side_bps(selected, "BUY"),
        "sell_side_fee_bps_on_turnover": _side_bps(selected, "SELL"),
        "per_session_bps_distribution": distribution,
        "coverage_note": coverage_note,
    }


def _calibration_eligible(group: Mapping[str, object]) -> bool:
    notional = group.get("notional_paise")
    fee_total = group.get("fee_total_paise")
    return (
        bool(group.get("cross_source_verified"))
        and bool(group.get("fees_available"))
        and group.get("fee_scope") == "PER_FILL"
        and bool(group.get("fee_components_complete"))
        and isinstance(notional, int)
        and notional > 0
        and isinstance(fee_total, int)
        and fee_total >= 0
    )


def _cost_model_validation(
    equity_calibration: Mapping[str, object],
) -> dict[str, object]:
    raw_observed = equity_calibration.get("aggregate_fee_bps_on_turnover")
    observed = (
        round(float(cast("float", raw_observed)), 6)
        if isinstance(raw_observed, (int, float)) and not isinstance(raw_observed, bool)
        else None
    )
    return {
        "observed_aggregate_fee_bps_on_turnover": observed,
        "reference_points_bps": {
            "baseline_r4_20_13": _COST_REFERENCE_BPS[0],
            "baseline_r4_34_06": _COST_REFERENCE_BPS[1],
        },
        "delta_vs_20_13_bps": (
            round(observed - _COST_REFERENCE_BPS[0], 6)
            if observed is not None
            else None
        ),
        "delta_vs_34_06_bps": (
            round(observed - _COST_REFERENCE_BPS[1], 6)
            if observed is not None
            else None
        ),
        "modeled_cost_labels_bps": [25, 50],
        "modeled_labels_note": (
            "25/50 labels are delivery-tariff and stress arms, "
            "not guaranteed flat per-side bps"
        ),
        "reference_source": "docs/prd/2026-12-29-astra-review-remediation-prd.md §2.1",
        "research_cost_defaults_changed": False,
        "promotion": "none",
    }


def calibrate_verified_costs(
    matched_groups: Sequence[Mapping[str, object]],
) -> dict[str, Any]:
    """Calibrate verified equity costs and a separate non-equity diagnostic."""
    equity_candidates = [
        group
        for group in matched_groups
        if not bool(group.get("is_external"))
        and group.get("classification") == EQUITY_CASH_DELIVERY_CLASSIFICATION
    ]
    equity_selected = [
        group for group in equity_candidates if _calibration_eligible(group)
    ]
    equity_excluded = len(equity_candidates) - len(equity_selected)
    equity = _calibrate_subset(
        equity_selected,
        excluded=equity_excluded,
        coverage_note=("VERIFIED_EQUITY_GROUPS_ONLY_PER_FILL_COMPLETE_AGREEING_FEES"),
    )
    external_candidates = [
        group for group in matched_groups if bool(group.get("is_external"))
    ]
    external_selected = [
        group for group in external_candidates if _calibration_eligible(group)
    ]
    external_excluded = len(external_candidates) - len(external_selected)
    diagnostic = _calibrate_subset(
        external_selected,
        excluded=external_excluded,
        coverage_note="EXTERNAL_GROUPS_WITH_VERIFIED_COMPLETE_PER_FILL_FEES",
    )
    diagnostic["scope_note"] = (
        "NON_EQUITY_DIAGNOSTIC_NEVER_MIXED_INTO_EQUITY_CALIBRATION"
    )
    return {
        "equity_cost_calibration": equity,
        "non_equity_cost_diagnostic": diagnostic,
        "cost_model_validation": _cost_model_validation(equity),
    }


def _enforce_allocation_invariants(
    matched_groups: Sequence[Mapping[str, object]],
    single_source_groups: Sequence[Mapping[str, object]],
) -> None:
    for record in matched_groups:
        if record.get("allocation") is not None:
            raise RuntimeError("allocation invariant violated")
        if record.get("ownership_confirmation_required") is not False:
            raise RuntimeError("allocation invariant violated")
        members = record.get("members")
        if not isinstance(members, list):
            raise RuntimeError("allocation invariant violated")
        for raw_member in cast("list[object]", members):
            if not isinstance(raw_member, Mapping):
                raise RuntimeError("allocation invariant violated")
            _enforce_record_invariant(cast("Mapping[str, object]", raw_member))
    for record in single_source_groups:
        _enforce_record_invariant(record)


def _enforce_record_invariant(record: Mapping[str, object]) -> None:
    if record.get("allocation") is not None:
        raise RuntimeError("allocation invariant violated")
    external = record.get("classification") == EXTERNAL_CLASSIFICATION or bool(
        record.get("is_external")
    )
    if external:
        if record.get("allocation") is not None:
            raise RuntimeError("allocation invariant violated")
        if record.get("ownership_confirmation_required") is not False:
            raise RuntimeError("allocation invariant violated")


def _collect_pending_artifacts(
    *,
    trades_reports: Sequence[Mapping[str, object]],
    ledger_reports: Sequence[Mapping[str, object]],
    contract_note_reports: Sequence[Mapping[str, object]],
    smartapi_trade_documents: Sequence[Mapping[str, object]],
) -> tuple[list[_PendingArtifact], int]:
    pending: list[_PendingArtifact] = []
    for raw_doc in trades_reports:
        doc = _require_mapping(raw_doc, "trades report is invalid")
        sha256, source_format, _from_date, _to_date, _rows = _extract_trades_identity(
            doc
        )
        pending.append(_PendingArtifact("trades_report", sha256, source_format, doc))
    for raw_doc in ledger_reports:
        doc = _require_mapping(raw_doc, "ledger report is invalid")
        sha256, source_format = _validate_ledger_report_document(doc)
        pending.append(_PendingArtifact("ledger_report", sha256, source_format, doc))
    for doc in contract_note_reports:
        validated = validate_contract_note_report(doc)
        pending.append(
            _PendingArtifact(
                "contract_note",
                cast("str", validated["source_sha256"]),
                "pdf",
                validated,
            )
        )
    for doc in smartapi_trade_documents:
        mapping = _require_mapping(doc, "smartapi document is invalid")
        try:
            digest = canonical_sha256(dict(mapping))
        except (TypeError, ValueError) as exc:
            raise PortfolioError(
                "MALFORMED_RESPONSE", "smartapi document is invalid"
            ) from exc
        pending.append(_PendingArtifact("smartapi", digest, "json", mapping))
    unique: dict[tuple[str, str], _PendingArtifact] = {}
    duplicates = 0
    for artifact in pending:
        key = (artifact.source_type, artifact.source_sha256)
        if key in unique:
            duplicates += 1
            continue
        unique[key] = artifact
    ordered = sorted(
        unique.values(), key=lambda item: (item.source_type, item.source_sha256)
    )
    return ordered, duplicates


def _normalize_artifacts(
    artifacts: Sequence[_PendingArtifact],
) -> tuple[
    list[NormalizedFill],
    int,
    list[_ContractNoteInfo],
    list[tuple[str, str | None, str | None]],
    dict[str, set[str]],
]:
    all_fills: list[NormalizedFill] = []
    collapsed_total = 0
    contract_infos: list[_ContractNoteInfo] = []
    trades_ranges: list[tuple[str, str | None, str | None]] = []
    artifact_sessions: dict[str, set[str]] = {}
    for artifact_index, artifact in enumerate(artifacts):
        if artifact.source_type == "trades_report":
            raw_fills, from_date, to_date, _fmt = _normalize_trades_report(artifact.doc)
            trades_ranges.append((artifact.source_sha256, from_date, to_date))
        elif artifact.source_type == "contract_note":
            raw_fills, info = _normalize_contract_note(artifact.doc)
            contract_infos.append(info)
        elif artifact.source_type == "smartapi":
            rows = _extract_smartapi_rows(artifact.doc)
            raw_fills = [
                _normalize_smartapi_row(row, artifact.source_sha256) for row in rows
            ]
        else:
            continue
        deduped, collapsed = _finalize_artifact_fills(
            raw_fills, artifact_index=artifact_index
        )
        collapsed_total += collapsed
        all_fills.extend(deduped)
        if artifact.source_type == "trades_report":
            artifact_sessions[artifact.source_sha256] = {
                fill.session for fill in deduped if fill.session is not None
            }
    return all_fills, collapsed_total, contract_infos, trades_ranges, artifact_sessions


def _match_fills(
    fills: Sequence[NormalizedFill],
) -> tuple[list[_MatchGroup], list[int]]:
    unmatched = set(range(len(fills)))
    groups: list[_MatchGroup] = []
    _match_tier1(fills, unmatched, groups)
    _match_tier2(fills, unmatched, groups)
    _match_tier3(fills, unmatched, groups)
    singles = sorted(unmatched, key=lambda index: fills[index].fill_key_id)
    return groups, singles


def _mismatch_records(
    matched_groups: Sequence[Mapping[str, object]],
    session_flags: Sequence[tuple[str, str]],
) -> tuple[list[dict[str, str]], dict[str, int]]:
    records: list[dict[str, str]] = []
    counts: dict[str, int] = {}
    for group in matched_groups:
        group_id = cast("str", group["group_id"])
        flags = cast("list[str]", group["mismatch_flags"])
        for flag in flags:
            records.append({"code": flag, "group_id": group_id})
            counts[flag] = counts.get(flag, 0) + 1
    for code, session in session_flags:
        records.append({"code": code, "session": session})
        counts[code] = counts.get(code, 0) + 1
    records.sort(
        key=lambda record: (
            record["code"],
            record.get("group_id", ""),
            record.get("session", ""),
        )
    )
    return records, counts


def reconcile_statement_sources(
    *,
    trades_reports: Sequence[Mapping[str, object]] = (),
    ledger_reports: Sequence[Mapping[str, object]] = (),
    contract_note_reports: Sequence[Mapping[str, object]] = (),
    smartapi_trade_documents: Sequence[Mapping[str, object]] = (),
    account_label: str | None = None,
    contract_note_ingestion_documents: Sequence[Mapping[str, object]] = (),
) -> dict[str, Any]:
    """Reconcile provided statement/SmartAPI documents offline."""
    validated_label = (
        validate_account_label(account_label) if account_label is not None else None
    )
    combined_contract_note_reports = _combine_contract_note_reports(
        contract_note_reports, contract_note_ingestion_documents
    )
    artifacts, duplicate_inputs = _collect_pending_artifacts(
        trades_reports=trades_reports,
        ledger_reports=ledger_reports,
        contract_note_reports=combined_contract_note_reports,
        smartapi_trade_documents=smartapi_trade_documents,
    )
    (
        all_fills,
        collapsed_total,
        contract_infos,
        trades_ranges,
        artifact_sessions,
    ) = _normalize_artifacts(artifacts)
    raw_groups, singles = _match_fills(all_fills)
    matched_groups = [_build_matched_group(all_fills, group) for group in raw_groups]
    matched_groups.sort(
        key=lambda group: (
            cast("str | None", group["session"]) or "",
            cast("str", group["group_id"]),
        )
    )
    single_source_groups = [_build_single_source(all_fills[index]) for index in singles]
    single_source_groups.sort(key=lambda group: cast("str", group["fill_key_id"]))
    session_fee_totals, session_flags = _build_session_fee_totals(
        contract_infos, all_fills, trades_ranges, artifact_sessions
    )
    mismatches, mismatch_summary = _mismatch_records(matched_groups, session_flags)
    if single_source_groups:
        mismatch_summary["UNMATCHED_FILL"] = len(single_source_groups)
        mismatch_summary = {
            key: mismatch_summary[key] for key in sorted(mismatch_summary)
        }
    source_digests = [
        {"source_type": artifact.source_type, "source_sha256": artifact.source_sha256}
        for artifact in artifacts
    ]
    source_types_present = {artifact.source_type for artifact in artifacts}
    fill_source_types = source_types_present & _FILL_SOURCE_TYPES
    non_equity_external_count = sum(1 for fill in all_fills if fill.is_external)
    counts: dict[str, int] = {
        "input_artifacts": len(artifacts),
        "duplicate_input_artifacts_ignored": duplicate_inputs,
        "duplicate_identical_rows_collapsed": collapsed_total,
        "total_input_fills": len(all_fills),
        "matched_groups": len(matched_groups),
        "cross_source_verified_groups": sum(
            1 for group in matched_groups if group["cross_source_verified"] is True
        ),
        "matched_group_fill_count": sum(
            len(cast("list[object]", group["members"])) for group in matched_groups
        ),
        "single_source_groups": len(single_source_groups),
        "non_equity_external_fills": non_equity_external_count,
    }
    has_group_problem = any(
        bool(group["mismatch_flags"]) or group["cross_source_verified"] is not True
        for group in matched_groups
    )
    insufficient = len(fill_source_types) < 2 or len(all_fills) == 0
    if insufficient:
        status = "INSUFFICIENT_SOURCES"
    elif (
        has_group_problem
        or bool(single_source_groups)
        or bool(mismatches)
        or bool(session_flags)
    ):
        status = "MISMATCH_FOUND"
    else:
        status = "RECONCILED"
    calibration = calibrate_verified_costs(matched_groups)
    _enforce_allocation_invariants(matched_groups, single_source_groups)
    return {
        "schema": RECONCILIATION_REPORT_SCHEMA,
        "status": status,
        "requires_human_confirmation": True,
        "ledger_mutated": False,
        "auto_ledger_write_supported": False,
        "equity_allocation_assigned": False,
        "account_label": validated_label,
        "source_digests": source_digests,
        "duplicate_input_artifacts_ignored": duplicate_inputs,
        "counts": counts,
        "non_equity_external_count": non_equity_external_count,
        "matched_groups": matched_groups,
        "single_source_groups": single_source_groups,
        "session_fee_totals": session_fee_totals,
        "mismatches": mismatches,
        "mismatch_summary": mismatch_summary,
        **calibration,
    }


def run_statement_reconciliation(
    *,
    trades_report_paths: Sequence[Path] = (),
    ledger_report_paths: Sequence[Path] = (),
    contract_note_report_paths: Sequence[Path] = (),
    smartapi_trades_json_paths: Sequence[Path] = (),
    account_label: str | None = None,
    contract_note_ingestion_paths: Sequence[Path] = (),
) -> dict[str, Any]:
    """Read JSON report files and run offline statement reconciliation."""
    trades_reports = [read_json_object(path) for path in trades_report_paths]
    ledger_reports = [read_json_object(path) for path in ledger_report_paths]
    contract_note_reports = [
        read_json_object(path) for path in contract_note_report_paths
    ]
    contract_note_ingestion_documents = [
        read_json_object(path) for path in contract_note_ingestion_paths
    ]
    smartapi_documents = [read_json_object(path) for path in smartapi_trades_json_paths]
    return reconcile_statement_sources(
        trades_reports=trades_reports,
        ledger_reports=ledger_reports,
        contract_note_reports=contract_note_reports,
        smartapi_trade_documents=smartapi_documents,
        account_label=account_label,
        contract_note_ingestion_documents=contract_note_ingestion_documents,
    )


def write_reconciliation_report(report: Mapping[str, object], output_dir: Path) -> Path:
    """Write one immutable content-addressed private reconciliation report."""
    digest = canonical_sha256(dict(report))[:16]
    filename = f"reconciliation-{digest}.json"
    path, _created = write_immutable_receipt(report, output_dir, filename)
    return path


def _build_parser() -> argparse.ArgumentParser:
    parser = StatementArgumentParser(
        prog="statement-reconciliation",
        description="Offline cross-source broker statement reconciliation.",
    )
    parser.add_argument("--trades-report", action="append", type=Path, default=[])
    parser.add_argument("--ledger-report", action="append", type=Path, default=[])
    parser.add_argument(
        "--contract-note-report", action="append", type=Path, default=[]
    )
    parser.add_argument(
        "--contract-note-ingestion", action="append", type=Path, default=[]
    )
    parser.add_argument(
        "--smartapi-trades-json", action="append", type=Path, default=[]
    )
    parser.add_argument("--output-dir", type=Path, default=None)
    parser.add_argument("--account-label", default=None)
    return parser


def _run(args: argparse.Namespace) -> int:
    report = run_statement_reconciliation(
        trades_report_paths=args.trades_report,
        ledger_report_paths=args.ledger_report,
        contract_note_report_paths=args.contract_note_report,
        smartapi_trades_json_paths=args.smartapi_trades_json,
        account_label=args.account_label,
        contract_note_ingestion_paths=args.contract_note_ingestion,
    )
    if args.output_dir is not None:
        write_reconciliation_report(report, args.output_dir)
        return 0
    sys.stdout.write(canonical_json(report))
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    def action() -> int:
        return _run(_build_parser().parse_args(argv))

    return execute_cli(action)


__all__ = [
    "CONTRACT_NOTE_INGESTION_SCHEMA",
    "CONTRACT_NOTE_REPORT_SCHEMA",
    "NormalizedFill",
    "RECONCILIATION_REPORT_SCHEMA",
    "calibrate_verified_costs",
    "extract_contract_notes_from_ingestion",
    "main",
    "reconcile_statement_sources",
    "run_statement_reconciliation",
    "validate_contract_note_report",
    "write_reconciliation_report",
]


if __name__ == "__main__":
    raise SystemExit(main())
