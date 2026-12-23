"""Phase 1.2 statement and dated getRMS funds-evidence intake tests (synthetic only)."""

from __future__ import annotations

import csv
import io
import json
import os
import subprocess
import sys
from dataclasses import replace
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "research" / "rotation_challenger"))

import rotation4_readiness as readiness  # noqa: E402

from swing_trading_ai_assistant.portfolio.accounts import (  # noqa: E402
    add_account,
    identity_matches,
)
from swing_trading_ai_assistant.portfolio.angel_one import (  # noqa: E402
    RMS_FIELD_NAMES,
    parse_rms_funds_evidence,
)
from swing_trading_ai_assistant.portfolio.errors import PortfolioError  # noqa: E402

IST = ZoneInfo("Asia/Kolkata")
OBS = datetime(2026, 12, 18, 16, 0, tzinfo=IST)
CAPTURE_TIME = "2026-12-18T15:50:00+05:30"
ACCOUNT = "synthetic-account"
CLIENT_CODE = "SYNTH01"
BASE_PAISE = 100_000_000
EXPECTED_STATEMENT_KEYS = (
    "schema",
    "account_id",
    "client_code",
    "statement_reference",
    "statement_date",
    "amount_unit",
    "withdrawable",
    "unsettled_credit",
    "blocked",
    "reservation",
    "borrowed",
    "component_inclusion",
    "payout_status",
    "payout_resolved",
    "payout_reference",
)
NON_RMS = ("unsettled_credit", "blocked", "reservation", "borrowed")


def _inr(paise: int) -> str:
    assert paise >= 0
    return f"{paise // 100}.{paise % 100:02d}"


def _valid_isin(index: int) -> str:
    for check in "0123456789":
        code = f"INE{index:04X}A010{check}"
        if readiness.valid_isin(code):
            return code
    raise AssertionError("no valid synthetic ISIN")


def _rms_data(**overrides):
    data = dict.fromkeys(RMS_FIELD_NAMES, "0")
    data["availablecash"] = _inr(BASE_PAISE)
    data["net"] = _inr(BASE_PAISE)
    data.update(overrides)
    return data


def _statement_doc(**overrides):
    doc = {
        "schema": "rotation4-funds-statement@v1",
        "account_id": ACCOUNT,
        "client_code": CLIENT_CODE,
        "statement_reference": "synthetic-stmt-2026-12-18",
        "statement_date": "2026-12-18",
        "amount_unit": "INR",
        "withdrawable": _inr(BASE_PAISE),
        "unsettled_credit": "0.00",
        "blocked": "0.00",
        "reservation": "0.00",
        "borrowed": "0.00",
        "component_inclusion": {},
        "payout_status": "NONE",
        "payout_resolved": False,
        "payout_reference": None,
    }
    doc.update(overrides)
    return doc


def _capture_doc(rms=None, **overrides):
    doc = {
        "schema": "rotation4-rms-capture@v1",
        "account_id": ACCOUNT,
        "client_code": CLIENT_CODE,
        "retrieved_at": CAPTURE_TIME,
        "response": {
            "status": True,
            "message": "SUCCESS",
            "errorcode": "",
            "data": _rms_data() if rms is None else rms,
        },
    }
    doc.update(overrides)
    return doc


def _statement_csv_row(doc):
    row = {}
    for key in EXPECTED_STATEMENT_KEYS:
        value = doc[key]
        if key == "component_inclusion" and isinstance(value, dict):
            row[key] = ";".join(f"{k}={v}" for k, v in sorted(value.items()))
        elif key == "payout_resolved" and isinstance(value, bool):
            row[key] = "true" if value else "false"
        elif value is None:
            row[key] = ""
        else:
            row[key] = str(value)
    return [row[key] for key in EXPECTED_STATEMENT_KEYS]


def _write_private(tmp_path, name, text: str) -> Path:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    os.chmod(path, 0o600)
    return path


def _write_statement(
    tmp_path, doc=None, *, name="statement.json", fmt="json", header=None
):
    document = _statement_doc() if doc is None else doc
    if fmt == "json":
        text = json.dumps(document)
    else:
        buffer = io.StringIO(newline="")
        writer = csv.writer(buffer, lineterminator="\n")
        writer.writerow(EXPECTED_STATEMENT_KEYS if header is None else header)
        if document is not None:
            writer.writerow(_statement_csv_row(document))
        text = buffer.getvalue()
    return _write_private(tmp_path, name, text)


def _write_capture(tmp_path, doc=None, *, name="capture.json", raw_text=None):
    text = (
        json.dumps(_capture_doc() if doc is None else doc)
        if raw_text is None
        else raw_text
    )
    return _write_private(tmp_path, name, text)


def _write_pair(tmp_path, doc=None, rms=None, *, fmt="json", prefix="p"):
    statement = _write_statement(
        tmp_path,
        _statement_doc() if doc is None else doc,
        name=f"{prefix}-statement.{fmt}",
        fmt=fmt,
    )
    capture_doc = _capture_doc(rms) if rms is not None else _capture_doc()
    capture = _write_capture(tmp_path, capture_doc, name=f"{prefix}-capture.json")
    return statement, capture


def _snapshot(
    *,
    available=BASE_PAISE,
    net=None,
    rms_overrides=None,
    observed=OBS,
    account_id=ACCOUNT,
    holdings=None,
):
    net_value = available if net is None else net
    fields = dict.fromkeys(RMS_FIELD_NAMES, ("PRESENT", 0))
    fields["availablecash"] = (
        ("PRESENT", available) if available is not None else ("MISSING", None)
    )
    fields["net"] = (
        ("PRESENT", net_value) if net_value is not None else ("MISSING", None)
    )
    for field, value in (rms_overrides or {}).items():
        fields[field] = value if isinstance(value, tuple) else ("PRESENT", value)
    payout_entry = fields["utilisedpayout"]
    payout_value = (
        payout_entry[1]
        if payout_entry[0] == "PRESENT" and isinstance(payout_entry[1], int)
        else None
    )
    collateral_entry = fields["collateral"]
    collateral_value = (
        collateral_entry[1]
        if collateral_entry[0] == "PRESENT"
        and isinstance(collateral_entry[1], int)
        and collateral_entry[1] >= 0
        else 0
    )
    funds = readiness.FundsSnapshot(
        provider_status="OK",
        available_paise=available,
        net_paise=net_value,
        utilised_payout_paise=payout_value,
        payout_status="NONE" if payout_value in (0, None) else "UNKNOWN",
        semantics=None,
        collateral_paise=collateral_value,
        observed_at=observed.isoformat(),
        rms_fields=fields,
    )
    empty = readiness.SectionRead(status="CONFIRMED_EMPTY")
    hold_section = (
        readiness.SectionRead(status="CONFIRMED_EMPTY")
        if holdings is None
        else readiness.SectionRead(status="OK", rows=tuple(holdings))
    )
    return readiness.BrokerSnapshot(
        account_id=account_id,
        observed_at=observed,
        funds=funds,
        holdings=hold_section,
        positions=empty,
        orders=empty,
        trades=empty,
        gtts=empty,
    )


def _bind(stmt, capture, **kwargs):
    params = {
        "observation_time": OBS,
        "expected_account_id": ACCOUNT,
        "client_code_verifier": lambda _aid, cc: cc == CLIENT_CODE,
    }
    params.update(kwargs)
    return readiness.bind_funds_statement_sources(stmt, capture, **params)


def _cash_for(stmt, capture, snapshot=None, **kwargs):
    resolution, info = _bind(stmt, capture, **kwargs)
    snap = snapshot if snapshot is not None else _snapshot()
    applied = readiness._apply_funds_evidence(snap, resolution)
    return readiness.verify_delivery_cash(applied.funds), info, resolution, applied


def _assert_cash_blocked(cash, code_fragment=None):
    assert cash["status"] == "BLOCKED"
    assert cash["usable_paise"] is None
    if code_fragment is not None:
        assert any(code_fragment in b for b in cash["blockers"]), (
            code_fragment,
            cash["blockers"],
        )


def _live_reader_for(base, calls=None, on_call=None):
    def reader(_root, obs, _expected):
        moment = obs or base.observed_at
        count = len(calls) if calls is not None else 0
        if calls is not None:
            calls.append(count + 1)
        if on_call is not None:
            on_call(count + 1)
        return replace(
            base,
            observed_at=moment,
            funds=replace(base.funds, observed_at=moment.isoformat()),
        )

    return reader


# ---------------------------------------------------------------------------
# Shared RMS parser and loader refactoring
# ---------------------------------------------------------------------------


def test_parse_rms_funds_evidence_matches_live_adapter():
    data = _rms_data(
        availablecash="1200.50",
        net="1300.25",
        collateral="250.10",
        availablelimitmargin="-5.25",
        utilisedpayout="0",
        m2mrealized="bad-value",
    )
    del data["m2munrealized"]
    data["utilisedspan"] = None
    data["utilisedturnover"] = "   "
    parsed = parse_rms_funds_evidence(data)
    assert parsed.available == Decimal("1200.50")
    assert parsed.net == Decimal("1300.25")
    assert parsed.ceiling == Decimal("1200.50")
    assert parsed.collateral == Decimal("250.10")
    assert parsed.available_limit_margin == Decimal("-5.25")
    assert parsed.field_state("availablecash") == "PRESENT"
    assert parsed.field_state("m2munrealized") == "MISSING"
    assert parsed.field_state("utilisedspan") == "NULL"
    assert parsed.field_state("utilisedturnover") == "BLANK"
    assert parsed.field_state("m2mrealized") == "INVALID"
    assert tuple(name for name, _ in parsed.field_states) == tuple(RMS_FIELD_NAMES)


@pytest.mark.parametrize("bad", [None, [], "data"])
def test_parse_rms_funds_evidence_rejects_non_mapping(bad):
    with pytest.raises(PortfolioError):
        parse_rms_funds_evidence(bad)


@pytest.mark.parametrize(
    "schema", ["rotation4-funds-evidence@v1", "rotation4-funds-evidence@v2"]
)
def test_parse_funds_evidence_document_matches_file_loader(tmp_path, schema):
    if schema.endswith("@v1"):
        doc = {
            "schema": schema,
            "account_id": ACCOUNT,
            "statement_reference": "legacy-ref",
            "statement_date": "2026-12-18",
            "funds_semantics": dict.fromkeys(readiness._SEMANTICS_KEYS, False),
            "payout_status": "NONE",
            "payout_resolved": False,
            "payout_reference": None,
            "components_paise": dict.fromkeys(readiness._FUNDS_COMPONENT_KEYS, 0),
        }
    else:
        doc = {
            "schema": schema,
            "account_id": ACCOUNT,
            "statement_reference": "v2-ref",
            "statement_date": "2026-12-18",
            "withdrawable_paise": BASE_PAISE,
            "components_paise": {
                "unsettled_credit_paise": 0,
                "blocked_paise": 0,
                "reservation_paise": 0,
                "borrowed_paise": 0,
            },
            "component_inclusion": {},
            "rms_component_amounts_paise": {},
            "payout_status": "NONE",
            "payout_resolved": False,
            "payout_reference": None,
        }
    path = _write_private(tmp_path, "doc.json", json.dumps(doc))
    via_file = readiness._load_funds_evidence(path)
    via_mem = readiness._parse_funds_evidence_document(doc, via_file["digest"])
    assert via_mem == via_file


# ---------------------------------------------------------------------------
# Schema, CSV/JSON structure, safe file handling
# ---------------------------------------------------------------------------


def test_statement_schema_and_key_constants():
    assert tuple(readiness._STATEMENT_EXTRACT_KEYS) == EXPECTED_STATEMENT_KEYS
    assert len(EXPECTED_STATEMENT_KEYS) == 15
    assert readiness._STATEMENT_EXTRACT_SCHEMA == "rotation4-funds-statement@v1"
    assert readiness._RMS_CAPTURE_SCHEMA == "rotation4-rms-capture@v1"


def test_valid_json_and_csv_bind_and_preserve_v2_compatibility(tmp_path):
    doc = _statement_doc(
        amount_unit="INR",
        withdrawable="1000500.50",
        unsettled_credit="123.45",
        component_inclusion={"unsettled_credit": "HEADLINE", "collateral": "BOTH"},
    )
    rms = _rms_data(collateral="500.25")
    stmt_json, cap_json = _write_pair(tmp_path, doc, rms, fmt="json")
    stmt_csv = _write_statement(tmp_path, doc, name="statement.csv", fmt="csv")
    resolution, info = _bind(stmt_json, cap_json)
    assert info["status"] == "BOUND"
    assert resolution["withdrawable_paise"] == 100_050_050
    assert resolution["components_paise"] == {
        "unsettled_credit_paise": 12_345,
        "blocked_paise": 0,
        "reservation_paise": 0,
        "borrowed_paise": 0,
    }
    assert resolution["component_inclusion"] == {
        "unsettled_credit": "HEADLINE",
        "collateral": "BOTH",
    }
    assert resolution["rms_component_amounts_paise"] == {"collateral": 50_025}

    res_csv, info_csv = _bind(stmt_csv, cap_json)
    assert info_csv["status"] == "BOUND"
    assert res_csv["withdrawable_paise"] == resolution["withdrawable_paise"]
    assert res_csv["components_paise"] == resolution["components_paise"]
    assert res_csv["component_inclusion"] == resolution["component_inclusion"]
    assert (
        res_csv["rms_component_amounts_paise"]
        == resolution["rms_component_amounts_paise"]
    )
    assert res_csv["digest"] != resolution["digest"]

    v2_doc = {
        key: (
            resolution[key].isoformat() if key == "statement_date" else resolution[key]
        )
        for key in readiness._V2_EVIDENCE_KEYS
    }
    v2_path = _write_private(tmp_path, "generated-v2.json", json.dumps(v2_doc))
    reloaded = readiness._load_funds_evidence(v2_path)
    assert reloaded["withdrawable_paise"] == resolution["withdrawable_paise"]
    assert reloaded["components_paise"] == resolution["components_paise"]
    assert reloaded["component_inclusion"] == resolution["component_inclusion"]


def test_paise_unit_string_and_integer_amounts(tmp_path):
    doc = _statement_doc(
        amount_unit="PAISE",
        withdrawable="100000005",
        unsettled_credit=25,
        blocked="0",
        reservation=0,
        borrowed=None,
    )
    stmt, cap = _write_pair(tmp_path, doc)
    _assert_cash_blocked(_cash_for(stmt, cap)[0], "BORROWED_MISSING")

    doc["borrowed"] = "0"
    doc["withdrawable"] = 100_000_005
    doc["component_inclusion"] = {"unsettled_credit": "NEITHER"}
    stmt2, cap2 = _write_pair(tmp_path, doc, prefix="q")
    cash2, _, _, _ = _cash_for(stmt2, cap2)
    assert cash2["status"] == "VERIFIED"
    assert cash2["withdrawable_paise"] == 100_000_005


@pytest.mark.parametrize(
    "bad_amount",
    [
        "-1",
        "-0",
        "-0.00",
        "+10",
        "1,000",
        "1e2",
        " 10",
        "10 ",
        "01",
        "01.00",
        "1.",
        ".5",
        "1.234",
        "1000000000000001",
        "10.00.1",
        "abc",
        True,
        False,
        [],
        {},
        1.25,
        10,
    ],
)
def test_inr_rejects_malformed_and_non_string_json_amounts(tmp_path, bad_amount):
    stmt, cap = _write_pair(tmp_path, _statement_doc(borrowed=bad_amount))
    _assert_cash_blocked(_cash_for(stmt, cap)[0], "BORROWED_INVALID")


def test_inr_bounds_and_small_amounts(tmp_path):
    stmt, cap = _write_pair(tmp_path, _statement_doc(borrowed="100000000000000.01"))
    _assert_cash_blocked(_cash_for(stmt, cap)[0], "BORROWED_INVALID")
    stmt2, cap2 = _write_pair(
        tmp_path,
        _statement_doc(borrowed="0.01", component_inclusion={"borrowed": "BOTH"}),
        prefix="small",
    )
    cash2, _, _, _ = _cash_for(stmt2, cap2)
    assert cash2["status"] == "VERIFIED"
    assert cash2["components_paise"]["borrowed"] == 1
    assert cash2["usable_paise"] == BASE_PAISE - 1


def test_blank_vs_zero_for_all_non_rms_amounts_and_withdrawable(tmp_path):
    for field in (*NON_RMS, "withdrawable"):
        for blank in ("", None):
            stmt, cap = _write_pair(
                tmp_path, _statement_doc(**{field: blank}), prefix=f"{field}-{blank}"
            )
            cash, _, _, _ = _cash_for(stmt, cap)
            assert cash["usable_paise"] is None
            assert "FUNDS_EVIDENCE_STATEMENT_" in " ".join(cash["blockers"])


@pytest.mark.parametrize("unit", ["", None, "rupees", "inr", "PAISA", 1, True])
def test_invalid_amount_unit_never_guesses(tmp_path, unit):
    stmt, cap = _write_pair(tmp_path, _statement_doc(amount_unit=unit))
    cash, _, resolution, _ = _cash_for(stmt, cap)
    _assert_cash_blocked(cash, "FUNDS_EVIDENCE_STATEMENT_AMOUNT_UNIT_INVALID")
    assert resolution["evidence_errors"]


@pytest.mark.parametrize(
    ("field", "value", "fragment"),
    [
        ("account_id", "", "ACCOUNT"),
        ("account_id", "Bad Account", "ACCOUNT"),
        ("account_id", "other-account", "ACCOUNT"),
        ("client_code", "  ", "CLIENT_CODE"),
        ("client_code", "code\nx", "CLIENT_CODE"),
        ("statement_reference", "", "STATEMENT_REFERENCE"),
        ("statement_reference", " untrimmed", "STATEMENT_REFERENCE"),
        ("statement_reference", "x" * 201, "STATEMENT_REFERENCE"),
        ("statement_date", "20261218", "STATEMENT_DATE"),
        ("statement_date", "2026-02-30", "STATEMENT_DATE"),
        ("statement_date", "2026-12-18T00:00:00", "STATEMENT_DATE"),
        ("statement_date", "", "STATEMENT_DATE"),
        ("payout_status", "", "PAYOUT_STATUS"),
        ("payout_status", None, "PAYOUT_STATUS"),
        ("payout_status", "UNKNOWN", "PAYOUT_STATUS"),
        ("payout_resolved", "false", "PAYOUT_RESOLVED"),
        ("payout_resolved", 0, "PAYOUT_RESOLVED"),
        ("payout_reference", " ref ", "PAYOUT_REFERENCE"),
        ("payout_reference", 123, "PAYOUT_REFERENCE"),
    ],
)
def test_statement_field_value_errors_fail_closed(tmp_path, field, value, fragment):
    stmt, cap = _write_pair(tmp_path, _statement_doc(**{field: value}))
    _assert_cash_blocked(_cash_for(stmt, cap)[0], fragment)


def test_json_unknown_or_missing_keys_and_wrong_schema_rejected(tmp_path):
    with pytest.raises(readiness.ReadinessError, match="FUNDS_STATEMENT_KEYS_INVALID"):
        readiness._load_funds_statement_extract(
            _write_statement(tmp_path, _statement_doc(extra_key=1), name="extra.json")
        )
    missing = _statement_doc()
    del missing["borrowed"]
    with pytest.raises(readiness.ReadinessError, match="FUNDS_STATEMENT_KEYS_INVALID"):
        readiness._load_funds_statement_extract(
            _write_statement(tmp_path, missing, name="missing.json")
        )
    with pytest.raises(readiness.ReadinessError, match="FUNDS_STATEMENT_KEYS_INVALID"):
        readiness._load_funds_statement_extract(
            _write_statement(
                tmp_path,
                _statement_doc(schema="rotation4-funds-statement@v2"),
                name="schema.json",
            )
        )


def test_duplicate_json_keys_rejected_in_statement_and_capture(tmp_path):
    raw_stmt = json.dumps(_statement_doc()).replace(
        '"blocked": "0.00"', '"blocked": "0.00", "blocked": "9.00"'
    )
    with pytest.raises(readiness.ReadinessError, match="DUPLICATE_KEY"):
        readiness._load_funds_statement_extract(
            _write_private(tmp_path, "dup-stmt.json", raw_stmt)
        )

    raw_inc = json.dumps(_statement_doc(component_inclusion={})).replace(
        '"component_inclusion": {}',
        '"component_inclusion": {"borrowed": "BOTH", "borrowed": "NEITHER"}',
    )
    with pytest.raises(readiness.ReadinessError, match="DUPLICATE_KEY"):
        readiness._load_funds_statement_extract(
            _write_private(tmp_path, "dup-inc.json", raw_inc)
        )

    cap_raw = json.dumps(_capture_doc()).replace(
        '"availablecash":', '"availablecash":"999","availablecash":', 1
    )
    with pytest.raises(readiness.ReadinessError, match="DUPLICATE_KEY"):
        readiness._load_rms_capture(_write_private(tmp_path, "dup-cap.json", cap_raw))


@pytest.mark.parametrize("raw", ["[1, 2]", "not json", '"text"', "", "   "])
def test_invalid_json_documents_rejected(tmp_path, raw):
    path = _write_private(tmp_path, "bad.json", raw)
    with pytest.raises(readiness.ReadinessError):
        readiness._load_funds_statement_extract(path)


def test_csv_valid_format_and_reordered_headers(tmp_path):
    doc = _statement_doc(
        component_inclusion="collateral=BOTH;unsettled_credit=HEADLINE"
    )
    stmt = _write_statement(tmp_path, doc, fmt="csv")
    loaded = readiness._load_funds_statement_extract(stmt)
    assert loaded["component_inclusion"] == {
        "collateral": "BOTH",
        "unsettled_credit": "HEADLINE",
    }

    swapped = list(EXPECTED_STATEMENT_KEYS)
    swapped[0], swapped[1] = swapped[1], swapped[0]
    with pytest.raises(readiness.ReadinessError, match="FUNDS_STATEMENT_CSV_INVALID"):
        readiness._load_funds_statement_extract(
            _write_statement(tmp_path, _statement_doc(), fmt="csv", header=swapped)
        )


def _csv_text_with(rows):
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerows(rows)
    return buffer.getvalue()


HEADER_ROW = list(EXPECTED_STATEMENT_KEYS)
DEFAULT_ROW = _statement_csv_row(_statement_doc())


@pytest.mark.parametrize(
    ("text", "code"),
    [
        ("schema,account_id\nx,y\n", "FUNDS_STATEMENT_CSV_INVALID"),
        ("", None),
        ("just-a-header\n", "FUNDS_STATEMENT_CSV_INVALID"),
        ('"unclosed\n', "FUNDS_STATEMENT_CSV_INVALID"),
        (
            _csv_text_with(
                [list(EXPECTED_STATEMENT_KEYS[:-1] + ("schema",)), DEFAULT_ROW]
            ),
            "FUNDS_STATEMENT_CSV_INVALID",
        ),
        (
            _csv_text_with([HEADER_ROW, DEFAULT_ROW, DEFAULT_ROW]),
            "FUNDS_STATEMENT_CSV_INVALID",
        ),
        (
            _csv_text_with([HEADER_ROW, DEFAULT_ROW[:5]]),
            "FUNDS_STATEMENT_CSV_INVALID",
        ),
        (
            _csv_text_with([HEADER_ROW, [*DEFAULT_ROW, "extra"]]),
            "FUNDS_STATEMENT_CSV_INVALID",
        ),
        (
            _csv_text_with([HEADER_ROW, DEFAULT_ROW, [""] * 15]),
            "FUNDS_STATEMENT_CSV_INVALID",
        ),
    ],
    ids=[
        "wrong-headers",
        "empty-size-zero",
        "one-col-header",
        "unclosed-quote",
        "dup-header",
        "two-data-rows",
        "short-row",
        "long-row",
        "blank-comma-row",
    ],
)
def test_csv_structural_errors_rejected(tmp_path, text, code):
    path = _write_private(tmp_path, "bad.csv", text)
    if code is None:
        with pytest.raises(readiness.ReadinessError):
            readiness._load_funds_statement_extract(path)
    else:
        with pytest.raises(readiness.ReadinessError, match=code):
            readiness._load_funds_statement_extract(path)


def test_csv_completely_blank_lines_tolerated(tmp_path):
    header = ",".join(EXPECTED_STATEMENT_KEYS)
    row = ",".join(DEFAULT_ROW)
    text = f"\n{header}\n\n{row}\n\n"
    loaded = readiness._load_funds_statement_extract(
        _write_private(tmp_path, "blanks.csv", text)
    )
    assert loaded["schema"] == "rotation4-funds-statement@v1"


@pytest.mark.parametrize(
    "inclusion_text",
    [
        "borrowed=BOTH;borrowed=NEITHER",
        "unknown=BOTH",
        "borrowed=MAYBE",
        "borrowed=BOTH;",
        ";borrowed=BOTH",
        "borrowed=BOTH;;blocked=BOTH",
        "borrowed =BOTH",
        "borrowed= BOTH",
        "=BOTH",
        "borrowed",
        "borrowed=BOTH;extra",
    ],
)
def test_csv_component_inclusion_grammar_rejected(tmp_path, inclusion_text):
    # Value-grammar errors are field-value errors: reported via evidence_errors in
    # a blocked result rather than raised as structural CSV container failures.
    doc = _statement_doc(borrowed="10.00", component_inclusion=inclusion_text)
    path = _write_statement(tmp_path, doc, fmt="csv")
    loaded = readiness._load_funds_statement_extract(path)
    assert loaded["schema"] == "rotation4-funds-statement@v1"
    cash, _, _, _ = _cash_for(path, _write_capture(tmp_path))
    _assert_cash_blocked(cash, "FUNDS_COMPONENT_INCLUSION_INVALID")


def test_null_json_component_inclusion_fails_closed(tmp_path):
    stmt, cap = _write_pair(tmp_path, _statement_doc(component_inclusion=None))
    _assert_cash_blocked(_cash_for(stmt, cap)[0])


@pytest.mark.parametrize("mode", [0o644, 0o640, 0o666, 0o604])
def test_private_input_permissions_enforced(tmp_path, mode):
    stmt, _cap = _write_pair(tmp_path)
    os.chmod(stmt, mode)
    with pytest.raises(readiness.ReadinessError):
        readiness._load_funds_statement_extract(stmt)


def test_symlink_leaf_parent_and_hardlink_inputs_rejected(tmp_path):
    stmt, _cap = _write_pair(tmp_path)
    link = tmp_path / "link.json"
    os.symlink(stmt, link)
    with pytest.raises(readiness.ReadinessError):
        readiness._load_funds_statement_extract(link)

    subdir = tmp_path / "real-sub"
    subdir.mkdir(mode=0o700)
    inner = subdir / "stmt.json"
    os.rename(stmt, inner)
    dir_link = tmp_path / "dir-link"
    os.symlink(subdir, dir_link)
    with pytest.raises(readiness.ReadinessError):
        readiness._load_funds_statement_extract(dir_link / "stmt.json")

    os.rename(inner, stmt)
    os.link(stmt, tmp_path / "hardlink.json")
    with pytest.raises(readiness.ReadinessError):
        readiness._load_funds_statement_extract(stmt)


def test_oversized_and_non_utf8_and_nul_inputs_rejected(tmp_path):
    big = tmp_path / "big.json"
    big.write_bytes(b"{" + b" " * 2_000_000 + b"}")
    os.chmod(big, 0o600)
    with pytest.raises(readiness.ReadinessError):
        readiness._load_funds_statement_extract(big)

    non_utf8 = tmp_path / "nonutf8.json"
    non_utf8.write_bytes(b'{"a":"\xff"}')
    os.chmod(non_utf8, 0o600)
    with pytest.raises(readiness.ReadinessError):
        readiness._load_funds_statement_extract(non_utf8)

    nul_path = _write_private(tmp_path, "nul.json", '{"a":"x\x00y"}')
    with pytest.raises(readiness.ReadinessError):
        readiness._load_funds_statement_extract(nul_path)


# ---------------------------------------------------------------------------
# Components, dispositions and exact-once budget behavior
# ---------------------------------------------------------------------------


def test_zero_components_allow_empty_dispositions(tmp_path):
    doc = _statement_doc(
        unsettled_credit="0.00",
        blocked="0",
        reservation="0.00",
        borrowed="0.00",
    )
    stmt, cap = _write_pair(tmp_path, doc)
    cash, info, resolution, _ = _cash_for(stmt, cap)
    assert info["status"] == "BOUND"
    assert resolution["rms_component_amounts_paise"] == {}
    assert cash["status"] == "VERIFIED"
    assert cash["usable_paise"] == BASE_PAISE


def test_missing_dispositions_for_positive_components_blocked(tmp_path):
    doc = _statement_doc(unsettled_credit="10.00", component_inclusion={})
    rms = _rms_data(collateral="25.00")
    stmt, cap = _write_pair(tmp_path, doc, rms)
    cash, info, _, _ = _cash_for(stmt, cap)
    _assert_cash_blocked(
        cash, "FUNDS_EVIDENCE_STATEMENT_DISPOSITION_MISSING_UNSETTLED_CREDIT"
    )
    assert any("DISPOSITION_MISSING_COLLATERAL" in b for b in cash["blockers"])
    assert info["status"] == "BLOCKED"
    assert any(
        "DISPOSITION_MISSING" in item["code"] for item in info["unresolved_inputs"]
    )


def test_disposition_for_zero_or_unknown_component_blocked(tmp_path):
    stmt, cap = _write_pair(
        tmp_path,
        _statement_doc(
            unsettled_credit="0.00",
            component_inclusion={"unsettled_credit": "HEADLINE"},
        ),
    )
    _assert_cash_blocked(_cash_for(stmt, cap)[0], "DISPOSITION_ZERO_UNSETTLED_CREDIT")

    stmt2, cap2 = _write_pair(
        tmp_path,
        _statement_doc(borrowed=None, component_inclusion={"borrowed": "HEADLINE"}),
        prefix="unk",
    )
    _assert_cash_blocked(
        _cash_for(stmt2, cap2)[0], "DISPOSITION_AMOUNT_UNKNOWN_BORROWED"
    )


def test_disposition_for_rms_component_zero_in_capture_blocked(tmp_path):
    stmt, cap = _write_pair(
        tmp_path,
        _statement_doc(component_inclusion={"collateral": "BOTH"}),
        rms=_rms_data(collateral="0"),
    )
    _assert_cash_blocked(_cash_for(stmt, cap)[0], "DISPOSITION_ZERO_COLLATERAL")


@pytest.mark.parametrize(
    "state_value,expected_code",
    [
        ("__DELETE__", "RMS_FIELD_MISSING_COLLATERAL"),
        (None, "RMS_FIELD_NULL_COLLATERAL"),
        ("   ", "RMS_FIELD_BLANK_COLLATERAL"),
        ("oops", "RMS_FIELD_INVALID_COLLATERAL"),
        ("-1.00", "RMS_FIELD_NEGATIVE_COLLATERAL"),
    ],
)
def test_capture_rms_field_non_present_or_negative_blocks(
    tmp_path, state_value, expected_code
):
    data = _rms_data()
    if state_value == "__DELETE__":
        del data["collateral"]
    else:
        data["collateral"] = state_value
    stmt, cap = _write_pair(tmp_path, _statement_doc(), data)
    cash, _, _, _ = _cash_for(stmt, cap)
    _assert_cash_blocked(cash, f"FUNDS_EVIDENCE_STATEMENT_{expected_code}")


def test_capture_provider_failure_or_non_dict_data_blocks(tmp_path):
    bad_status = _capture_doc()
    bad_status["response"]["status"] = False
    _stmt, cap = _write_pair(tmp_path)
    cap_bad = _write_capture(tmp_path, bad_status, name="cap-bad.json")
    _assert_cash_blocked(
        _cash_for(_stmt, cap_bad)[0], "FUNDS_EVIDENCE_STATEMENT_RMS_RESPONSE_INVALID"
    )

    bad_data = _capture_doc()
    bad_data["response"]["data"] = None
    cap_bad2 = _write_capture(tmp_path, bad_data, name="cap-bad2.json")
    _assert_cash_blocked(
        _cash_for(_stmt, cap_bad2)[0], "FUNDS_EVIDENCE_STATEMENT_RMS_RESPONSE_INVALID"
    )


def test_exact_once_exclusions_and_minimum_of_bases(tmp_path):
    doc = _statement_doc(
        withdrawable=_inr(1_000_200),
        unsettled_credit=_inr(100),
        blocked=_inr(40),
        component_inclusion={
            "unsettled_credit": "HEADLINE",
            "blocked": "WITHDRAWABLE",
            "collateral": "BOTH",
            "intraday_payin": "NEITHER",
        },
    )
    rms = _rms_data(
        availablecash=_inr(1_000_500),
        net=_inr(1_000_500),
        collateral=_inr(50),
        availableintradaypayin=_inr(25),
    )
    stmt, cap = _write_pair(tmp_path, doc, rms)
    snap = _snapshot(
        available=1_000_500,
        rms_overrides={"collateral": 50, "availableintradaypayin": 25},
    )
    cash, info, _, _ = _cash_for(stmt, cap, snapshot=snap)
    assert info["status"] == "BOUND"
    assert cash["status"] == "VERIFIED"
    assert cash["headline_buying_power_paise"] == 1_000_500
    assert cash["withdrawable_paise"] == 1_000_200
    assert cash["headline_deductions_paise"] == {
        "collateral": 50,
        "unsettled_credit": 100,
    }
    assert cash["withdrawable_deductions_paise"] == {"blocked": 40, "collateral": 50}
    assert cash["usable_paise"] == 1_000_110


def test_negative_usable_cash_blocks(tmp_path):
    stmt, cap = _write_pair(
        tmp_path,
        _statement_doc(
            withdrawable="10.00",
            blocked="20.00",
            component_inclusion={"blocked": "WITHDRAWABLE"},
        ),
    )
    _assert_cash_blocked(_cash_for(stmt, cap)[0], "NEGATIVE_USABLE_CASH")


def test_attestation_comes_from_dated_capture_not_live_snapshot(tmp_path):
    stmt, cap = _write_pair(
        tmp_path,
        _statement_doc(component_inclusion={"collateral": "HEADLINE"}),
        _rms_data(collateral="100.00"),
    )
    resolution, info = _bind(stmt, cap)
    assert info["status"] == "BOUND"
    assert resolution["rms_component_amounts_paise"] == {"collateral": 10_000}
    live = _snapshot(rms_overrides={"collateral": 20_000})
    applied = readiness._apply_funds_evidence(live, resolution)
    cash = readiness.verify_delivery_cash(applied.funds)
    _assert_cash_blocked(cash, "FUNDS_COMPONENT_AMOUNT_MISMATCH_COLLATERAL")


def test_100_percent_usable_opening_budget_and_paise_remainder(tmp_path):
    os.chmod(tmp_path, 0o700)
    paise = 100_000_003
    doc = _statement_doc(withdrawable=_inr(paise))
    rms = _rms_data(availablecash=_inr(paise), net=_inr(paise))
    stmt, cap = _write_pair(tmp_path, doc, rms)
    snap = _snapshot(available=paise)
    proposal = readiness.run_opening_proposal(
        tmp_path,
        opening_session="2026-12-18",
        now=OBS,
        snapshot_reader=lambda _r, _o, _e: snap,
        funds_statement_path=stmt,
        rms_capture_path=cap,
        client_code_verifier=lambda _aid, cc: cc == CLIENT_CODE,
    )
    assert proposal["status"] == "AWAITING_OWNER_CONFIRMATION"
    assert proposal["opening_cash_paise"] == paise
    assert proposal["allocations_paise"] == {
        "0": 25_000_001,
        "5": 25_000_001,
        "10": 25_000_001,
        "15": 25_000_000,
    }
    assert sum(proposal["allocations_paise"].values()) == paise


# ---------------------------------------------------------------------------
# Payout semantics
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("payout_rms", "status", "resolved", "ref", "inclusion", "ok", "fragment"),
    [
        ("0", "NONE", False, None, None, True, None),
        ("0", "PENDING", True, "pay-ref-1", None, False, "PAYOUT_EVIDENCE_CONFLICT"),
        ("0", "COMPLETED", True, "pay-ref-1", None, False, "PAYOUT_EVIDENCE_CONFLICT"),
        ("500.00", "PENDING", True, "pay-ref-1", "HEADLINE", True, None),
        ("500.00", "PENDING", True, "pay-ref-1", "NEITHER", True, None),
        ("500.00", "COMPLETED", True, "pay-ref-1", "WITHDRAWABLE", True, None),
        ("500.00", "CANCELLED", True, "pay-ref-1", "NEITHER", True, None),
        (
            "500.00",
            "CANCELLED",
            True,
            "pay-ref-1",
            "BOTH",
            False,
            "PAYOUT_EVIDENCE_CONFLICT",
        ),
        (
            "500.00",
            "COMPLETED",
            True,
            "pay-ref-1",
            None,
            False,
            "DISPOSITION_MISSING_PAYOUT",
        ),
        ("500.00", "COMPLETED", False, None, None, False, "PAYOUT"),
        ("500.00", "NONE", False, None, None, False, "PAYOUT_AMBIGUOUS"),
        ("0", "NONE", True, "pay-ref-1", None, False, "PAYOUT"),
    ],
)
def test_statement_payout_semantics_preserved(
    tmp_path, payout_rms, status, resolved, ref, inclusion, ok, fragment
):
    inc = {"payout": inclusion} if inclusion is not None else {}
    doc = _statement_doc(
        payout_status=status,
        payout_resolved=resolved,
        payout_reference=ref,
        component_inclusion=inc,
    )
    rms = _rms_data(utilisedpayout=payout_rms)
    stmt, cap = _write_pair(tmp_path, doc, rms)
    payout_paise = int(Decimal(payout_rms) * 100)
    snap = _snapshot(rms_overrides={"utilisedpayout": payout_paise})
    cash, _, _, _ = _cash_for(stmt, cap, snapshot=snap)
    if ok:
        assert cash["status"] == "VERIFIED", cash["blockers"]
        h_ded = 50_000 if inclusion in {"HEADLINE", "BOTH"} else 0
        w_ded = 50_000 if inclusion in {"WITHDRAWABLE", "BOTH"} else 0
        assert cash["usable_paise"] == min(BASE_PAISE - h_ded, BASE_PAISE - w_ded)
    else:
        _assert_cash_blocked(cash, fragment)


# ---------------------------------------------------------------------------
# Identity, account, cross-source and freshness rules
# ---------------------------------------------------------------------------


def test_account_mismatches_between_sources_and_snapshot(tmp_path):
    stmt, _ = _write_pair(
        tmp_path, _statement_doc(account_id="other-account"), prefix="acct-mis"
    )
    cap = _write_capture(tmp_path, name="cap-only.json")
    _assert_cash_blocked(
        _cash_for(stmt, cap)[0], "FUNDS_EVIDENCE_STATEMENT_ACCOUNT_MISMATCH"
    )
    _assert_cash_blocked(_cash_for(stmt, cap)[0], "FUNDS_EVIDENCE_ACCOUNT_MISMATCH")

    stmt2, cap2 = _write_pair(tmp_path)
    _assert_cash_blocked(
        _cash_for(stmt2, cap2, snapshot=_snapshot(account_id="third-account"))[0]
    )


def test_client_code_consistency_and_registry_hmac(tmp_path):
    s1, c1 = _write_pair(tmp_path, _statement_doc(client_code="OTHER99"), prefix="cc1")
    _assert_cash_blocked(
        _cash_for(s1, c1)[0], "FUNDS_EVIDENCE_STATEMENT_CLIENT_CODE_MISMATCH"
    )

    s2, c2 = _write_pair(
        tmp_path,
        _statement_doc(client_code=None),
        rms=_rms_data(clientcode="SYNTH01"),
        prefix="cc2",
    )
    assert _cash_for(s2, c2)[0]["status"] == "VERIFIED"

    s3 = _write_statement(tmp_path, name="cc3-st.json")
    c3 = _write_capture(
        tmp_path, _capture_doc(client_code="MISMATCH01"), name="cc3-cap.json"
    )
    _assert_cash_blocked(
        _cash_for(s3, c3)[0], "FUNDS_EVIDENCE_STATEMENT_CLIENT_CODE_MISMATCH"
    )

    os.chmod(tmp_path, 0o700)
    add_account(
        tmp_path,
        account_id=ACCOUNT,
        broker="ANGEL_ONE",
        display_name="Synthetic",
        credential_prefix="ANGEL_ONE",
        verifier=lambda _p: CLIENT_CODE,
        environ={
            "ANGEL_ONE_API_KEY": "synthetic-key",
            "ANGEL_ONE_CLIENT_CODE": CLIENT_CODE,
            "ANGEL_ONE_PIN": "0000",
            "ANGEL_ONE_TOTP_SECRET": "JBSWY3DPEHPK3PXP",
        },
    )
    good_s, good_c = _write_pair(tmp_path, prefix="reg-good")
    res_good, info_good = _bind(
        good_s,
        good_c,
        client_code_verifier=lambda aid, cc: identity_matches(
            tmp_path, account_id=aid, client_code=cc
        ),
    )
    assert info_good["status"] == "BOUND"
    assert not res_good.get("evidence_errors")

    bad_s = _write_statement(
        tmp_path, _statement_doc(client_code="WRONGACC"), name="reg-bad-s.json"
    )
    bad_c = _write_capture(
        tmp_path, _capture_doc(client_code="WRONGACC"), name="reg-bad-c.json"
    )
    res_bad, info_bad = _bind(
        bad_s,
        bad_c,
        client_code_verifier=lambda aid, cc: identity_matches(
            tmp_path, account_id=aid, client_code=cc
        ),
    )
    assert info_bad["status"] == "BLOCKED"
    assert "FUNDS_EVIDENCE_STATEMENT_IDENTITY_MISMATCH" in res_bad["evidence_errors"]


def test_expected_client_code_and_raising_verifier_fail_closed(tmp_path):
    stmt, cap = _write_pair(tmp_path)
    _assert_cash_blocked(
        _cash_for(stmt, cap, expected_client_code="DIFFERENT")[0],
        "FUNDS_EVIDENCE_STATEMENT_CLIENT_CODE_MISMATCH",
    )

    def boom(_aid, _cc):
        raise PortfolioError("ACCOUNT_NOT_FOUND", "synthetic registry failure")

    _assert_cash_blocked(
        _cash_for(stmt, cap, client_code_verifier=boom)[0],
        "FUNDS_EVIDENCE_STATEMENT_IDENTITY_MISMATCH",
    )


def test_capture_missing_or_statement_missing_reported_precisely(tmp_path):
    stmt = _write_statement(tmp_path)
    _res, info = _bind(stmt, None)
    assert info["status"] == "BLOCKED"
    assert "FUNDS_EVIDENCE_STATEMENT_RMS_CAPTURE_MISSING" in info["evidence_errors"]

    _res2, info2 = _bind(None, _write_capture(tmp_path))
    assert "FUNDS_EVIDENCE_STATEMENT_SOURCE_MISSING" in info2["evidence_errors"]


def test_statement_and_capture_freshness_windows(tmp_path):
    ok_date = (OBS.astimezone(IST).date() - timedelta(days=7)).isoformat()
    stmt, cap = _write_pair(tmp_path, _statement_doc(statement_date=ok_date))
    assert _bind(stmt, cap)[1]["status"] == "BOUND"

    stale_date = (OBS.astimezone(IST).date() - timedelta(days=8)).isoformat()
    stmt_s, cap_s = _write_pair(
        tmp_path, _statement_doc(statement_date=stale_date), prefix="stale"
    )
    _assert_cash_blocked(_cash_for(stmt_s, cap_s)[0], "FUNDS_EVIDENCE_STATEMENT_STALE")

    future_date = (OBS.astimezone(IST).date() + timedelta(days=1)).isoformat()
    stmt_f, cap_f = _write_pair(
        tmp_path, _statement_doc(statement_date=future_date), prefix="fut"
    )
    _assert_cash_blocked(_cash_for(stmt_f, cap_f)[0], "FUNDS_EVIDENCE_STATEMENT_FUTURE")

    c_naive = _capture_doc(retrieved_at="2026-12-18T15:50:00")
    s_a = _write_statement(tmp_path, name="s-a.json")
    _assert_cash_blocked(
        _cash_for(s_a, _write_capture(tmp_path, c_naive, name="c-a.json"))[0],
        "RMS_TIME_INVALID",
    )

    c_future = _capture_doc(retrieved_at="2026-12-18T16:05:00+05:30")
    s_b = _write_statement(tmp_path, name="s-b.json")
    _assert_cash_blocked(
        _cash_for(s_b, _write_capture(tmp_path, c_future, name="c-b.json"))[0],
        "RMS_FUTURE",
    )

    old_iso = (
        (OBS.astimezone(IST) - timedelta(days=8))
        .replace(hour=15, minute=50)
        .isoformat()
    )
    c_old = _capture_doc(retrieved_at=old_iso)
    s_c = _write_statement(tmp_path, name="s-c.json")
    _assert_cash_blocked(
        _cash_for(s_c, _write_capture(tmp_path, c_old, name="c-c.json"))[0], "RMS_STALE"
    )


def test_extra_edge_cases_batch_before_review(tmp_path, monkeypatch):
    # CSV PAISE unit string values bind exactly.
    csv_doc = _statement_doc(
        amount_unit="PAISE",
        withdrawable="100000000",
        unsettled_credit="25",
        blocked="0",
        reservation="0",
        borrowed="0",
        component_inclusion="unsettled_credit=HEADLINE",
        payout_resolved="false",
    )
    stmt_csv = _write_statement(tmp_path, csv_doc, fmt="csv")
    cap = _write_capture(tmp_path)
    cash_csv, info_csv, _, _ = _cash_for(stmt_csv, cap)
    assert info_csv["status"] == "BOUND"
    assert cash_csv["status"] == "VERIFIED"
    assert cash_csv["usable_paise"] == BASE_PAISE - 25

    # CSV uppercase TRUE is not accepted as a boolean.
    bad_bool_csv = _write_statement(
        tmp_path, dict(csv_doc, payout_resolved="TRUE"), name="bad-bool.csv", fmt="csv"
    )
    _assert_cash_blocked(_cash_for(bad_bool_csv, cap)[0], "PAYOUT_RESOLVED_INVALID")

    # Directory path is not a regular file.
    with pytest.raises(readiness.ReadinessError):
        readiness._load_funds_statement_extract(tmp_path)

    # High withdrawable never exceeds headline ceiling; live payout drift blocks.
    high_w = _write_statement(
        tmp_path, _statement_doc(withdrawable=_inr(BASE_PAISE * 5)), name="highw.json"
    )
    cash_w, _, _, _ = _cash_for(high_w, cap)
    assert cash_w["status"] == "VERIFIED"
    assert cash_w["usable_paise"] == BASE_PAISE

    pay_stmt = _write_statement(
        tmp_path,
        _statement_doc(
            payout_status="COMPLETED",
            payout_resolved=True,
            payout_reference="pay-drift-1",
            component_inclusion={"payout": "HEADLINE"},
        ),
        name="paydrift.json",
    )
    pay_cap = _write_capture(
        tmp_path, _capture_doc(rms=_rms_data(utilisedpayout="100.00"))
    )
    drift_snap = _snapshot(rms_overrides={"utilisedpayout": 20_000})
    cash_drift, _, _, _ = _cash_for(pay_stmt, pay_cap, snapshot=drift_snap)
    assert cash_drift["usable_paise"] is None
    assert any(
        "PAYOUT" in b and ("MISMATCH" in b or "CONFLICT" in b)
        for b in cash_drift["blockers"]
    )

    # Packer rejects malformed account/date/client and duplicate JSON keys.
    raw = {"status": True, "data": _rms_data()}
    raw_path = _write_private(tmp_path, "raw-ok.json", json.dumps(raw))
    xdg = tmp_path / "xdg-pack"
    xdg.mkdir(mode=0o755)
    target = xdg / "swing-trading-ai-assistant" / "tmp" / "out.json"
    monkeypatch.setenv("XDG_CACHE_HOME", str(xdg))
    with pytest.raises(
        readiness.ReadinessError, match="FUNDS_RMS_CAPTURE_ACCOUNT_INVALID"
    ):
        readiness.pack_rms_capture(
            raw_path,
            account_id="BAD ID",
            retrieved_at=CAPTURE_TIME,
            output_path=target,
        )
    with pytest.raises(
        readiness.ReadinessError, match="FUNDS_RMS_CAPTURE_TIME_INVALID"
    ):
        readiness.pack_rms_capture(
            raw_path,
            account_id=ACCOUNT,
            retrieved_at="2026-12-18T15:00:00",
            output_path=target,
        )
    with pytest.raises(
        readiness.ReadinessError, match="FUNDS_RMS_CAPTURE_CLIENT_INVALID"
    ):
        readiness.pack_rms_capture(
            raw_path,
            account_id=ACCOUNT,
            retrieved_at=CAPTURE_TIME,
            client_code="bad code with spaces",
            output_path=target,
        )
    dup_raw = _write_private(
        tmp_path,
        "raw-dup.json",
        '{"status": true, "status": true, "data": {}}',
    )
    with pytest.raises(readiness.ReadinessError, match="DUPLICATE_KEY"):
        readiness.pack_rms_capture(
            dup_raw,
            account_id=ACCOUNT,
            retrieved_at=CAPTURE_TIME,
            output_path=target,
        )


def test_symlink_dotdot_ancestor_rejected_for_all_private_inputs(tmp_path, monkeypatch):
    real_root = tmp_path / "target"
    sub = real_root / "sub"
    sub.mkdir(parents=True, mode=0o700)
    base_dir = tmp_path / "base"
    base_dir.mkdir(mode=0o700)
    alias = base_dir / "alias"
    os.symlink(sub, alias)
    stmt_real = _write_statement(real_root, name="statement.json")
    cap_real = _write_capture(real_root, name="capture.json")
    raw_real = _write_private(
        real_root,
        "raw.json",
        json.dumps({"status": True, "data": _rms_data()}),
    )
    with pytest.raises(readiness.ReadinessError, match="UNSAFE_PRIVATE_INPUT"):
        readiness._load_funds_statement_extract(alias / ".." / stmt_real.name)
    with pytest.raises(readiness.ReadinessError, match="UNSAFE_PRIVATE_INPUT"):
        readiness._load_rms_capture(alias / ".." / cap_real.name)
    xdg = tmp_path / "xdg-sec"
    xdg.mkdir(mode=0o755)
    monkeypatch.setenv("XDG_CACHE_HOME", str(xdg))
    with pytest.raises(readiness.ReadinessError, match="UNSAFE_PRIVATE_INPUT"):
        readiness.pack_rms_capture(
            alias / ".." / raw_real.name,
            account_id=ACCOUNT,
            retrieved_at=CAPTURE_TIME,
            output_path=xdg / "swing-trading-ai-assistant" / "tmp" / "c.json",
        )


@pytest.mark.parametrize(
    "bad_schema",
    [
        "rotation4-funds-evidence@v2",
        "rotation4-funds-statement@v2",
        "bogus-schema",
        "",
    ],
)
def test_csv_wrong_or_empty_schema_rejected_before_broker_read(tmp_path, bad_schema):
    os.chmod(tmp_path, 0o700)
    bad_csv = _write_statement(
        tmp_path, _statement_doc(schema=bad_schema), name="bad-schema.csv", fmt="csv"
    )
    cap_path = _write_capture(tmp_path, name="schema-cap.json")
    with pytest.raises(readiness.ReadinessError, match="FUNDS_STATEMENT_KEYS_INVALID"):
        readiness._load_funds_statement_extract(bad_csv)
    reader_calls = []

    def fake_reader(*_args):
        reader_calls.append(1)
        return _snapshot()

    with pytest.raises(readiness.ReadinessError, match="FUNDS_STATEMENT_KEYS_INVALID"):
        readiness.run_private_review(
            tmp_path,
            funds_statement_path=bad_csv,
            rms_capture_path=cap_path,
            snapshot_reader=fake_reader,
        )
    assert reader_calls == []
    with pytest.raises(readiness.ReadinessError, match="FUNDS_STATEMENT_KEYS_INVALID"):
        readiness.run_opening_proposal(
            tmp_path,
            opening_session="2026-12-18",
            funds_statement_path=bad_csv,
            rms_capture_path=cap_path,
            snapshot_reader=fake_reader,
        )
    assert reader_calls == []


def test_nonfinite_float_and_array_root_get_typed_json_errors(tmp_path, monkeypatch):
    xdg = tmp_path / "xdg-json"
    xdg.mkdir(mode=0o755)
    monkeypatch.setenv("XDG_CACHE_HOME", str(xdg))
    inf_raw = _write_private(
        tmp_path, "inf.json", '{"status": true, "data": {"net": 1e999}}'
    )
    with pytest.raises(
        readiness.ReadinessError, match="FUNDS_RMS_CAPTURE_JSON_INVALID"
    ):
        readiness.pack_rms_capture(
            inf_raw,
            account_id=ACCOUNT,
            retrieved_at=CAPTURE_TIME,
            output_path=xdg / "swing-trading-ai-assistant" / "tmp" / "inf-cap.json",
        )
    with pytest.raises(readiness.ReadinessError, match="FUNDS_STATEMENT_JSON_INVALID"):
        readiness._load_funds_statement_extract(
            _write_private(tmp_path, "arr.json", "[1, 2]")
        )


def test_statement_binding_checklist_covers_canonical_and_mixed_errors(tmp_path):
    os.chmod(tmp_path, 0o700)
    evidence = readiness.synthetic_demo_fixture()[2]
    cases = [
        (
            _statement_doc(component_inclusion=None),
            "FUNDS_COMPONENT_INCLUSION_INVALID",
        ),
        (
            _statement_doc(
                payout_status="NONE", payout_resolved=True, payout_reference=None
            ),
            "FUNDS_PAYOUT_EVIDENCE_INVALID",
        ),
        (
            _statement_doc(
                payout_status="PENDING", payout_resolved=False, payout_reference=None
            ),
            "FUNDS_PAYOUT_EVIDENCE_INVALID",
        ),
        (
            _statement_doc(
                borrowed=None,
                component_inclusion={"bogus-component": "NEITHER"},
            ),
            "FUNDS_COMPONENT_INCLUSION_INVALID",
        ),
    ]
    for index, (doc, canonical_code) in enumerate(cases):
        stmt, cap = _write_pair(tmp_path, doc, prefix=f"chk-{index}")
        base = _snapshot()  # live utilisedpayout is 0 here
        result = readiness.run_private_review(
            tmp_path,
            ledger_path=tmp_path / f"absent-{index}.json",
            now=evidence.request_time,
            funds_statement_path=stmt,
            rms_capture_path=cap,
            client_code_verifier=lambda _aid, cc: cc == CLIENT_CODE,
            snapshot_reader=_live_reader_for(base),
            market_builder=lambda **_kw: evidence,
        )
        report = result["report"]
        assert report["assessment_status"] == "BLOCKED"
        cash = report["cash"]["verified_cash"]
        assert cash["usable_paise"] is None
        rows = [
            item
            for item in report["evidence_checklist"]
            if item.get("check") == "statement_binding"
        ]
        assert len(rows) == 1, (
            index,
            [r.get("check") for r in report["evidence_checklist"]],
        )
        row = rows[0]
        assert row["status"] == "BLOCKED"
        assert canonical_code in row["cause"]
        codes_listed = {item["code"] for item in row["unresolved_inputs"]}
        assert canonical_code in codes_listed
        for b in cash["blockers"]:
            if b.startswith("FUNDS_EVIDENCE_STATEMENT_") or b in {
                "FUNDS_COMPONENT_INCLUSION_INVALID",
                "FUNDS_PAYOUT_EVIDENCE_INVALID",
            }:
                assert b in codes_listed, (b, codes_listed)
        for item in row["unresolved_inputs"]:
            assert item["minimum_evidence"]
        # No false PASS on cash metadata rows after failed binding.
        by_check = {item["check"]: item for item in report["evidence_checklist"]}
        for key in ("payout_semantics", "funds_semantics", "withdrawable_balance"):
            assert by_check[key]["status"] == "BLOCKED", (index, key, by_check[key])
        text = readiness.render_report_text(report)
        assert "statement_binding" in text
        assert canonical_code in text

    # Opening proposal also carries complete statement_binding checklist.
    stmt, cap = _write_pair(
        tmp_path,
        _statement_doc(
            payout_status="NONE", payout_resolved=True, payout_reference=None
        ),
        prefix="prop-chk",
    )
    proposal = readiness.run_opening_proposal(
        tmp_path,
        opening_session="2026-12-18",
        now=OBS,
        snapshot_reader=lambda *_a: _snapshot(),
        funds_statement_path=stmt,
        rms_capture_path=cap,
        client_code_verifier=lambda _aid, cc: cc == CLIENT_CODE,
    )
    assert proposal["status"] == "BLOCKED"
    prop_rows = [
        item
        for item in proposal["cash_verification"]["checklist"]
        if item.get("check") == "statement_binding"
    ]
    assert len(prop_rows) == 1
    assert "FUNDS_PAYOUT_EVIDENCE_INVALID" in prop_rows[0]["cause"]
    assert prop_rows[0]["minimum_evidence"]
    for item in proposal["cash_verification"]["checklist"]:
        if item["check"] == "payout_semantics":
            assert item["status"] == "BLOCKED"


def test_csv_and_json_inclusion_value_errors_have_identical_blocked_parity(tmp_path):
    os.chmod(tmp_path, 0o700)
    evidence = readiness.synthetic_demo_fixture()[2]
    base = _snapshot()
    json_stmt, cap = _write_pair(
        tmp_path,
        _statement_doc(blocked=None, component_inclusion={"borrowed": "MAYBE"}),
        prefix="json-parity",
    )
    csv_stmt = _write_statement(
        tmp_path,
        _statement_doc(blocked="", component_inclusion="borrowed=MAYBE"),
        name="csv-parity.csv",
        fmt="csv",
    )
    reports = []
    for index, stmt in enumerate((json_stmt, csv_stmt)):
        reads = []
        result = readiness.run_private_review(
            tmp_path,
            ledger_path=tmp_path / f"missing-{index}.json",
            now=evidence.request_time,
            funds_statement_path=stmt,
            rms_capture_path=cap,
            client_code_verifier=lambda _aid, cc: cc == CLIENT_CODE,
            snapshot_reader=lambda _r, obs, _e, _reads=reads: (
                _reads.append(1)
                or replace(
                    base,
                    observed_at=obs or base.observed_at,
                    funds=replace(
                        base.funds,
                        observed_at=(obs or base.observed_at).isoformat(),
                    ),
                )
            ),
            market_builder=lambda **_kw: evidence,
        )
        assert len(reads) == 2, (index, len(reads))
        reports.append(result["report"])

    for report in reports:
        assert report["assessment_status"] == "BLOCKED"
        blockers = set(report["blockers"])
        assert "FUNDS_COMPONENT_INCLUSION_INVALID" in blockers
        assert any("BLOCKED_MISSING" in b for b in blockers)
        assert "OPENING_LEDGER_MISSING" in blockers
        rows = [
            item
            for item in report["evidence_checklist"]
            if item.get("check") == "statement_binding"
        ]
        assert len(rows) == 1
        listed = {item["code"] for item in rows[0]["unresolved_inputs"]}
        assert "FUNDS_COMPONENT_INCLUSION_INVALID" in listed
        assert any("BLOCKED_MISSING" in code for code in listed)


def test_ledger_one_paisa_mismatch_preserves_verified_cash(tmp_path):
    os.chmod(tmp_path, 0o700)
    ledger = readiness.synthetic_demo_fixture()[0]
    base, evidence = _demo_snapshot_with_rms()
    ledger_file = tmp_path / "ledger.json"
    readiness.save_ledger(ledger_file, ledger)

    stmt, cap = _write_pair(
        tmp_path,
        _statement_doc(
            blocked="0.01",
            component_inclusion={"blocked": "WITHDRAWABLE"},
        ),
        _rms_data(),
        prefix="onepaisa2",
    )
    result = readiness.run_private_review(
        tmp_path,
        ledger_path=ledger_file,
        now=evidence.request_time,
        funds_statement_path=stmt,
        rms_capture_path=cap,
        client_code_verifier=lambda _aid, cc: cc == CLIENT_CODE,
        snapshot_reader=_live_reader_for(base),
        market_builder=lambda **_kw: evidence,
    )
    report = result["report"]
    assert report["assessment_status"] == "BLOCKED"
    assert "LEDGER_CASH_MISMATCH" in report["blockers"]
    assert report["cash"]["verified_cash"]["status"] == "VERIFIED"
    assert report["cash"]["verified_cash"]["usable_paise"] == BASE_PAISE - 1


def test_capture_time_near_utc_midnight_uses_ist_calendar_date(tmp_path):
    # 2026-12-10T19:00:00Z is 2026-12-11 00:30 IST; observation 2026-12-18 16:00 IST
    # is 7 IST calendar days later.
    cap = _capture_doc(retrieved_at="2026-12-10T19:00:00+00:00")
    stmt = _write_statement(tmp_path, _statement_doc(statement_date="2026-12-11"))
    cap_path = _write_capture(tmp_path, cap)
    assert _bind(stmt, cap_path)[1]["status"] == "BOUND"


# ---------------------------------------------------------------------------
# Run-private-review, opening-proposal, recheck and ledger integration
# ---------------------------------------------------------------------------


def _demo_snapshot_with_rms(available=BASE_PAISE):
    _ledger, base_snap, evidence = readiness.synthetic_demo_fixture()
    data = _rms_data(availablecash=_inr(available), net=_inr(available))
    rms_fields = {
        name: ("PRESENT", int(Decimal(str(val)) * 100)) for name, val in data.items()
    }
    funds = replace(
        base_snap.funds,
        available_paise=available,
        net_paise=available,
        rms_fields=rms_fields,
        semantics=None,
    )
    return replace(base_snap, funds=funds), evidence


def test_private_review_with_statement_sources_reaches_verified_review(tmp_path):
    os.chmod(tmp_path, 0o700)
    ledger, _snap0, evidence = readiness.synthetic_demo_fixture()
    settled_cash = readiness.allocation_totals(ledger)["settled_cash_paise"]
    collateral_paise = 50_000
    gross = settled_cash + collateral_paise
    doc = _statement_doc(
        withdrawable=_inr(gross),
        component_inclusion={"collateral": "HEADLINE"},
    )
    rms = _rms_data(
        availablecash=_inr(gross),
        net=_inr(gross),
        collateral=_inr(collateral_paise),
    )
    stmt, cap = _write_pair(tmp_path, doc, rms)
    base, _ev = _demo_snapshot_with_rms(available=gross)
    merged_fields = dict(base.funds.rms_fields)
    merged_fields["collateral"] = ("PRESENT", collateral_paise)
    base_funds = replace(
        base.funds, collateral_paise=collateral_paise, rms_fields=merged_fields
    )
    base = replace(base, funds=base_funds)

    ledger_file = tmp_path / "ledger.json"
    readiness.save_ledger(ledger_file, ledger)
    before_bytes = ledger_file.read_bytes()

    result = readiness.run_private_review(
        tmp_path,
        ledger_path=ledger_file,
        now=evidence.request_time,
        funds_statement_path=stmt,
        rms_capture_path=cap,
        client_code_verifier=lambda _aid, cc: cc == CLIENT_CODE,
        snapshot_reader=_live_reader_for(base),
        market_builder=lambda **_kw: evidence,
    )
    report = result["report"]
    cash = report["cash"]["verified_cash"]
    assert cash["status"] == "VERIFIED", cash["blockers"]
    assert cash["usable_paise"] == settled_cash
    assert cash["headline_deductions_paise"] == {"collateral": collateral_paise}
    assert report["assessment_status"] == "VERIFIED_REVIEW", report["blockers"]
    assert result["ledger_loaded"] is True
    assert ledger_file.read_bytes() == before_bytes


def test_private_review_incomplete_statement_produces_blocked_report_with_checklist(
    tmp_path,
):
    os.chmod(tmp_path, 0o700)
    evidence = readiness.synthetic_demo_fixture()[2]
    doc = _statement_doc(borrowed=None, withdrawable=None)
    stmt, cap = _write_pair(tmp_path, doc)
    base = _snapshot()
    result = readiness.run_private_review(
        tmp_path,
        ledger_path=tmp_path / "absent.json",
        now=evidence.request_time,
        funds_statement_path=stmt,
        rms_capture_path=cap,
        client_code_verifier=lambda _aid, cc: cc == CLIENT_CODE,
        snapshot_reader=_live_reader_for(base),
        market_builder=lambda **_kw: evidence,
    )
    report = result["report"]
    assert report["assessment_status"] == "BLOCKED"
    assert report["cash"]["verified_cash"]["usable_paise"] is None
    assert "OPENING_LEDGER_MISSING" in report["blockers"]
    assert any("BORROWED_MISSING" in b for b in report["blockers"])
    rows = [
        item
        for item in report["evidence_checklist"]
        if item.get("check") == "statement_binding"
    ]
    assert len(rows) == 1
    row = rows[0]
    assert row["status"] == "BLOCKED"
    assert any("BORROWED_MISSING" in item["code"] for item in row["unresolved_inputs"])
    assert row["minimum_evidence"]
    text = readiness.render_report_text(report)
    assert "statement_binding" in text
    assert "Minimum dated evidence:" in text


def test_recheck_detects_file_change_between_reads(tmp_path):
    os.chmod(tmp_path, 0o700)
    ledger = readiness.synthetic_demo_fixture()[0]
    base, evidence = _demo_snapshot_with_rms()
    doc = _statement_doc()
    stmt, cap = _write_pair(tmp_path, doc)
    ledger_file = tmp_path / "ledger.json"
    readiness.save_ledger(ledger_file, ledger)

    def on_second(call_no):
        if call_no == 2:
            _write_private(
                tmp_path,
                stmt.name,
                json.dumps(dict(doc, withdrawable=_inr(BASE_PAISE - 100))),
            )

    result = readiness.run_private_review(
        tmp_path,
        ledger_path=ledger_file,
        now=evidence.request_time,
        funds_statement_path=stmt,
        rms_capture_path=cap,
        client_code_verifier=lambda _aid, cc: cc == CLIENT_CODE,
        snapshot_reader=_live_reader_for(base, calls=[], on_call=on_second),
        market_builder=lambda **_kw: evidence,
    )
    report = result["report"]
    assert report["assessment_status"] == "BLOCKED"
    assert "EVIDENCE_CHANGED_DURING_CALCULATION" in report["blockers"]
    cash = report["cash"]["verified_cash"]
    for key in (
        "usable_paise",
        "headline_buying_power_paise",
        "withdrawable_paise",
        "ceiling_paise",
    ):
        assert cash[key] is None


def test_recheck_byte_only_change_or_missing_second_file_blocks(tmp_path):
    os.chmod(tmp_path, 0o700)
    ledger = readiness.synthetic_demo_fixture()[0]
    base, evidence = _demo_snapshot_with_rms()

    for mode in ("whitespace", "deleted", "chmod", "symlink"):
        ledger_file = tmp_path / f"ledger-{mode}.json"
        readiness.save_ledger(ledger_file, ledger)
        fresh_stmt, fresh_cap = _write_pair(tmp_path, prefix=f"m-{mode}")

        def on_call(call_no, *, _fs=fresh_stmt, _fc=fresh_cap, _mode=mode):
            if call_no == 2:
                if _mode == "whitespace":
                    _write_private(
                        tmp_path, _fs.name, json.dumps(_statement_doc()) + "\n"
                    )
                elif _mode == "deleted":
                    _fs.unlink()
                elif _mode == "chmod":
                    os.chmod(_fc, 0o644)
                else:
                    _fs.unlink()
                    os.symlink(_fc, _fs)

        result = readiness.run_private_review(
            tmp_path,
            ledger_path=ledger_file,
            now=evidence.request_time,
            funds_statement_path=fresh_stmt,
            rms_capture_path=fresh_cap,
            client_code_verifier=lambda _aid, cc: cc == CLIENT_CODE,
            snapshot_reader=_live_reader_for(base, calls=[], on_call=on_call),
            market_builder=lambda **_kw: evidence,
        )
        report = result["report"]
        assert report["assessment_status"] == "BLOCKED", mode
        assert report["cash"]["verified_cash"]["usable_paise"] is None, mode
        assert "EVIDENCE_CHANGED_DURING_CALCULATION" in report["blockers"] or any(
            b.startswith("RECHECK_FAILED") for b in report["blockers"]
        ), report["blockers"]


def test_source_conflict_between_funds_evidence_and_statement_flags(tmp_path):
    os.chmod(tmp_path, 0o700)
    stmt, cap = _write_pair(tmp_path)
    legacy = _write_private(tmp_path, "v2.json", "{}")
    with pytest.raises(
        readiness.ReadinessError, match="FUNDS_EVIDENCE_SOURCE_CONFLICT"
    ):
        readiness.run_private_review(
            tmp_path,
            funds_evidence_path=legacy,
            funds_statement_path=stmt,
            rms_capture_path=cap,
            snapshot_reader=lambda *_a: _snapshot(),
        )
    with pytest.raises(
        readiness.ReadinessError, match="FUNDS_EVIDENCE_SOURCE_CONFLICT"
    ):
        readiness.run_opening_proposal(
            tmp_path,
            funds_evidence_path=legacy,
            rms_capture_path=cap,
            snapshot_reader=lambda *_a: _snapshot(),
        )


def test_independent_external_holdings_and_blockers_preserved(tmp_path):
    os.chmod(tmp_path, 0o700)
    stmt, cap = _write_pair(tmp_path)
    holdings = [
        {
            "symbol": "EXTSTOCK",
            "isin": _valid_isin(123),
            "settled_shares": 10,
            "unsettled_shares": 0,
        }
    ]
    snap = _snapshot(holdings=holdings)
    proposal = readiness.run_opening_proposal(
        tmp_path,
        opening_session="2026-12-18",
        all_holdings_external=True,
        now=OBS,
        snapshot_reader=lambda *_a: snap,
        funds_statement_path=stmt,
        rms_capture_path=cap,
        client_code_verifier=lambda _aid, cc: cc == CLIENT_CODE,
    )
    assert proposal["opening_cash_paise"] == BASE_PAISE
    assert proposal["status"] == "AWAITING_OWNER_CONFIRMATION"
    assert len(proposal["external_holdings"]) == 1
    assert proposal["external_holdings"][0]["managed_by"] == "EXTERNAL"
    assert proposal["strategy_assignments"] == []


def test_ledger_cash_mismatch_and_independent_market_blockers_preserved(tmp_path):
    os.chmod(tmp_path, 0o700)
    stmt, cap = _write_pair(tmp_path, _statement_doc(withdrawable="999999.00"))
    base, evidence = _demo_snapshot_with_rms()
    result = readiness.run_private_review(
        tmp_path,
        ledger_path=tmp_path / "missing-ledger.json",
        now=evidence.request_time,
        funds_statement_path=stmt,
        rms_capture_path=cap,
        client_code_verifier=lambda _aid, cc: cc == CLIENT_CODE,
        snapshot_reader=_live_reader_for(base),
        market_builder=lambda **_kw: evidence,
    )
    report = result["report"]
    cash = report["cash"]["verified_cash"]
    assert cash["status"] == "VERIFIED"
    assert cash["usable_paise"] == 99_999_900
    assert "OPENING_LEDGER_MISSING" in report["blockers"]


def test_reprs_and_stdout_do_not_expose_private_values(tmp_path, capsys):
    doc = _statement_doc(
        statement_reference="PRIVATE-STMT-REF-998877", client_code="PRIVCLIENT99"
    )
    rms = _rms_data(collateral="1234.56")
    stmt, cap = _write_pair(tmp_path, doc, rms)
    resolution, _info = _bind(
        stmt, cap, expected_client_code="PRIVCLIENT99", client_code_verifier=None
    )
    snap = _snapshot(rms_overrides={"collateral": 123_456})
    applied = readiness._apply_funds_evidence(snap, resolution)
    rep = repr(applied.funds) + repr(applied)
    assert (
        "PRIVATE-STMT-REF" not in rep
        and "1234" not in rep
        and "PRIVCLIENT99" not in rep
    )

    bad = _write_private(tmp_path, "bad.json", '{"schema":"secret-private-string"')
    rc = readiness.main(
        [
            "review",
            "--data-root",
            str(tmp_path),
            "--funds-statement",
            str(bad),
            "--output",
            str(tmp_path / "out"),
        ]
    )
    captured = capsys.readouterr()
    assert rc == 2
    payload = json.loads(captured.out)
    assert set(payload) == {"status", "error"}
    assert payload["status"] == "BLOCKED"
    assert "secret-private-string" not in captured.out + captured.err


# ---------------------------------------------------------------------------
# Offline packer and real CLI launch tests
# ---------------------------------------------------------------------------


def _subprocess_env(xdg: Path):
    env = dict(os.environ)
    env["XDG_CACHE_HOME"] = str(xdg)
    env["PYTHONPATH"] = ":".join(
        str(p)
        for p in (_ROOT, _ROOT / "research" / "rotation_challenger", _ROOT / "src")
    )
    return env


def test_pack_rms_capture_pure_and_cli_subprocess(tmp_path):
    raw = {
        "status": True,
        "message": "SUCCESS",
        "errorcode": "",
        "data": _rms_data(collateral="50.00"),
    }
    raw_path = _write_private(tmp_path, "raw-rms.json", json.dumps(raw))
    xdg = tmp_path / "xdg"
    xdg.mkdir(mode=0o755)
    out_path = xdg / "swing-trading-ai-assistant" / "tmp" / "packed.json"
    proc = subprocess.run(  # noqa: S603 - fixed interpreter and module entry
        [
            sys.executable,
            "-B",
            "-m",
            "research.rotation_challenger.rotation4_readiness",
            "pack-rms-capture",
            "--input",
            str(raw_path),
            "--account-id",
            ACCOUNT,
            "--retrieved-at",
            CAPTURE_TIME,
            "--client-code",
            CLIENT_CODE,
            "--output",
            str(out_path),
        ],
        cwd=_ROOT,
        env=_subprocess_env(xdg),
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    summary = json.loads(proc.stdout)
    assert summary["status"] == "PACKED"
    assert out_path.exists()
    assert (out_path.stat().st_mode & 0o777) == 0o600
    assert CLIENT_CODE not in proc.stdout

    stmt = _write_statement(
        tmp_path,
        _statement_doc(component_inclusion={"collateral": "NEITHER"}),
    )
    resolution, info = _bind(stmt, out_path)
    assert info["status"] == "BOUND"
    assert resolution["rms_component_amounts_paise"] == {"collateral": 5_000}

    outside = subprocess.run(  # noqa: S603 - fixed interpreter and module entry
        [
            sys.executable,
            "-B",
            "-m",
            "research.rotation_challenger.rotation4_readiness",
            "pack-rms-capture",
            "--input",
            str(raw_path),
            "--account-id",
            ACCOUNT,
            "--retrieved-at",
            CAPTURE_TIME,
            "--output",
            str(tmp_path / "outside.json"),
        ],
        cwd=_ROOT,
        env=_subprocess_env(xdg),
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert outside.returncode == 2
    assert json.loads(outside.stdout)["status"] == "BLOCKED"
    assert not (tmp_path / "outside.json").exists()

    bad_raw = dict(raw, status=False)
    bad_path = _write_private(tmp_path, "bad-raw.json", json.dumps(bad_raw))
    with pytest.raises(
        readiness.ReadinessError, match="FUNDS_RMS_CAPTURE_RESPONSE_INVALID"
    ):
        readiness.pack_rms_capture(
            bad_path,
            account_id=ACCOUNT,
            retrieved_at=CAPTURE_TIME,
            output_path=out_path,
        )


def test_cli_mutual_exclusion_real_subprocess(tmp_path):
    stmt = _write_statement(tmp_path)
    legacy = _write_private(tmp_path, "v2.json", "{}")
    xdg = tmp_path / "xdg2"
    xdg.mkdir(mode=0o755)
    proc = subprocess.run(  # noqa: S603 - fixed interpreter and module entry
        [
            sys.executable,
            "-B",
            "-m",
            "research.rotation_challenger.rotation4_readiness",
            "review",
            "--data-root",
            str(tmp_path),
            "--funds-evidence",
            str(legacy),
            "--funds-statement",
            str(stmt),
        ],
        cwd=_ROOT,
        env=_subprocess_env(xdg),
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert proc.returncode == 2
    payload = json.loads(proc.stdout)
    assert payload == {"status": "BLOCKED", "error": "FUNDS_EVIDENCE_SOURCE_CONFLICT"}


def test_cli_review_writes_private_report_and_checklist_via_main(
    tmp_path, monkeypatch, capsys
):
    os.chmod(tmp_path, 0o700)
    xdg = tmp_path / "xdg-main"
    xdg.mkdir(mode=0o755)
    monkeypatch.setenv("XDG_CACHE_HOME", str(xdg))
    stmt, cap = _write_pair(tmp_path, _statement_doc(borrowed=None))
    base = _snapshot()
    evidence = readiness.synthetic_demo_fixture()[2]

    real_review = readiness.run_private_review

    def wrapped(root, **kwargs):
        kwargs["snapshot_reader"] = _live_reader_for(base)
        kwargs["market_builder"] = lambda **_kw: evidence
        return real_review(root, **kwargs)

    monkeypatch.setattr(readiness, "run_private_review", wrapped)
    out_dir = xdg / "swing-trading-ai-assistant" / "tmp" / "review-out"
    rc = readiness.main(
        [
            "review",
            "--data-root",
            str(tmp_path),
            "--requested-at",
            evidence.request_time.isoformat(),
            "--funds-statement",
            str(stmt),
            "--rms-capture",
            str(cap),
            "--output",
            str(out_dir),
        ]
    )
    captured = capsys.readouterr()
    assert rc == 0
    summary = json.loads(captured.out)
    assert summary["status"] == "BLOCKED"
    assert any("BORROWED_MISSING" in b for b in summary["blockers"])
    report_json = Path(summary["json"])
    assert report_json.exists()
    assert (report_json.stat().st_mode & 0o777) == 0o600
    report = json.loads(report_json.read_text())
    assert report["cash"]["verified_cash"]["usable_paise"] is None
    assert "Minimum dated evidence:" in Path(summary["text"]).read_text()
    assert CLIENT_CODE not in captured.out
    assert "synthetic-stmt-2026-12-18" not in captured.out
    assert "1000000.00" not in captured.out
