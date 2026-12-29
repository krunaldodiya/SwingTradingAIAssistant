"""Phase 1.2c owner-attested usable cash and simplified readiness tests (synthetic only)."""

from __future__ import annotations

import hashlib
import json
import os
import sys
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "research" / "rotation_challenger"))

import rotation4_readiness as readiness  # noqa: E402

IST = ZoneInfo("Asia/Kolkata")
OPENING = "2026-12-24"
OBSERVED = datetime(2026, 12, 24, 15, 45, tzinfo=IST)
NOW = datetime(2026, 12, 24, 16, 0, tzinfo=IST)
ATTESTED_AT = "2026-12-24T15:30:00+05:30"
ACCOUNT = "synthetic-account"
TOTAL_CASH = 100_000_000
BASE_GUARD_FIELDS = (
    "availableintradaypayin",
    "availablelimitmargin",
    "collateral",
    "m2mrealized",
    "m2munrealized",
    "utiliseddebits",
)
NULLABLE_GUARD_FIELDS = (
    "utilisedspan",
    "utilisedoptionpremium",
    "utilisedholdingsales",
    "utilisedexposure",
    "utilisedturnover",
)
LEGACY_FUNDS_STATE_DIGEST = (
    "88fbd5f68de51c689e2f4bfa502daeb767c923b093518797ee4cb9f7f9b7bd76"
)
LEGACY_SNAPSHOT_DIGEST = (
    "f60f25e996bf2cfeff20c7b108aec27c8ff5b112dea3de4f64052240d9727aba"
)
LEGACY_SNAPSHOT_STATE_DIGEST = (
    "2511c2b668b240e87fa70c7b343b089893295dcd9c9759c7b987d1151ab6ce5f"
)


def _valid_isin(index: int) -> str:
    for check in "0123456789":
        code = f"INE{index:04X}A010{check}"
        if readiness.valid_isin(code):
            return code
    raise AssertionError("no valid synthetic ISIN")


SYMBOLS = [
    "RELIANCE",
    "TCS",
    "INFY",
    "HDFCBANK",
    "ICICIBANK",
    "SBIN",
    "ITC",
    "LT",
    "BHARTIARTL",
    "AXISBANK",
    "HINDUNILVR",
    "KOTAKBANK",
]
INDUSTRIES = [
    "Energy",
    "IT",
    "IT",
    "Bank",
    "Bank",
    "Financial",
    "FMCG",
    "Infra",
    "Telecom",
    "Auto",
    "FMCG",
    "Power",
]
SECURITIES = {
    symbol: readiness.Security(
        symbol=symbol,
        isin=_valid_isin(index + 1),
        industry=INDUSTRIES[index],
    )
    for index, symbol in enumerate(SYMBOLS)
}
RANKING = tuple(SYMBOLS)
SHORTLIST = tuple(
    readiness.rotation.choose(
        list(RANKING), {s: v.industry for s, v in SECURITIES.items()}
    )
)
HOLDING = SYMBOLS[0]
OFF_LIST = SYMBOLS[10]
EXTERNAL = SYMBOLS[11]
assert len(SHORTLIST) == 10
assert HOLDING in SHORTLIST and OFF_LIST not in SHORTLIST and EXTERNAL not in SHORTLIST


def _attestation_doc(**overrides):
    document = {
        "schema": "rotation4-owner-attestation@v1",
        "account_id": ACCOUNT,
        "confirmed_by": "synthetic-owner",
        "attested_at": ATTESTED_AT,
        "reference": "synthetic-owner-attestation-1",
        "cash_reserve_bps": 500,
        "attested_utilised_payout_paise": 0,
        "accept_null_utilised_as_zero": True,
        "accept_warning_only_action_coverage": True,
    }
    document.update(overrides)
    return document


def _write_owner_private(
    tmp_path,
    document=None,
    *,
    raw=None,
    name="owner-attestation.json",
    mode=0o600,
):
    path = tmp_path / name
    if raw is not None:
        path.write_bytes(raw)
    elif isinstance(document, str):
        path.write_text(document, encoding="utf-8")
    else:
        path.write_text(json.dumps(document), encoding="utf-8")
    os.chmod(path, mode)
    return path


def _owner_doc(tmp_path, **overrides):
    path = _write_owner_private(tmp_path, _attestation_doc(**overrides))
    return readiness._load_owner_attestation(path, now=NOW)


def _rms_fields(available=TOTAL_CASH, net=None, payout=0, overrides=None):
    net = available if net is None else net
    fields = dict.fromkeys(readiness._RMS_FIELD_NAMES, ("PRESENT", 0))
    fields["availablecash"] = ("PRESENT", available)
    fields["net"] = ("PRESENT", net)
    fields["utilisedpayout"] = ("PRESENT", payout)
    for field, entry in (overrides or {}).items():
        fields[field] = entry
    return fields


def _raw_funds(
    *,
    available=TOTAL_CASH,
    net=None,
    payout=0,
    rms_fields=None,
    overrides=None,
):
    net = available if net is None else net
    fields = (
        _rms_fields(
            available,
            net,
            payout,
            {
                "utilisedspan": ("NULL", None),
                "utilisedoptionpremium": ("MISSING", None),
                "utilisedholdingsales": ("BLANK", None),
                "utilisedexposure": ("NULL", None),
                "utilisedturnover": ("BLANK", None),
            },
        )
        if rms_fields is None
        else rms_fields
    )
    funds = readiness.FundsSnapshot(
        provider_status="OK",
        available_paise=available,
        net_paise=net,
        utilised_payout_paise=payout,
        payout_status="NONE" if payout == 0 else "UNKNOWN",
        payout_resolved=False,
        payout_reference=None,
        semantics=None,
        observed_at=OBSERVED.isoformat(),
        statement_reference="raw-statement",
        withdrawable_paise=None,
        component_inclusion=None,
        component_attested_paise=None,
        rms_fields=fields,
    )
    return replace(funds, **(overrides or {}))


def _holdings_rows():
    return [
        {
            "symbol": HOLDING,
            "isin": SECURITIES[HOLDING].isin,
            "settled_shares": 20,
            "unsettled_shares": 0,
        },
        {
            "symbol": OFF_LIST,
            "isin": SECURITIES[OFF_LIST].isin,
            "settled_shares": 5,
            "unsettled_shares": 0,
        },
        {
            "symbol": EXTERNAL,
            "isin": SECURITIES[EXTERNAL].isin,
            "settled_shares": 7,
            "unsettled_shares": 0,
        },
    ]


def _empty(status="CONFIRMED_EMPTY"):
    return readiness.SectionRead(status=status)


def _raw_snapshot(
    *,
    available=TOTAL_CASH,
    net=None,
    payout=0,
    observed=OBSERVED,
    account_id=ACCOUNT,
    positions_rows=(),
    rms_fields=None,
    funds_overrides=None,
    holdings_rows=None,
    gtts_rows=(),
    gtts_section=None,
    orders_rows=(),
):
    funds = _raw_funds(
        available=available,
        net=net,
        payout=payout,
        rms_fields=rms_fields,
        overrides={"observed_at": observed.isoformat(), **(funds_overrides or {})},
    )
    positions = (
        _empty()
        if not positions_rows
        else readiness.SectionRead(status="OK", rows=tuple(positions_rows))
    )
    gtts = (
        gtts_section
        if gtts_section is not None
        else _empty()
        if not gtts_rows
        else readiness.SectionRead(status="OK", rows=tuple(gtts_rows))
    )
    orders = (
        _empty()
        if not orders_rows
        else readiness.SectionRead(status="OK", rows=tuple(orders_rows))
    )
    return readiness.BrokerSnapshot(
        account_id=account_id,
        observed_at=observed,
        funds=funds,
        holdings=readiness.SectionRead(
            status="OK",
            rows=tuple(_holdings_rows() if holdings_rows is None else holdings_rows),
        ),
        positions=positions,
        orders=orders,
        trades=_empty(),
        gtts=gtts,
    )


def _gtt_row(rule_id="gtt-rule-1", status="", **overrides):
    row = {
        "rule_id": rule_id,
        "symbol": EXTERNAL,
        "exchange": "NSE",
        "symbol_token": "token-ext",
        "side": "SELL",
        "product_type": "DELIVERY",
        "gtt_type": "SINGLE",
        "status": status,
        "quantity": 7,
        "disclosed_quantity": 0,
        "price_paise": 20_000,
        "trigger_price_paise": 19_000,
        "reported_at": "2026-12-24T15:20:00+05:30",
    }
    row.update(overrides)
    return row


def _transform(raw, document):
    return readiness._apply_owner_attestation(raw, document)


def _strict_funds(**overrides):
    base = {
        "provider_status": "OK",
        "available_paise": TOTAL_CASH,
        "net_paise": TOTAL_CASH,
        "utilised_payout_paise": 0,
        "payout_status": "NONE",
        "semantics": {
            "available_includes_unsettled_credits": False,
            "available_includes_blocked": False,
            "available_includes_reservations": False,
            "available_includes_borrowings": False,
            "available_includes_collateral": False,
        },
        "withdrawable_paise": TOTAL_CASH,
        "observed_at": OBSERVED.isoformat(),
        "statement_reference": "strict-statement-1",
    }
    base.update(overrides)
    return readiness.FundsSnapshot(**base)


def _strict_snapshot(**overrides):
    kwargs = {
        "account_id": ACCOUNT,
        "observed_at": OBSERVED,
        "funds": _strict_funds(),
        "holdings": readiness.SectionRead(status="OK", rows=tuple(_holdings_rows())),
        "positions": _empty(),
        "orders": _empty(),
        "trades": _empty(),
        "gtts": _empty(),
    }
    kwargs.update(overrides)
    return readiness.BrokerSnapshot(**kwargs)


def _action_checks(symbols=None, *, coverage="VERIFIED", warnings=(), **overrides):
    return {
        symbol: readiness.ActionCheck(
            symbol=symbol,
            isin=SECURITIES[symbol].isin,
            coverage=coverage,
            checked_through=OPENING,
            warnings=tuple(warnings),
            **overrides,
        )
        for symbol in (symbols or SYMBOLS)
    }


def _returns(elevated=True):
    values = [0.01 if i % 2 else -0.009 for i in range(232)]
    values.extend((0.06 if i % 2 else -0.06) for i in range(20))
    if not elevated:
        values = [0.01] * 252
    return tuple(values)


def _scan(
    *,
    session=OPENING,
    breadth=60.0,
    median=0.0,
    returns=None,
    returns_stress=None,
    action_checks=None,
    shortlist=None,
    liquidity=10_000_000_000,
    closes=None,
):
    chosen = tuple(shortlist or SHORTLIST)
    close_map = closes or {
        symbol: (index + 1) * 10_000 for index, symbol in enumerate(SYMBOLS)
    }
    standard_returns = tuple(returns if returns is not None else _returns())
    stress_returns = (
        tuple(returns_stress) if returns_stress is not None else standard_returns
    )
    sessions_standard = readiness._reference_sessions(session, len(standard_returns))
    sessions_stress = readiness._reference_sessions(session, len(stress_returns))
    return readiness.SessionScan(
        session=session,
        receipt="receipt-" + session,
        ranking=RANKING,
        shortlist=chosen,
        securities=SECURITIES,
        closes_paise=close_map,
        breadth_pct=breadth,
        median_pct=median,
        reference_history={
            "25": readiness.ReferenceHistory(
                extra_bps=0,
                sessions=sessions_standard,
                returns=standard_returns,
                account_receipt="synthetic-reference-receipt-25",
            ),
            "50": readiness.ReferenceHistory(
                extra_bps=25,
                sessions=sessions_stress,
                returns=stress_returns,
                account_receipt="synthetic-reference-receipt-50",
            ),
        },
        liquidity_reference_paise=dict.fromkeys(SYMBOLS, liquidity),
        action_checks=action_checks if action_checks is not None else _action_checks(),
        calendar_verified=True,
    )


def _evidence(
    *,
    request_time=NOW,
    state="AFTER_CLOSE",
    scan=None,
    scans=None,
    quotes=None,
    calendar_verified=True,
    current_open=None,
    current_close=None,
    quote_error=None,
    exchange_sessions=None,
    latest_completed_session=OPENING,
):
    scan = scan or _scan()
    chosen_scans = scans if scans is not None else {OPENING: scan}
    if exchange_sessions is None:
        sessions = set(chosen_scans)
        for scan_obj in chosen_scans.values():
            for history in scan_obj.reference_history.values():
                sessions.update(history.sessions)
        exchange_sessions = tuple(sorted(sessions)) or (OPENING,)
    return readiness.MarketEvidence(
        request_time=request_time,
        market_state=state,
        calendar_verified=calendar_verified,
        latest_completed_session=latest_completed_session,
        current_session_open=current_open,
        current_session_close=current_close,
        scans=chosen_scans,
        quotes=quotes if quotes is not None else {},
        quote_provider_error=quote_error,
        exchange_sessions=exchange_sessions,
    )


def _strict_proposal():
    return readiness.propose_opening_inventory(
        account_id=ACCOUNT,
        opening_session=OPENING,
        snapshot=_strict_snapshot(),
        strategy_assignments=[
            {
                "lot_id": "open-1",
                "symbol": HOLDING,
                "isin": SECURITIES[HOLDING].isin,
                "allocation": "0",
                "shares": 20,
            },
            {
                "lot_id": "open-2",
                "symbol": OFF_LIST,
                "isin": SECURITIES[OFF_LIST].isin,
                "allocation": "0",
                "shares": 5,
            },
        ],
        external_holdings=[
            {
                "lot_id": "ext-1",
                "symbol": EXTERNAL,
                "isin": SECURITIES[EXTERNAL].isin,
                "shares": 7,
                "source_receipt": "manual-statement-1",
            }
        ],
        source_receipts=["statement-receipt-1"],
    )


def _strict_ledger(tmp_path):
    proposal = _strict_proposal()
    assert proposal["status"] == "AWAITING_OWNER_CONFIRMATION"
    path = tmp_path / "strict-ledger.json"
    ledger = readiness.initialize_ledger(
        proposal,
        readiness.Confirmation(
            approved=True,
            proposal_digest=proposal["proposal_digest"],
            confirmed_by="synthetic-owner",
            confirmed_at=datetime(2026, 12, 24, 16, 0, tzinfo=IST),
            reference="confirmation-1",
        ),
        path=path,
    )
    return ledger, path


def _proposal_file(tmp_path, proposal):
    path = tmp_path / "opening-proposal.json"
    path.write_text(json.dumps(proposal), encoding="utf-8")
    os.chmod(path, 0o600)
    return path


def _owner_setup(
    tmp_path,
    *,
    doc_overrides=None,
    available=TOTAL_CASH,
    net=None,
    payout=0,
    gtts_rows=(),
):
    root = tmp_path / "data"
    root.mkdir(mode=0o700, exist_ok=True)
    owner_path = _write_owner_private(
        tmp_path, _attestation_doc(**(doc_overrides or {}))
    )
    reader = lambda _root, _obs, _expected: _raw_snapshot(  # noqa: E731
        available=available, net=net, payout=payout, gtts_rows=gtts_rows
    )
    proposal = readiness.run_opening_proposal(
        root,
        opening_session=OPENING,
        all_holdings_external=True,
        now=NOW,
        owner_attestation_path=owner_path,
        snapshot_reader=reader,
    )
    assert proposal["status"] == "AWAITING_OWNER_CONFIRMATION"
    proposal_path = _proposal_file(tmp_path, proposal)
    ledger_path = root / "rotation4-readiness" / "ledger.json"
    initialized = readiness.initialize_private_ledger(
        proposal_path=proposal_path,
        proposal_digest=proposal["proposal_digest"],
        confirmed_by="synthetic-owner",
        reference="owner-confirmation-1",
        ledger_path=ledger_path,
        confirmed_at=datetime(2026, 12, 24, 16, 5, tzinfo=IST),
    )
    assert initialized["status"] == "LEDGER_INITIALIZED"
    return {
        "root": root,
        "owner_path": owner_path,
        "reader": reader,
        "proposal": proposal,
        "ledger_path": ledger_path,
        "ledger": readiness.load_ledger(ledger_path),
    }


def _legacy_snapshot():
    funds = readiness.FundsSnapshot(
        provider_status="OK",
        available_paise=TOTAL_CASH,
        net_paise=TOTAL_CASH,
        utilised_payout_paise=0,
        payout_status="NONE",
        payout_resolved=False,
        payout_reference=None,
        semantics=None,
        observed_at=OBSERVED.isoformat(),
        statement_reference="synthetic-statement",
        withdrawable_paise=TOTAL_CASH,
        component_inclusion={},
        component_attested_paise=None,
        rms_fields=dict.fromkeys(readiness._RMS_FIELD_NAMES, ("PRESENT", 0)),
    )
    return readiness.BrokerSnapshot(
        account_id=ACCOUNT,
        observed_at=OBSERVED,
        funds=funds,
        holdings=_empty(),
        positions=_empty(),
        orders=_empty(),
        trades=_empty(),
        gtts=_empty(),
    )


# ---------------------------------------------------------------------------
# Private owner attestation loader and schema safety
# ---------------------------------------------------------------------------


def test_owner_attestation_loader_valid_and_digest(tmp_path):
    path = _write_owner_private(tmp_path, _attestation_doc())
    raw = path.read_bytes()
    loaded = readiness._load_owner_attestation(path, now=NOW)
    assert loaded["schema"] == "rotation4-owner-attestation@v1"
    assert loaded["account_id"] == ACCOUNT
    assert loaded["confirmed_by"] == "synthetic-owner"
    assert loaded["attested_at"] == ATTESTED_AT
    assert loaded["reference"] == "synthetic-owner-attestation-1"
    assert loaded["cash_reserve_bps"] == 500
    assert loaded["attested_utilised_payout_paise"] == 0
    assert loaded["accept_null_utilised_as_zero"] is True
    assert loaded["accept_warning_only_action_coverage"] is True
    assert loaded["digest"] == hashlib.sha256(raw).hexdigest()


@pytest.mark.parametrize(
    "overrides",
    [
        {"cash_reserve_bps": 0},
        {"cash_reserve_bps": 9999},
        {"attested_utilised_payout_paise": 0},
        {"attested_utilised_payout_paise": 10**14},
        {"confirmed_by": "a"},
        {"confirmed_by": "x" * 200},
        {"reference": "r"},
        {"reference": "r" * 200},
        {"attested_at": "2020-01-01T00:00:00+05:30"},
        {"attested_at": (NOW + timedelta(seconds=1)).isoformat()},
    ],
)
def test_owner_attestation_accepts_boundaries_and_reusable_dates(tmp_path, overrides):
    path = _write_owner_private(tmp_path, _attestation_doc(**overrides))
    loaded = readiness._load_owner_attestation(path, now=NOW)
    for key, value in overrides.items():
        assert loaded[key] == value


@pytest.mark.parametrize(
    "overrides",
    [
        {"schema": "rotation4-owner-attestation@v2"},
        {"account_id": ""},
        {"account_id": "Upper"},
        {"account_id": "-leading"},
        {"account_id": "under_score"},
        {"account_id": "a" * 64},
        {"account_id": 123},
        {"confirmed_by": ""},
        {"confirmed_by": " padded"},
        {"confirmed_by": "padded "},
        {"confirmed_by": "x" * 201},
        {"confirmed_by": "line\nbreak"},
        {"confirmed_by": 123},
        {"reference": ""},
        {"reference": " padded"},
        {"reference": "padded "},
        {"reference": "r" * 201},
        {"reference": "bad\x01ref"},
        {"reference": None},
        {"attested_at": "2026-12-24T15:30:00"},
        {"attested_at": "2026-12-24"},
        {"attested_at": (NOW + timedelta(seconds=2)).isoformat()},
        {"attested_at": "not-a-time"},
        {"attested_at": 123},
        {"cash_reserve_bps": -1},
        {"cash_reserve_bps": 10000},
        {"cash_reserve_bps": "500"},
        {"cash_reserve_bps": 500.0},
        {"cash_reserve_bps": True},
        {"cash_reserve_bps": None},
        {"attested_utilised_payout_paise": -1},
        {"attested_utilised_payout_paise": 10**14 + 1},
        {"attested_utilised_payout_paise": "0"},
        {"attested_utilised_payout_paise": 0.0},
        {"attested_utilised_payout_paise": True},
        {"accept_null_utilised_as_zero": False},
        {"accept_null_utilised_as_zero": 1},
        {"accept_null_utilised_as_zero": "true"},
        {"accept_warning_only_action_coverage": False},
        {"accept_warning_only_action_coverage": 1},
        {"accept_warning_only_action_coverage": "true"},
    ],
)
def test_owner_attestation_rejects_invalid_values(tmp_path, overrides):
    path = _write_owner_private(tmp_path, _attestation_doc(**overrides))
    with pytest.raises(readiness.ReadinessError) as excinfo:
        readiness._load_owner_attestation(path, now=NOW)
    assert excinfo.value.code == "OWNER_ATTESTATION_INVALID"
    assert str(excinfo.value) == "OWNER_ATTESTATION_INVALID"


@pytest.mark.parametrize(
    "raw",
    [
        b'{"schema":"rotation4-owner-attestation@v1","schema":"rotation4-owner-attestation@v1"}',
        b'{"schema":"rotation4-owner-attestation@v1","cash_reserve_bps":NaN}',
        b'{"schema":"rotation4-owner-attestation@v1","cash_reserve_bps":Infinity}',
        b'{"schema":"rotation4-owner-attestation@v1","cash_reserve_bps":-Infinity}',
        b'{"schema":"rotation4-owner-attestation@v1"',
        b"[]",
        b'"text"',
        b'{"schema":"rotation4-owner-attestation@v1","reference":"x\x00y"}',
        b'{"schema":"rotation4-owner-attestation@v1","reference":"\xff"}',
    ],
)
def test_owner_attestation_strict_json_errors(tmp_path, raw):
    path = _write_owner_private(tmp_path, raw=raw)
    with pytest.raises(readiness.ReadinessError) as excinfo:
        readiness._load_owner_attestation(path, now=NOW)
    assert excinfo.value.code == "OWNER_ATTESTATION_INVALID"
    assert str(excinfo.value) == "OWNER_ATTESTATION_INVALID"


def test_owner_attestation_exact_keys_and_schema(tmp_path):
    base = _attestation_doc()
    missing = dict(base)
    missing.pop("reference")
    extra = {**base, "extra": "value"}
    for index, document in enumerate((missing, extra)):
        path = _write_owner_private(tmp_path, document, name=f"bad-keys-{index}.json")
        with pytest.raises(readiness.ReadinessError) as excinfo:
            readiness._load_owner_attestation(path, now=NOW)
        assert excinfo.value.code == "OWNER_ATTESTATION_INVALID"


@pytest.mark.parametrize("mode", [0o644, 0o640, 0o666, 0o604, 0o400])
def test_owner_attestation_private_mode_required(tmp_path, mode):
    sentinel = "SECRET-REFERENCE-VALUE"
    path = _write_owner_private(
        tmp_path,
        _attestation_doc(reference=sentinel),
        mode=mode,
        name="secret-mode-file.json",
    )
    with pytest.raises(readiness.ReadinessError) as excinfo:
        readiness._load_owner_attestation(path, now=NOW)
    assert excinfo.value.code == "OWNER_ATTESTATION_UNSAFE"
    assert str(excinfo.value) == "OWNER_ATTESTATION_UNSAFE"
    assert sentinel not in str(excinfo.value)
    assert "secret-mode-file" not in str(excinfo.value)


def test_owner_attestation_rejects_symlink_hardlink_dotdot_oversize_and_missing(
    tmp_path,
):
    target = _write_owner_private(tmp_path, _attestation_doc(), name="real.json")
    leaf = tmp_path / "leaf-link.json"
    os.symlink(target, leaf)
    with pytest.raises(readiness.ReadinessError) as leaf_exc:
        readiness._load_owner_attestation(leaf, now=NOW)
    assert leaf_exc.value.code == "OWNER_ATTESTATION_UNSAFE"

    subdir = tmp_path / "real-dir"
    subdir.mkdir(mode=0o700)
    inner = subdir / "owner.json"
    os.rename(target, inner)
    dir_link = tmp_path / "dir-link"
    os.symlink(subdir, dir_link)
    with pytest.raises(readiness.ReadinessError) as parent_exc:
        readiness._load_owner_attestation(dir_link / "owner.json", now=NOW)
    assert parent_exc.value.code == "OWNER_ATTESTATION_UNSAFE"

    os.rename(inner, target)
    os.link(target, tmp_path / "hardlink.json")
    with pytest.raises(readiness.ReadinessError) as hard_exc:
        readiness._load_owner_attestation(target, now=NOW)
    assert hard_exc.value.code == "OWNER_ATTESTATION_UNSAFE"
    os.unlink(tmp_path / "hardlink.json")

    with pytest.raises(readiness.ReadinessError) as dotdot_exc:
        readiness._load_owner_attestation(
            tmp_path / "sub" / ".." / "real.json", now=NOW
        )
    assert dotdot_exc.value.code == "OWNER_ATTESTATION_UNSAFE"

    big = tmp_path / "big.json"
    big.write_bytes(b"{" + b" " * 2_000_000 + b"}")
    os.chmod(big, 0o600)
    with pytest.raises(readiness.ReadinessError) as big_exc:
        readiness._load_owner_attestation(big, now=NOW)
    assert big_exc.value.code == "OWNER_ATTESTATION_UNSAFE"

    with pytest.raises(readiness.ReadinessError) as missing_exc:
        readiness._load_owner_attestation(tmp_path / "missing.json", now=NOW)
    assert missing_exc.value.code == "OWNER_ATTESTATION_UNSAFE"

    with pytest.raises(readiness.ReadinessError) as directory_exc:
        readiness._load_owner_attestation(tmp_path, now=NOW)
    assert directory_exc.value.code == "OWNER_ATTESTATION_UNSAFE"


def test_owner_attestation_errors_do_not_leak_private_values_or_paths(tmp_path):
    sentinel_path = tmp_path / "SECRET-PATH-NAME"
    sentinel_path.mkdir(mode=0o700)
    path = _write_owner_private(
        sentinel_path,
        _attestation_doc(
            confirmed_by="SECRET-OWNER-NAME",
            reference="SECRET-REFERENCE",
            cash_reserve_bps=-7,
        ),
        name="SECRET-FILE-NAME.json",
    )
    with pytest.raises(readiness.ReadinessError) as excinfo:
        readiness._load_owner_attestation(path, now=NOW)
    text = str(excinfo.value) + repr(excinfo.value)
    for sentinel in (
        "SECRET-OWNER-NAME",
        "SECRET-REFERENCE",
        "SECRET-PATH-NAME",
        "SECRET-FILE-NAME",
        "cash_reserve_bps",
    ):
        assert sentinel not in text


# ---------------------------------------------------------------------------
# Effective live-funds transform and delivery-cash verification
# ---------------------------------------------------------------------------


def test_transform_success_500bps_and_verify_delivery_cash(tmp_path):
    raw = _raw_snapshot()
    document = _owner_doc(tmp_path)
    transformed = _transform(raw, document)
    assert raw.funds.withdrawable_paise is None
    assert raw.funds.rms_fields["utilisedspan"] == ("NULL", None)
    assert transformed.funds.withdrawable_paise == 95_000_000
    assert transformed.funds.component_inclusion == {}
    assert transformed.funds.component_attested_paise is None
    assert transformed.funds.payout_status == "NONE"
    assert transformed.funds.payout_resolved is False
    assert transformed.funds.payout_reference is None
    assert transformed.funds.statement_reference == document["reference"]
    assert transformed.funds.statement_date is None
    assert transformed.funds.semantics is None
    assert transformed.funds.evidence_schema is None
    assert transformed.funds.evidence_errors == ()
    assert transformed.funds.available_paise == TOTAL_CASH
    assert transformed.funds.net_paise == TOTAL_CASH
    assert transformed.funds.utilised_payout_paise == 0
    for field in NULLABLE_GUARD_FIELDS:
        assert transformed.funds.rms_fields[field] == ("PRESENT", 0)
    for field in BASE_GUARD_FIELDS:
        assert transformed.funds.rms_fields[field] == ("PRESENT", 0)
    assert transformed.funds.owner_attestation is True
    assert transformed.funds.owner_attestation_reference == document["reference"]
    assert transformed.funds.owner_attestation_digest == document["digest"]
    assert transformed.funds.owner_attestation_reserve_bps == 500
    assert transformed.funds.owner_attestation_attested_at == ATTESTED_AT
    assert transformed.state_digest() != raw.state_digest()
    cash = readiness.verify_delivery_cash(transformed.funds)
    assert cash["status"] == "VERIFIED"
    assert cash["blockers"] == []
    assert cash["usable_paise"] == 95_000_000
    assert cash["ceiling_paise"] == TOTAL_CASH
    assert cash["headline_buying_power_paise"] == TOTAL_CASH
    assert cash["withdrawable_paise"] == 95_000_000
    assert cash["headline_deductions_paise"] == {}


@pytest.mark.parametrize(
    ("available", "net", "bps", "expected_reserve", "expected_usable"),
    [
        (100_003, 100_003, 500, 5_001, 95_002),
        (100_001, 80_000, 500, 4_000, 76_000),
        (99, 1_000, 1, 1, 98),
        (10_000, 10_000, 9_999, 9_999, 1),
        (100_000_000, 100_000_000, 0, 0, 100_000_000),
    ],
)
def test_transform_reserve_rounding_and_boundaries(
    tmp_path, available, net, bps, expected_reserve, expected_usable
):
    document = _owner_doc(tmp_path, cash_reserve_bps=bps)
    transformed = _transform(_raw_snapshot(available=available, net=net), document)
    ceiling = min(available, net)
    assert expected_reserve == (ceiling * bps + 9_999) // 10_000
    assert (
        transformed.funds.withdrawable_paise
        == ceiling - expected_reserve
        == expected_usable
    )
    cash = readiness.verify_delivery_cash(transformed.funds)
    assert cash["blockers"] == []
    assert cash["usable_paise"] == expected_usable
    assert cash["ceiling_paise"] == ceiling


@pytest.mark.parametrize("field", NULLABLE_GUARD_FIELDS)
@pytest.mark.parametrize(
    "entry",
    [("NULL", None), ("MISSING", None), ("BLANK", None), ("PRESENT", 0)],
)
def test_transform_nullable_variants_normalize_to_present_zero(tmp_path, field, entry):
    raw = _raw_snapshot(rms_fields=_rms_fields(overrides={field: entry}))
    transformed = _transform(raw, _owner_doc(tmp_path))
    assert transformed.funds.rms_fields[field] == ("PRESENT", 0)
    assert transformed.funds.withdrawable_paise == 95_000_000
    assert readiness.verify_delivery_cash(transformed.funds)["blockers"] == []


@pytest.mark.parametrize("field", BASE_GUARD_FIELDS)
@pytest.mark.parametrize(
    "entry",
    [
        ("PRESENT", 1),
        ("PRESENT", -1),
        ("NULL", None),
        ("BLANK", None),
        ("MISSING", None),
        ("INVALID", 0),
    ],
)
def test_transform_base_guard_failures_leave_raw_unnormalized(tmp_path, field, entry):
    raw = _raw_snapshot(rms_fields=_rms_fields(overrides={field: entry}))
    document = _owner_doc(tmp_path)
    transformed = _transform(raw, document)
    assert transformed.funds.rms_fields == raw.funds.rms_fields
    assert transformed.funds.withdrawable_paise is None
    assert transformed.funds.component_inclusion is None
    assert transformed.funds.statement_reference == "raw-statement"
    assert transformed.funds.owner_attestation is False
    assert transformed.funds.owner_attestation_digest == document["digest"]
    raw_blockers = set(readiness.verify_delivery_cash(raw.funds)["blockers"])
    blockers = set(readiness.verify_delivery_cash(transformed.funds)["blockers"])
    assert "OWNER_ATTESTATION_GUARD_FAILED" in blockers
    assert raw_blockers <= blockers


@pytest.mark.parametrize("field", NULLABLE_GUARD_FIELDS)
@pytest.mark.parametrize(
    "entry",
    [
        ("PRESENT", 1),
        ("PRESENT", -1),
        ("PRESENT", None),
        ("PRESENT", "0"),
        ("PRESENT", 0.0),
        ("INVALID", 0),
        ("BOGUS", 0),
        ("PRESENT",),
        None,
    ],
)
def test_transform_nullable_invalid_entries_guard_failed(tmp_path, field, entry):
    raw = _raw_snapshot(rms_fields=_rms_fields(overrides={field: entry}))
    transformed = _transform(raw, _owner_doc(tmp_path))
    assert transformed.funds.rms_fields == raw.funds.rms_fields
    assert transformed.funds.withdrawable_paise is None
    assert (
        "OWNER_ATTESTATION_GUARD_FAILED"
        in readiness.verify_delivery_cash(transformed.funds)["blockers"]
    )


@pytest.mark.parametrize(
    "rms_fields",
    [
        "not-a-mapping",
        {
            field: ("PRESENT", 0)
            for field in readiness._RMS_FIELD_NAMES
            if field != "collateral"
        },
        {
            **dict.fromkeys(readiness._RMS_FIELD_NAMES, ("PRESENT", 0)),
            "extra": ("PRESENT", 0),
        },
        {
            **dict.fromkeys(readiness._RMS_FIELD_NAMES, ("PRESENT", 0)),
            "utiliseddebits": ["PRESENT", 0],
        },
    ],
)
def test_transform_rms_mapping_guard_failures(tmp_path, rms_fields):
    raw = _raw_snapshot(rms_fields=rms_fields)
    transformed = _transform(raw, _owner_doc(tmp_path))
    assert transformed.funds.rms_fields == raw.funds.rms_fields
    assert transformed.funds.withdrawable_paise is None
    assert (
        "OWNER_ATTESTATION_GUARD_FAILED"
        in readiness.verify_delivery_cash(transformed.funds)["blockers"]
    )


def test_transform_missing_rms_fields_guard_failed(tmp_path):
    raw = _raw_snapshot()
    raw = replace(raw, funds=replace(raw.funds, rms_fields=None))
    transformed = _transform(raw, _owner_doc(tmp_path))
    assert transformed.funds.rms_fields is None
    assert transformed.funds.withdrawable_paise is None
    assert (
        "OWNER_ATTESTATION_GUARD_FAILED"
        in readiness.verify_delivery_cash(transformed.funds)["blockers"]
    )


@pytest.mark.parametrize(
    "positions_rows",
    [
        ({"symbol": "X", "quantity": 1, "exchange": "NSE"},),
        ({"symbol": "X", "quantity": -1, "exchange": "NSE"},),
        ({"symbol": "X", "quantity": "0", "exchange": "NSE"},),
        ({"symbol": "X", "quantity": True, "exchange": "NSE"},),
        ("not-a-row",),
    ],
)
def test_transform_positions_guard_failed(tmp_path, positions_rows):
    raw = _raw_snapshot(positions_rows=positions_rows)
    transformed = _transform(raw, _owner_doc(tmp_path))
    assert transformed.funds.withdrawable_paise is None
    assert transformed.funds.rms_fields == raw.funds.rms_fields
    assert (
        "OWNER_ATTESTATION_GUARD_FAILED"
        in readiness.verify_delivery_cash(transformed.funds)["blockers"]
    )


def test_transform_positions_zero_quantity_is_allowed(tmp_path):
    raw = _raw_snapshot(
        positions_rows=({"symbol": "X", "quantity": 0, "exchange": "NSE"},)
    )
    transformed = _transform(raw, _owner_doc(tmp_path))
    assert transformed.funds.withdrawable_paise == 95_000_000
    assert readiness.verify_delivery_cash(transformed.funds)["blockers"] == []


@pytest.mark.parametrize(
    "position",
    [
        {
            "symbol": "SYNTHETIC-FUT",
            "exchange": "NFO",
            "quantity": 1,
            "product_type": "CARRYFORWARD",
            "instrument_type": "FUT",
        },
        {
            "symbol": "SYNTHETIC-EQ",
            "exchange": "NSE",
            "quantity": 1,
            "product_type": "INTRADAY",
            "instrument_type": "EQ",
        },
    ],
)
def test_owner_attested_intentionally_rejects_open_fo_and_intraday_positions(
    tmp_path, position
):
    raw = _raw_snapshot(positions_rows=(position,))
    assert readiness._owner_positions_clear(raw) is False
    transformed = _transform(raw, _owner_doc(tmp_path))
    assert transformed.funds.withdrawable_paise is None
    assert transformed.funds.rms_fields == raw.funds.rms_fields
    assert (
        "OWNER_ATTESTATION_GUARD_FAILED"
        in readiness.verify_delivery_cash(transformed.funds)["blockers"]
    )


@pytest.mark.parametrize(
    ("attested_payout", "funds_payout", "rms_payout"),
    [
        (0, 1, 1),
        (0, None, None),
        (0, -1, -1),
        (0, "0", 0),
        (0, True, 0),
        (5_000_000, 5_000_000, 0),
        (5_000_000, 5_000_000, 5_000_001),
        (5_000_000, 0, 0),
    ],
)
def test_transform_payout_changed_blocks_without_normalization(
    tmp_path, attested_payout, funds_payout, rms_payout
):
    document = _owner_doc(tmp_path, attested_utilised_payout_paise=attested_payout)
    raw = _raw_snapshot(
        payout=funds_payout,
        rms_fields=_rms_fields(payout=rms_payout),
    )
    transformed = _transform(raw, document)
    assert transformed.funds.rms_fields == raw.funds.rms_fields
    assert transformed.funds.withdrawable_paise is None
    assert transformed.funds.statement_reference == "raw-statement"
    blockers = readiness.verify_delivery_cash(transformed.funds)["blockers"]
    assert "OWNER_ATTESTATION_PAYOUT_CHANGED" in blockers


def test_transform_positive_payout_reflected_without_double_deduction(tmp_path):
    document = _owner_doc(tmp_path, attested_utilised_payout_paise=5_000_000)
    raw = _raw_snapshot(payout=5_000_000)
    transformed = _transform(raw, document)
    assert transformed.funds.payout_status == "COMPLETED"
    assert transformed.funds.payout_resolved is True
    assert transformed.funds.payout_reference == document["reference"]
    assert transformed.funds.component_attested_paise == {"payout": 5_000_000}
    cash = readiness.verify_delivery_cash(transformed.funds)
    assert cash["status"] == "VERIFIED"
    assert cash["blockers"] == []
    assert cash["usable_paise"] == 95_000_000
    assert cash["ceiling_paise"] == TOTAL_CASH
    assert cash["headline_deductions_paise"] == {}
    assert cash["withdrawable_deductions_paise"] == {}
    assert cash["components_paise"]["payout"] == 5_000_000
    assert cash["component_dispositions"]["payout"] == "NEITHER"
    assert "payout_resolved_already_reflected_in_reported_fields" in cash["notes"]


def test_transform_account_mismatch_blocks_without_normalization(tmp_path):
    document = _owner_doc(tmp_path)
    raw = _raw_snapshot(account_id="other-account")
    transformed = _transform(raw, document)
    assert transformed.funds.rms_fields == raw.funds.rms_fields
    assert transformed.funds.withdrawable_paise is None
    assert (
        "OWNER_ATTESTATION_ACCOUNT_MISMATCH"
        in readiness.verify_delivery_cash(transformed.funds)["blockers"]
    )


@pytest.mark.parametrize(
    "funds_overrides",
    [
        {"provider_status": "FAILED"},
        {"available_paise": None},
        {"available_paise": -1},
        {"available_paise": True},
        {"available_paise": "100"},
        {"net_paise": None},
        {"net_paise": -1},
        {
            "available_paise": 1_000,
            "net_paise": 1_000,
            "rms_fields": _rms_fields(
                available=1_000,
                net=1_000,
                overrides={"availablecash": ("PRESENT", 999)},
            ),
        },
        {
            "available_paise": 1_000,
            "net_paise": 1_000,
            "rms_fields": _rms_fields(
                available=1_000, net=1_000, overrides={"net": ("PRESENT", 999)}
            ),
        },
    ],
)
def test_transform_cash_invalid_blocks_without_normalization(tmp_path, funds_overrides):
    raw = _raw_snapshot()
    raw = replace(raw, funds=replace(raw.funds, **funds_overrides))
    transformed = _transform(raw, _owner_doc(tmp_path))
    assert transformed.funds.rms_fields == raw.funds.rms_fields
    assert transformed.funds.withdrawable_paise is None
    assert (
        "OWNER_ATTESTATION_CASH_INVALID"
        in readiness.verify_delivery_cash(transformed.funds)["blockers"]
    )


@pytest.mark.parametrize(
    ("available", "bps"),
    [(0, 0), (1, 9_999), (500, 9_999)],
)
def test_transform_reserve_exhaustion_blocks_without_normalization(
    tmp_path, available, bps
):
    document = _owner_doc(tmp_path, cash_reserve_bps=bps)
    raw = _raw_snapshot(available=available, net=available)
    transformed = _transform(raw, document)
    assert transformed.funds.withdrawable_paise is None
    assert transformed.funds.rms_fields == raw.funds.rms_fields
    cash = readiness.verify_delivery_cash(transformed.funds)
    assert "OWNER_ATTESTATION_RESERVE_EXHAUSTS_CASH" in cash["blockers"]
    assert cash["usable_paise"] is None


def test_owner_funds_provenance_is_bound_into_state_digest(tmp_path):
    raw = _raw_snapshot()
    first = _transform(raw, _owner_doc(tmp_path, reference="owner-ref-a"))
    second = _transform(raw, _owner_doc(tmp_path, reference="owner-ref-b"))
    assert first.state_digest() != second.state_digest()
    payload = first.funds.state_payload()
    assert payload["owner_attestation"] is True
    assert payload["owner_attestation_reference"] == "owner-ref-a"
    assert payload["owner_attestation_reserve_bps"] == 500
    assert payload["owner_attestation_digest"].startswith("")
    assert payload["owner_attestation_digest"] is not None
    assert payload["owner_attestation_attested_at"] == ATTESTED_AT


def test_verify_delivery_cash_direct_owner_attested_payout(tmp_path):
    document = _owner_doc(tmp_path, attested_utilised_payout_paise=2_500_000)
    transformed = _transform(_raw_snapshot(payout=2_500_000), document)
    cash = readiness.verify_delivery_cash(transformed.funds)
    assert cash["blockers"] == []
    assert cash["usable_paise"] == 95_000_000
    assert cash["ceiling_paise"] == TOTAL_CASH


# ---------------------------------------------------------------------------
# Strict default compatibility and digests
# ---------------------------------------------------------------------------


def test_strict_default_payload_and_digests_unchanged(tmp_path):
    snapshot = _legacy_snapshot()
    payload = snapshot.funds.state_payload()
    for field in (
        "owner_attestation",
        "owner_attestation_reference",
        "owner_attestation_digest",
        "owner_attestation_reserve_bps",
        "owner_attestation_attested_at",
        "owner_attestation_gtt_confirmations",
        "owner_attestation_gtt_confirmations_digest",
    ):
        assert field not in payload
    assert readiness.canonical_digest(payload) == LEGACY_FUNDS_STATE_DIGEST
    assert snapshot.digest() == LEGACY_SNAPSHOT_DIGEST
    assert snapshot.state_digest() == LEGACY_SNAPSHOT_STATE_DIGEST

    ledger, _path = _strict_ledger(tmp_path)
    review = readiness.run_review(
        ledger,
        _strict_snapshot(),
        _evidence(),
        request_time=NOW,
        recheck=lambda: (_strict_snapshot(), _evidence()),
    )
    assert review["assessment_status"] == "VERIFIED_REVIEW"
    assert review["status"] == "VERIFIED_REVIEW"
    assert "owner_attestation" not in review
    assert not any(
        warning.startswith("OWNER_ATTESTED") for warning in review["warnings"]
    )


# ---------------------------------------------------------------------------
# Simplified action-coverage acceptance
# ---------------------------------------------------------------------------


def _verify_with_action(check, *, accept=False):
    actions = dict(_action_checks())
    actions[HOLDING] = check
    scan = _scan(action_checks=actions)
    return readiness.verify_market_evidence(
        _evidence(scan=scan),
        required_symbols=set(SHORTLIST),
        accept_warning_only_action_coverage=accept,
    )


WARNING_BASIS = (
    "ACTION_FEED_COVERAGE_CONTRACT_UNAVAILABLE",
    "RETAINED_ACTION_FEEDS_POSITIVE_ONLY",
)


@pytest.mark.parametrize("coverage", ["WARNINGS_ONLY", "MISSING"])
def test_action_coverage_warnings_accepted_only_with_flag(coverage):
    check = readiness.ActionCheck(
        symbol=HOLDING,
        isin=SECURITIES[HOLDING].isin,
        coverage=coverage,
        checked_through=OPENING,
        warnings=WARNING_BASIS,
    )
    default_result = _verify_with_action(check)
    explicit_false = _verify_with_action(check, accept=False)
    assert default_result["blockers"] == explicit_false["blockers"]
    assert default_result["action_rows"] == explicit_false["action_rows"]
    assert "ACTION_COVERAGE_UNVERIFIED" in default_result["blockers"]
    assert default_result["action_rows"][HOLDING]["status"] == "COVERAGE_UNVERIFIED"
    assert default_result["action_rows"][HOLDING]["warnings"] == list(WARNING_BASIS)

    accepted = _verify_with_action(check, accept=True)
    assert "ACTION_COVERAGE_UNVERIFIED" not in accepted["blockers"]
    row = accepted["action_rows"][HOLDING]
    assert row["status"] == "WARNINGS_ONLY_ACCEPTED"
    assert row["warnings"] == list(WARNING_BASIS)
    assert row["status"] != "VERIFIED_ABSENCE"
    assert "OWNER_ATTESTED_ACTION_COVERAGE" in accepted["warnings"]
    assert any(
        warning.startswith("WARNINGS_ONLY_ACCEPTED") for warning in accepted["warnings"]
    )


@pytest.mark.parametrize(
    "check",
    [
        readiness.ActionCheck(
            symbol=HOLDING,
            isin=SECURITIES[HOLDING].isin,
            coverage="WARNINGS_ONLY",
            checked_through=OPENING,
            warnings=(),
        ),
        readiness.ActionCheck(
            symbol=HOLDING,
            isin=SECURITIES[HOLDING].isin,
            coverage="MISSING",
            checked_through=OPENING,
            warnings=(),
        ),
        readiness.ActionCheck(
            symbol=HOLDING,
            isin=SECURITIES[HOLDING].isin,
            coverage="UNKNOWN",
            checked_through=OPENING,
            warnings=WARNING_BASIS,
        ),
        readiness.ActionCheck(
            symbol=HOLDING,
            isin=SECURITIES[HOLDING].isin,
            coverage="IDENTITY_UNVERIFIED",
            checked_through=OPENING,
            warnings=WARNING_BASIS,
        ),
    ],
)
def test_action_coverage_invalid_or_empty_basis_remains_blocked(check):
    result = _verify_with_action(check, accept=True)
    assert "ACTION_COVERAGE_UNVERIFIED" in result["blockers"]
    assert result["action_rows"][HOLDING]["status"] == "COVERAGE_UNVERIFIED"
    assert "OWNER_ATTESTED_ACTION_COVERAGE" not in result["warnings"]


@pytest.mark.parametrize(
    "overrides",
    [
        {"events": ("2026-12-24:split",)},
        {"revision": "rev-2"},
        {"cancelled_revision": "rev-1"},
        {"unsupported_terms": ("OPEN_OFFER",)},
    ],
)
def test_action_coverage_known_actions_still_block_with_flag(overrides):
    check = readiness.ActionCheck(
        symbol=HOLDING,
        isin=SECURITIES[HOLDING].isin,
        coverage="WARNINGS_ONLY",
        checked_through=OPENING,
        warnings=WARNING_BASIS,
        **overrides,
    )
    result = _verify_with_action(check, accept=True)
    assert "KNOWN_CORPORATE_ACTION" in result["blockers"]
    assert result["action_rows"][HOLDING]["status"] == "KNOWN_ACTION"
    assert result["action_rows"][HOLDING]["status"] != "WARNINGS_ONLY_ACCEPTED"
    assert "OWNER_ATTESTED_ACTION_COVERAGE" not in result["warnings"]


@pytest.mark.parametrize(
    ("change", "blocker", "status"),
    [
        (
            {"checked_through": "2026-12-23"},
            "ACTION_CHECK_STALE",
            "STALE",
        ),
        (
            {"checked_through": "2026-12-25"},
            "ACTION_CHECK_FUTURE_DATED",
            "FUTURE_DATED",
        ),
        (
            {"isin": SECURITIES[OFF_LIST].isin},
            "ACTION_IDENTITY_UNVERIFIED",
            "IDENTITY_UNVERIFIED",
        ),
        (
            {"symbol": "OTHERNAME"},
            "ACTION_IDENTITY_UNVERIFIED",
            "IDENTITY_UNVERIFIED",
        ),
        (
            {"checked_through": "not-a-date"},
            "ACTION_CHECK_DATE_INVALID",
            "INVALID_DATE",
        ),
    ],
)
def test_action_coverage_identity_and_date_still_block_with_flag(
    change, blocker, status
):
    check = readiness.ActionCheck(
        symbol=HOLDING,
        isin=SECURITIES[HOLDING].isin,
        coverage="WARNINGS_ONLY",
        checked_through=OPENING,
        warnings=WARNING_BASIS,
    )
    check = replace(check, **change)
    result = _verify_with_action(check, accept=True)
    assert blocker in result["blockers"]
    assert result["action_rows"][HOLDING]["status"] == status
    assert "OWNER_ATTESTED_ACTION_COVERAGE" not in result["warnings"]


def test_action_coverage_missing_check_still_blocks_with_flag():
    actions = dict(_action_checks())
    del actions[HOLDING]
    scan = _scan(action_checks=actions)
    result = readiness.verify_market_evidence(
        _evidence(scan=scan),
        required_symbols=set(SHORTLIST),
        accept_warning_only_action_coverage=True,
    )
    assert "ACTION_COVERAGE_MISSING" in result["blockers"]


def test_recheck_blockers_threads_action_acceptance():
    first_snapshot = _strict_snapshot()
    second_snapshot = _strict_snapshot()
    actions = dict(_action_checks())
    actions[HOLDING] = readiness.ActionCheck(
        symbol=HOLDING,
        isin=SECURITIES[HOLDING].isin,
        coverage="WARNINGS_ONLY",
        checked_through=OPENING,
        warnings=WARNING_BASIS,
    )
    evidence = _evidence(scan=_scan(action_checks=actions))
    blocked = readiness._recheck_blockers(
        first_snapshot,
        evidence,
        second_snapshot,
        evidence,
        required_symbols=set(SHORTLIST),
    )
    assert "ACTION_COVERAGE_UNVERIFIED" in blocked
    accepted = readiness._recheck_blockers(
        first_snapshot,
        evidence,
        second_snapshot,
        evidence,
        required_symbols=set(SHORTLIST),
        accept_warning_only_action_coverage=True,
    )
    assert "ACTION_COVERAGE_UNVERIFIED" not in accepted
    assert accepted == []


def test_run_review_veto_excludes_only_accepted_warning_symbols(tmp_path):
    ledger, _path = _strict_ledger(tmp_path)
    control = readiness.run_review(
        ledger,
        _strict_snapshot(),
        _evidence(),
        request_time=NOW,
        recheck=lambda: (_strict_snapshot(), _evidence()),
    )
    assert control["assessment_status"] == "VERIFIED_REVIEW"
    assert control["selective_sizing"] is not None
    accepted_actions = dict(_action_checks())
    accepted_actions[HOLDING] = readiness.ActionCheck(
        symbol=HOLDING,
        isin=SECURITIES[HOLDING].isin,
        coverage="WARNINGS_ONLY",
        checked_through=OPENING,
        warnings=WARNING_BASIS,
    )
    accepted_evidence = _evidence(scan=_scan(action_checks=accepted_actions))
    accepted = readiness.run_review(
        ledger,
        _strict_snapshot(),
        accepted_evidence,
        request_time=NOW,
        recheck=lambda: (_strict_snapshot(), accepted_evidence),
        accept_warning_only_action_coverage=True,
    )
    assert accepted["assessment_status"] == "VERIFIED_REVIEW"
    assert accepted["blockers"] == []
    assert accepted["selective_sizing"] is not None
    assert (
        accepted["selective_sizing"]["weights"]
        == control["selective_sizing"]["weights"]
    )
    assert accepted["selective_sizing"]["weights"][HOLDING] > 0
    assert "OWNER_ATTESTED_ACTION_COVERAGE" in accepted["warnings"]
    blocked = readiness.run_review(
        ledger,
        _strict_snapshot(),
        accepted_evidence,
        request_time=NOW,
        recheck=lambda: (_strict_snapshot(), accepted_evidence),
        accept_warning_only_action_coverage=False,
    )
    assert blocked["assessment_status"] == "BLOCKED"
    assert "ACTION_COVERAGE_UNVERIFIED" in blocked["blockers"]
    assert blocked["manual_entry_table"] == []
    known_actions = dict(_action_checks())
    known_actions[HOLDING] = readiness.ActionCheck(
        symbol=HOLDING,
        isin=SECURITIES[HOLDING].isin,
        coverage="WARNINGS_ONLY",
        checked_through=OPENING,
        warnings=WARNING_BASIS,
        events=("2026-12-24:split",),
    )
    known_evidence = _evidence(scan=_scan(action_checks=known_actions))
    known = readiness.run_review(
        ledger,
        _strict_snapshot(),
        known_evidence,
        request_time=NOW,
        recheck=lambda: (_strict_snapshot(), known_evidence),
        accept_warning_only_action_coverage=True,
    )
    assert known["assessment_status"] == "BLOCKED"
    assert "KNOWN_CORPORATE_ACTION" in known["blockers"]
    assert known["manual_entry_table"] == []


# ---------------------------------------------------------------------------
# Opening proposal, ledger initialization and private review owner mode
# ---------------------------------------------------------------------------


def test_opening_proposal_owner_mode_95_split_and_ledger_initialize(tmp_path):
    root = tmp_path / "data"
    root.mkdir(mode=0o700)
    owner_path = _write_owner_private(tmp_path, _attestation_doc())
    raw = _raw_snapshot()
    proposal = readiness.run_opening_proposal(
        root,
        opening_session=OPENING,
        all_holdings_external=True,
        now=NOW,
        owner_attestation_path=owner_path,
        snapshot_reader=lambda _root, _obs, _expected: raw,
    )
    assert proposal["status"] == "AWAITING_OWNER_CONFIRMATION"
    assert proposal["blockers"] == []
    assert proposal["opening_cash_paise"] == 95_000_000
    assert proposal["allocations_paise"] == {
        "0": 23_750_000,
        "5": 23_750_000,
        "10": 23_750_000,
        "15": 23_750_000,
    }
    assert sum(proposal["allocations_paise"].values()) == 95_000_000
    cash = proposal["cash_verification"]
    assert cash["usable_paise"] == 95_000_000
    assert cash["ceiling_paise"] == TOTAL_CASH
    assert cash["headline_buying_power_paise"] == TOTAL_CASH
    assert cash["withdrawable_paise"] == 95_000_000
    ledger_path = root / "rotation4-readiness" / "ledger.json"
    assert not ledger_path.exists()
    loaded = readiness._load_owner_attestation(owner_path, now=NOW)
    transformed = _transform(raw, loaded)
    assert proposal["snapshot_digest"] == transformed.digest()
    proposal_path = _proposal_file(tmp_path, proposal)
    initialized = readiness.initialize_private_ledger(
        proposal_path=proposal_path,
        proposal_digest=proposal["proposal_digest"],
        confirmed_by="synthetic-owner",
        reference="owner-confirmation-1",
        ledger_path=ledger_path,
        confirmed_at=datetime(2026, 12, 24, 16, 5, tzinfo=IST),
    )
    assert initialized["status"] == "LEDGER_INITIALIZED"
    ledger = readiness.load_ledger(ledger_path)
    assert readiness.replay_ledger(ledger)["status"] == "REPLAY_MATCH"
    for key in readiness.PHASE_KEYS:
        assert ledger["allocations"][key]["cash_paise"] == 23_750_000
    assert (
        sum(
            int(ledger["allocations"][key]["cash_paise"])
            for key in readiness.PHASE_KEYS
        )
        == 95_000_000
    )


def test_opening_proposal_owner_rounding_split(tmp_path):
    root = tmp_path / "data"
    root.mkdir(mode=0o700)
    owner_path = _write_owner_private(tmp_path, _attestation_doc())
    raw = _raw_snapshot(available=100_003, net=100_003)
    proposal = readiness.run_opening_proposal(
        root,
        opening_session=OPENING,
        all_holdings_external=True,
        now=NOW,
        owner_attestation_path=owner_path,
        snapshot_reader=lambda _root, _obs, _expected: raw,
    )
    assert proposal["status"] == "AWAITING_OWNER_CONFIRMATION"
    assert proposal["opening_cash_paise"] == 95_002
    assert proposal["allocations_paise"] == {
        "0": 23_751,
        "5": 23_751,
        "10": 23_750,
        "15": 23_750,
    }


def test_run_private_review_owner_ledger_and_no_ledger_paths(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    setup = _owner_setup(tmp_path)
    evidence = _evidence()
    loaded = readiness._load_owner_attestation(setup["owner_path"], now=NOW)
    result = readiness.run_private_review(
        setup["root"],
        ledger_path=setup["ledger_path"],
        now=NOW,
        owner_attestation_path=setup["owner_path"],
        snapshot_reader=setup["reader"],
        market_builder=lambda **_kwargs: evidence,
    )
    report = result["report"]
    assert result["ledger_loaded"] is True
    assert report["assessment_status"] == "OWNER_ATTESTED_REVIEW"
    assert report["status"] == "OWNER_ATTESTED_REVIEW"
    assert report["blockers"] == []
    assert report["recheck_performed"] is True
    assert report["manual_entry_table"]
    assert all(
        row["action"] in {"BUY", "ADD", "TRIM", "EXIT"}
        and type(row["quantity"]) is int
        and row["quantity"] > 0
        for row in report["manual_entry_table"]
    )
    assert report["orders_submitted"] == 0
    assert report["simulation"]["orders"] == []
    assert "OWNER_ATTESTED_FUNDS_MODE" in report["warnings"]
    assert "OWNER_ATTESTED_CASH_RESERVE_BPS:500" in report["warnings"]
    assert "OWNER_ATTESTED_ACTION_COVERAGE" not in report["warnings"]
    assert report["owner_attestation"] == {
        "applied": True,
        "cash_reserve_bps": 500,
        "reference": loaded["reference"],
        "attested_at": ATTESTED_AT,
        "digest": loaded["digest"],
    }
    cash = report["cash"]["verified_cash"]
    assert cash["usable_paise"] == 95_000_000
    assert cash["withdrawable_paise"] == 95_000_000
    assert cash["headline_buying_power_paise"] == TOTAL_CASH
    assert cash["ceiling_paise"] == TOTAL_CASH
    assert report["cash"]["broker_ceiling_paise"] == TOTAL_CASH
    assert report["cash"]["settled_cash_paise"] == 95_000_000
    raw = _raw_snapshot()
    transformed = _transform(raw, loaded)
    assert report["account_reconciliation"]["snapshot_digest"] == transformed.digest()
    assert not any(
        blocker.startswith("OWNER_ATTESTATION_") for blocker in report["blockers"]
    )

    no_ledger = readiness.run_private_review(
        setup["root"],
        ledger_path=setup["root"] / "missing-ledger.json",
        now=NOW,
        owner_attestation_path=setup["owner_path"],
        snapshot_reader=setup["reader"],
        market_builder=lambda **_kwargs: evidence,
    )
    no_ledger_report = no_ledger["report"]
    assert no_ledger["ledger_loaded"] is False
    assert no_ledger_report["assessment_status"] == "BLOCKED"
    assert "OPENING_LEDGER_MISSING" in no_ledger_report["blockers"]
    assert "OWNER_ATTESTED_FUNDS_MODE" in no_ledger_report["warnings"]
    assert "OWNER_ATTESTED_CASH_RESERVE_BPS:500" in no_ledger_report["warnings"]
    assert no_ledger_report["owner_attestation"]["applied"] is True
    assert no_ledger_report["manual_entry_table"] == []
    assert no_ledger_report["holdings"] == []
    assert all(
        row["action"] == "NOT_ASSESSED"
        and row["requested_change"] is None
        and row["planned_change"] is None
        for row in no_ledger_report["shortlist_candidates"]
    )
    assert no_ledger_report["cash"]["verified_cash"]["usable_paise"] == 95_000_000
    assert not (setup["root"] / "missing-ledger.json").exists()

    blocked_raw = _raw_snapshot(
        positions_rows=({"symbol": "X", "quantity": 1, "exchange": "NSE"},)
    )
    blocked = readiness.run_private_review(
        setup["root"],
        ledger_path=setup["ledger_path"],
        now=NOW,
        owner_attestation_path=setup["owner_path"],
        snapshot_reader=lambda _root, _obs, _expected: blocked_raw,
        market_builder=lambda **_kwargs: evidence,
    )
    blocked_report = blocked["report"]
    assert blocked_report["assessment_status"] == "BLOCKED"
    assert blocked_report["status"] == "BLOCKED"
    assert "OWNER_ATTESTATION_GUARD_FAILED" in blocked_report["blockers"]
    assert blocked_report["manual_entry_table"] == []
    assert blocked_report["orders_submitted"] == 0
    assert blocked_report["simulation"]["orders"] == []
    assert blocked_report["owner_attestation"]["applied"] is False
    assert blocked_report["cash"]["verified_cash"]["usable_paise"] is None
    assert "OWNER_ATTESTED_FUNDS_MODE" in blocked_report["warnings"]
    assert "OWNER_ATTESTED_CASH_RESERVE_BPS:500" in blocked_report["warnings"]


def test_run_private_review_owner_accepts_warning_only_coverage(tmp_path):
    setup = _owner_setup(tmp_path)
    actions = {
        symbol: readiness.ActionCheck(
            symbol=symbol,
            isin=SECURITIES[symbol].isin,
            coverage="WARNINGS_ONLY" if index % 2 else "MISSING",
            checked_through=OPENING,
            warnings=WARNING_BASIS,
        )
        for index, symbol in enumerate(SYMBOLS)
    }
    evidence = _evidence(scan=_scan(action_checks=actions))
    result = readiness.run_private_review(
        setup["root"],
        ledger_path=setup["ledger_path"],
        now=NOW,
        owner_attestation_path=setup["owner_path"],
        snapshot_reader=setup["reader"],
        market_builder=lambda **_kwargs: evidence,
    )
    report = result["report"]
    assert report["assessment_status"] == "OWNER_ATTESTED_REVIEW"
    assert report["blockers"] == []
    assert "OWNER_ATTESTED_ACTION_COVERAGE" in report["warnings"]
    assert any(
        warning.startswith("WARNINGS_ONLY_ACCEPTED") for warning in report["warnings"]
    )
    for symbol in SYMBOLS:
        row = report["action_checks"][symbol]
        assert row["status"] == "WARNINGS_ONLY_ACCEPTED"
        assert row["warnings"] == list(WARNING_BASIS)
    assert report["manual_entry_table"]


# ---------------------------------------------------------------------------
# Attestation revalidation on both reads / recheck
# ---------------------------------------------------------------------------


def test_owner_attestation_changed_between_reads_blocks(tmp_path):
    setup = _owner_setup(tmp_path)
    evidence = _evidence()
    calls = {"count": 0}

    def reader(root_arg, observed, expected):
        calls["count"] += 1
        if calls["count"] == 2:
            _write_owner_private(
                tmp_path,
                _attestation_doc(
                    reference="changed-owner-attestation",
                    cash_reserve_bps=600,
                ),
            )
        return setup["reader"](root_arg, observed, expected)

    result = readiness.run_private_review(
        setup["root"],
        ledger_path=setup["ledger_path"],
        now=NOW,
        owner_attestation_path=setup["owner_path"],
        snapshot_reader=reader,
        market_builder=lambda **_kwargs: evidence,
    )
    report = result["report"]
    assert report["assessment_status"] == "BLOCKED"
    assert report["status"] == "BLOCKED"
    assert "OWNER_ATTESTATION_CHANGED" in report["blockers"]
    assert report["manual_entry_table"] == []
    assert report["orders_submitted"] == 0


@pytest.mark.parametrize("mutation", ["delete", "mode", "symlink"])
def test_owner_attestation_deleted_or_unsafe_between_reads_blocks(tmp_path, mutation):
    setup = _owner_setup(tmp_path)
    evidence = _evidence()
    alternate = _write_owner_private(
        tmp_path,
        _attestation_doc(reference="alternate-owner-attestation"),
        name="alternate-owner.json",
    )
    calls = {"count": 0}

    def reader(root_arg, observed, expected):
        calls["count"] += 1
        if calls["count"] == 2:
            path = setup["owner_path"]
            if mutation == "delete":
                path.unlink()
            elif mutation == "mode":
                os.chmod(path, 0o644)
            else:
                path.unlink()
                os.symlink(alternate, path)
        return setup["reader"](root_arg, observed, expected)

    result = readiness.run_private_review(
        setup["root"],
        ledger_path=setup["ledger_path"],
        now=NOW,
        owner_attestation_path=setup["owner_path"],
        snapshot_reader=reader,
        market_builder=lambda **_kwargs: evidence,
    )
    report = result["report"]
    assert report["assessment_status"] == "BLOCKED"
    assert "OWNER_ATTESTATION_CHANGED" in report["blockers"]
    assert report["manual_entry_table"] == []
    assert report["orders_submitted"] == 0


def test_owner_attestation_mutation_during_opening_read_fails_closed(tmp_path):
    root = tmp_path / "data"
    root.mkdir(mode=0o700)
    owner_path = _write_owner_private(tmp_path, _attestation_doc())
    calls = {"count": 0}

    def reader(_root, _obs, _expected):
        calls["count"] += 1
        _write_owner_private(
            tmp_path,
            _attestation_doc(reference="changed-during-opening"),
        )
        return _raw_snapshot()

    with pytest.raises(readiness.ReadinessError) as excinfo:
        readiness.run_opening_proposal(
            root,
            opening_session=OPENING,
            all_holdings_external=True,
            now=NOW,
            owner_attestation_path=owner_path,
            snapshot_reader=reader,
        )
    assert excinfo.value.code == "OWNER_ATTESTATION_CHANGED"
    assert calls["count"] == 1


# ---------------------------------------------------------------------------
# CLI forwarding, conflicts, sanitized output and invalid attestation
# ---------------------------------------------------------------------------


def test_owner_attestation_source_conflicts_api(tmp_path):
    owner_path = _write_owner_private(tmp_path, _attestation_doc())
    calls = []

    def reader(*_args, **_kwargs):
        calls.append(1)
        raise AssertionError("reader must not be called")

    for conflict in (
        {"funds_evidence_path": tmp_path / "funds.json"},
        {"funds_statement_path": tmp_path / "statement.json"},
        {"rms_capture_path": tmp_path / "capture.json"},
        {"action_coverage_path": tmp_path / "coverage.json"},
    ):
        with pytest.raises(readiness.ReadinessError) as excinfo:
            readiness.run_private_review(
                tmp_path / "missing-root",
                owner_attestation_path=owner_path,
                snapshot_reader=reader,
                **conflict,
            )
        assert excinfo.value.code == "OWNER_ATTESTATION_SOURCE_CONFLICT"
    for conflict in (
        {"funds_evidence_path": tmp_path / "funds.json"},
        {"funds_statement_path": tmp_path / "statement.json"},
        {"rms_capture_path": tmp_path / "capture.json"},
    ):
        with pytest.raises(readiness.ReadinessError) as excinfo:
            readiness.run_opening_proposal(
                tmp_path / "missing-root",
                opening_session=OPENING,
                owner_attestation_path=owner_path,
                snapshot_reader=reader,
                **conflict,
            )
        assert excinfo.value.code == "OWNER_ATTESTATION_SOURCE_CONFLICT"
    assert calls == []


def test_cli_owner_attestation_review_forwarding_and_sanitized_summary(
    tmp_path, capsys, monkeypatch
):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    setup = _owner_setup(tmp_path)
    evidence = _evidence()
    real_result = readiness.run_private_review(
        setup["root"],
        ledger_path=setup["ledger_path"],
        now=NOW,
        owner_attestation_path=setup["owner_path"],
        snapshot_reader=setup["reader"],
        market_builder=lambda **_kwargs: evidence,
    )
    report = real_result["report"]
    assert report["assessment_status"] == "OWNER_ATTESTED_REVIEW"
    captured = {}

    def fake_review(root_arg, **kwargs):
        captured.clear()
        captured["root"] = root_arg
        captured.update(kwargs)
        return {
            "report": report,
            "ledger_loaded": True,
            "record_status": None,
            "warnings": report["warnings"],
        }

    monkeypatch.setattr(readiness, "run_private_review", fake_review)
    output = tmp_path / "cache" / "swing-trading-ai-assistant" / "tmp" / "owner-review"
    code = readiness.main(
        [
            "review",
            "--data-root",
            str(setup["root"]),
            "--owner-attestation",
            str(setup["owner_path"]),
            "--requested-at",
            NOW.isoformat(),
            "--output",
            str(output),
        ]
    )
    assert code == 0
    stdout = capsys.readouterr().out
    summary = json.loads(stdout)
    assert captured["owner_attestation_path"] == setup["owner_path"]
    assert captured["action_coverage_path"] is None
    assert summary["status"] == "OWNER_ATTESTED_REVIEW"
    assert "owner_attestation" not in summary
    loaded = readiness._load_owner_attestation(setup["owner_path"], now=NOW)
    for secret in (
        loaded["reference"],
        loaded["digest"],
        "synthetic-owner",
        str(TOTAL_CASH),
        "95000000",
    ):
        assert secret not in stdout
    json_path = output / "rotation4_review.json"
    text_path = output / "rotation4_review.txt"
    assert json_path.stat().st_mode & 0o777 == 0o600
    assert summary["json_sha256"] == hashlib.sha256(json_path.read_bytes()).hexdigest()
    assert summary["text_sha256"] == hashlib.sha256(text_path.read_bytes()).hexdigest()
    assert json_path.read_text().count(loaded["reference"]) >= 1
    assert text_path.is_file()
    assert "OWNER_ATTESTED_REVIEW" in text_path.read_text()
    saved = json.loads(json_path.read_text())
    assert saved["owner_attestation"]["reference"] == loaded["reference"]

    captured.clear()
    default_output = (
        tmp_path / "cache" / "swing-trading-ai-assistant" / "tmp" / "default-review"
    )
    default_code = readiness.main(
        [
            "review",
            "--data-root",
            str(setup["root"]),
            "--requested-at",
            NOW.isoformat(),
            "--output",
            str(default_output),
        ]
    )
    assert default_code == 0
    assert captured["owner_attestation_path"] is None


def test_cli_owner_attestation_conflicts_and_other_commands(
    tmp_path, capsys, monkeypatch
):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    owner_path = _write_owner_private(tmp_path, _attestation_doc())
    called = []

    def fail_review(*_args, **_kwargs):
        called.append("review")
        raise AssertionError("review must not be called")

    def fail_opening(*_args, **_kwargs):
        called.append("opening")
        raise AssertionError("opening must not be called")

    monkeypatch.setattr(readiness, "run_private_review", fail_review)
    monkeypatch.setattr(readiness, "run_opening_proposal", fail_opening)
    for conflict in (
        ["--funds-evidence", str(tmp_path / "funds.json")],
        ["--funds-statement", str(tmp_path / "statement.json")],
        ["--rms-capture", str(tmp_path / "capture.json")],
        ["--action-coverage", str(tmp_path / "coverage.json")],
    ):
        code = readiness.main(
            [
                "review",
                "--data-root",
                str(tmp_path),
                "--owner-attestation",
                str(owner_path),
                *conflict,
            ]
        )
        assert code == 2
        assert json.loads(capsys.readouterr().out) == {
            "status": "BLOCKED",
            "error": "OWNER_ATTESTATION_SOURCE_CONFLICT",
        }
    for conflict in (
        ["--funds-evidence", str(tmp_path / "funds.json")],
        ["--funds-statement", str(tmp_path / "statement.json")],
        ["--rms-capture", str(tmp_path / "capture.json")],
    ):
        code = readiness.main(
            [
                "opening-proposal",
                "--data-root",
                str(tmp_path),
                "--opening-session",
                OPENING,
                "--owner-attestation",
                str(owner_path),
                *conflict,
            ]
        )
        assert code == 2
        assert json.loads(capsys.readouterr().out) == {
            "status": "BLOCKED",
            "error": "OWNER_ATTESTATION_SOURCE_CONFLICT",
        }
    for argv in (
        [
            "demo",
            "--output",
            str(tmp_path / "out"),
            "--owner-attestation",
            str(owner_path),
        ],
        [
            "statement-review",
            "--requested-at",
            NOW.isoformat(),
            "--statement-date",
            OPENING,
            "--statement-receipt",
            "receipt",
            "--reason",
            "reason",
            "--owner-attestation",
            str(owner_path),
        ],
        [
            "initialize-ledger",
            "--data-root",
            str(tmp_path),
            "--proposal",
            str(tmp_path / "p.json"),
            "--proposal-digest",
            "a" * 64,
            "--confirmed-by",
            "owner",
            "--reference",
            "ref",
            "--owner-attestation",
            str(owner_path),
        ],
    ):
        with pytest.raises(SystemExit) as excinfo:
            readiness.main(argv)
        assert excinfo.value.code == 2
    assert called == []


def test_cli_owner_attestation_opening_forwarding_and_sanitized_output(
    tmp_path, capsys, monkeypatch
):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    owner_path = _write_owner_private(tmp_path, _attestation_doc())
    captured = {}
    proposal = {
        "status": "AWAITING_OWNER_CONFIRMATION",
        "proposal_digest": "a" * 64,
        "opening_session": OPENING,
        "blockers": [],
    }

    def fake_opening(root_arg, **kwargs):
        captured.clear()
        captured["root"] = root_arg
        captured.update(kwargs)
        return proposal

    monkeypatch.setattr(readiness, "run_opening_proposal", fake_opening)
    code = readiness.main(
        [
            "opening-proposal",
            "--data-root",
            str(tmp_path / "data"),
            "--opening-session",
            OPENING,
            "--owner-attestation",
            str(owner_path),
        ]
    )
    assert code == 0
    stdout = capsys.readouterr().out
    assert captured["owner_attestation_path"] == owner_path
    assert "synthetic-owner-attestation-1" not in stdout
    assert "synthetic-owner" not in stdout
    assert json.loads(stdout)["status"] == "AWAITING_OWNER_CONFIRMATION"

    captured.clear()
    code_without = readiness.main(
        [
            "opening-proposal",
            "--data-root",
            str(tmp_path / "data"),
            "--opening-session",
            OPENING,
        ]
    )
    assert code_without == 0
    assert captured["owner_attestation_path"] is None
    capsys.readouterr()


def test_cli_invalid_owner_attestation_is_sanitized_before_broker(tmp_path, capsys):
    root = tmp_path / "data"
    root.mkdir(mode=0o700)
    bad = _write_owner_private(
        tmp_path,
        _attestation_doc(
            reference="SECRET-BAD-REFERENCE",
            cash_reserve_bps=-5,
        ),
        name="SECRET-BAD-FILE.json",
    )
    code = readiness.main(
        [
            "review",
            "--data-root",
            str(root),
            "--owner-attestation",
            str(bad),
        ]
    )
    assert code == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload == {"status": "BLOCKED", "error": "OWNER_ATTESTATION_INVALID"}
    serialized = json.dumps(payload)
    for sentinel in ("SECRET-BAD-REFERENCE", "SECRET-BAD-FILE", str(tmp_path)):
        assert sentinel not in serialized
    assert list(root.rglob("*")) == []


# ---------------------------------------------------------------------------
# Phase 1.2c GTT blank-status confirmation addendum
# ---------------------------------------------------------------------------


def test_owner_attestation_gtt_confirmations_valid_and_backward_compatible(
    tmp_path,
):
    backward_path = _write_owner_private(tmp_path, _attestation_doc())
    backward = readiness._load_owner_attestation(backward_path, now=NOW)
    assert backward["gtt_status_confirmations"] == {}
    assert backward["digest"] == hashlib.sha256(backward_path.read_bytes()).hexdigest()

    empty = _owner_doc(tmp_path, gtt_status_confirmations=[])
    assert empty["gtt_status_confirmations"] == {}

    items = [
        {"rule_id": "gtt-b", "status": "TRIGGERED"},
        {"rule_id": "gtt-a", "status": "CANCELED"},
        {"rule_id": "gtt-d", "status": "CANCELLED"},
        {"rule_id": "gtt-c", "status": "EXPIRED"},
    ]
    path = _write_owner_private(
        tmp_path,
        _attestation_doc(gtt_status_confirmations=items),
        name="gtt-valid.json",
    )
    raw = path.read_bytes()
    loaded = readiness._load_owner_attestation(path, now=NOW)
    assert loaded["digest"] == hashlib.sha256(raw).hexdigest()
    assert loaded["gtt_status_confirmations"] == {
        "gtt-a": "CANCELED",
        "gtt-b": "TRIGGERED",
        "gtt-c": "EXPIRED",
        "gtt-d": "CANCELLED",
    }
    assert isinstance(loaded["gtt_status_confirmations_digest"], str)
    assert len(loaded["gtt_status_confirmations_digest"]) == 64

    reordered_path = _write_owner_private(
        tmp_path,
        _attestation_doc(gtt_status_confirmations=list(reversed(items))),
        name="gtt-reordered.json",
    )
    reordered = readiness._load_owner_attestation(reordered_path, now=NOW)
    assert reordered["gtt_status_confirmations"] == loaded["gtt_status_confirmations"]
    assert (
        reordered["gtt_status_confirmations_digest"]
        == loaded["gtt_status_confirmations_digest"]
    )
    assert reordered["digest"] != loaded["digest"]

    hundred = [
        {
            "rule_id": f"gtt-{index:03d}",
            "status": (
                "TRIGGERED",
                "TRIGGERED_EXECUTED",
                "CANCELLED",
                "CANCELED",
                "EXPIRED",
            )[index % 5],
        }
        for index in range(100)
    ]
    maximum = _owner_doc(tmp_path, gtt_status_confirmations=hundred)
    assert len(maximum["gtt_status_confirmations"]) == 100
    assert maximum["gtt_status_confirmations"]["gtt-001"] == "TRIGGERED_EXECUTED"


@pytest.mark.parametrize(
    "value_marker",
    [
        "none",
        "dict",
        "string",
        "int",
        "bool",
        "item_none",
        "item_string",
        "item_empty_dict",
        "extra_key",
        "missing_status",
        "missing_rule_id",
        "blank_rule",
        "space_rule",
        "leading_space_rule",
        "trailing_space_rule",
        "long_rule",
        "control_rule",
        "non_ascii_rule",
        "non_string_rule",
        "bad_status_lower",
        "bad_status_complete",
        "bad_status_executed",
        "bad_status_new",
        "bad_status_none",
        "bad_status_int",
        "duplicate",
        "oversize",
        "extra_duplicate_json_key",
    ],
)
def test_owner_attestation_gtt_confirmation_invalid_values_sanitized(
    tmp_path, value_marker
):
    sentinel = "SECRET-GTT-RULE-ID-VALUE"
    long_rule = "x" * 201
    hundred_one = [
        {"rule_id": f"gtt-over-{index:03d}", "status": "CANCELLED"}
        for index in range(101)
    ]
    values = {
        "none": None,
        "dict": {"rule_id": "a", "status": "TRIGGERED"},
        "string": "[]",
        "int": 1,
        "bool": True,
        "item_none": [None],
        "item_string": ["not-an-object"],
        "item_empty_dict": [{}],
        "extra_key": [{"rule_id": sentinel, "status": "TRIGGERED", "extra": "value"}],
        "missing_status": [{"rule_id": sentinel}],
        "missing_rule_id": [{"status": "TRIGGERED"}],
        "blank_rule": [{"rule_id": "", "status": "TRIGGERED"}],
        "space_rule": [{"rule_id": "   ", "status": "TRIGGERED"}],
        "leading_space_rule": [{"rule_id": " leading", "status": "TRIGGERED"}],
        "trailing_space_rule": [{"rule_id": f"{sentinel} ", "status": "TRIGGERED"}],
        "long_rule": [{"rule_id": long_rule, "status": "TRIGGERED"}],
        "control_rule": [{"rule_id": "bad\x01id", "status": "TRIGGERED"}],
        "non_ascii_rule": [{"rule_id": "gtt-é", "status": "TRIGGERED"}],
        "non_string_rule": [{"rule_id": 123, "status": "TRIGGERED"}],
        "bad_status_lower": [{"rule_id": sentinel, "status": "triggered"}],
        "bad_status_complete": [{"rule_id": sentinel, "status": "COMPLETE"}],
        "bad_status_executed": [
            {"rule_id": sentinel, "status": "TRIGGERED & EXECUTED"}
        ],
        "bad_status_new": [{"rule_id": sentinel, "status": "NEW"}],
        "bad_status_none": [{"rule_id": sentinel, "status": None}],
        "bad_status_int": [{"rule_id": sentinel, "status": 1}],
        "duplicate": [
            {"rule_id": sentinel, "status": "TRIGGERED"},
            {"rule_id": sentinel, "status": "CANCELLED"},
        ],
        "oversize": hundred_one,
        "extra_duplicate_json_key": None,
    }
    if value_marker == "extra_duplicate_json_key":
        path = _write_owner_private(
            tmp_path,
            raw=(
                '{"schema":"rotation4-owner-attestation@v1",'
                '"account_id":"synthetic-account",'
                '"confirmed_by":"synthetic-owner",'
                f'"attested_at":"{ATTESTED_AT}",'
                '"reference":"synthetic-owner-attestation-1",'
                '"cash_reserve_bps":500,'
                '"attested_utilised_payout_paise":0,'
                '"accept_null_utilised_as_zero":true,'
                '"accept_warning_only_action_coverage":true,'
                '"gtt_status_confirmations":['
                f'{{"rule_id":"{sentinel}","status":"TRIGGERED",'
                f'"rule_id":"{sentinel}"}}]}}'
            ).encode(),
            name="gtt-bad-dup-json.json",
        )
    else:
        path = _write_owner_private(
            tmp_path,
            _attestation_doc(gtt_status_confirmations=values[value_marker]),
            name=f"gtt-bad-{value_marker}.json",
        )
    with pytest.raises(readiness.ReadinessError) as excinfo:
        readiness._load_owner_attestation(path, now=NOW)
    assert excinfo.value.code == "OWNER_ATTESTATION_INVALID"
    assert str(excinfo.value) == "OWNER_ATTESTATION_INVALID"
    text = str(excinfo.value) + repr(excinfo.value)
    assert sentinel not in text
    assert long_rule not in text


def test_transform_gtt_confirmation_maps_blank_rows_and_preserves_metadata(
    tmp_path,
):
    raw_rows = (
        _gtt_row("gtt-1", ""),
        _gtt_row("gtt-2", "NEW"),
        _gtt_row("gtt-3", None, symbol=HOLDING),
        _gtt_row("gtt-4", "   ", symbol=OFF_LIST),
    )
    section = readiness.SectionRead(
        status="OK",
        rows=raw_rows,
        limitation="SYNTHETIC_GTT_LIMITATION",
        pagination_complete=True,
        limitations=("SYNTHETIC_GTT_META_2",),
    )
    raw = _raw_snapshot(gtts_section=section)
    document = _owner_doc(
        tmp_path,
        gtt_status_confirmations=[
            {"rule_id": "gtt-1", "status": "TRIGGERED"},
            {"rule_id": "gtt-3", "status": "CANCELED"},
            {"rule_id": "gtt-4", "status": "EXPIRED"},
        ],
    )
    transformed = _transform(raw, document)
    assert raw.gtts.rows[0]["status"] == ""
    assert raw.gtts.rows[2]["status"] is None
    assert transformed.gtts.status == "OK"
    assert transformed.gtts.limitation == "SYNTHETIC_GTT_LIMITATION"
    assert transformed.gtts.pagination_complete is True
    assert transformed.gtts.limitations == ("SYNTHETIC_GTT_META_2",)
    assert len(transformed.gtts.rows) == 4
    assert transformed.gtts.rows[0] == {**raw_rows[0], "status": "TRIGGERED"}
    assert transformed.gtts.rows[1] == raw_rows[1]
    assert transformed.gtts.rows[2] == {**raw_rows[2], "status": "CANCELED"}
    assert transformed.gtts.rows[3] == {**raw_rows[3], "status": "EXPIRED"}
    assert transformed.funds.owner_attestation is True
    assert transformed.funds.owner_attestation_gtt_confirmations == (
        ("gtt-1", "TRIGGERED"),
        ("gtt-3", "CANCELED"),
        ("gtt-4", "EXPIRED"),
    )
    assert (
        transformed.funds.owner_attestation_gtt_confirmations_digest
        == document["gtt_status_confirmations_digest"]
    )
    assert transformed.state_digest() != raw.state_digest()
    assert readiness.verify_delivery_cash(transformed.funds)["blockers"] == []


def test_transform_gtt_confirmation_maps_ui_triggered_executed_blank_row(tmp_path):
    rule_id = "gtt-triggered-ui-1"
    raw = _raw_snapshot(gtts_rows=(_gtt_row(rule_id, ""),))
    document = _owner_doc(
        tmp_path,
        gtt_status_confirmations=[{"rule_id": rule_id, "status": "TRIGGERED_EXECUTED"}],
    )
    transformed = _transform(raw, document)
    assert raw.gtts.rows[0]["status"] == ""
    assert transformed.gtts.rows[0]["status"] == "TRIGGERED_EXECUTED"
    assert transformed.gtts.rows[0]["rule_id"] == rule_id
    assert transformed.gtts.rows[0]["symbol"] == EXTERNAL
    assert readiness.verify_snapshot(transformed)["blockers"] == []
    assert readiness.verify_delivery_cash(transformed.funds)["blockers"] == []
    assert transformed.funds.owner_attestation_gtt_confirmations == (
        (rule_id, "TRIGGERED_EXECUTED"),
    )


@pytest.mark.parametrize(
    "case",
    [
        "unknown_rule",
        "nonblank_active_status",
        "nonblank_active_status_executed",
        "duplicate_rows",
        "mixed_atomic",
        "non_mapping_row",
    ],
)
def test_transform_gtt_confirmation_failures_leave_raw_untouched(tmp_path, case):
    if case == "unknown_rule":
        rows = (_gtt_row("known-rule", ""),)
        confirmations = [{"rule_id": "SECRET-UNKNOWN-RULE-ID", "status": "TRIGGERED"}]
    elif case == "nonblank_active_status":
        rows = (_gtt_row("active-rule", "NEW"),)
        confirmations = [{"rule_id": "active-rule", "status": "TRIGGERED"}]
    elif case == "nonblank_active_status_executed":
        rows = (_gtt_row("active-rule", "NEW"),)
        confirmations = [{"rule_id": "active-rule", "status": "TRIGGERED_EXECUTED"}]
    elif case == "duplicate_rows":
        rows = (
            _gtt_row("duplicate-rule", ""),
            _gtt_row("duplicate-rule", ""),
        )
        confirmations = [{"rule_id": "duplicate-rule", "status": "TRIGGERED"}]
    elif case == "mixed_atomic":
        rows = (
            _gtt_row("atomic-ok", ""),
            _gtt_row("atomic-bad", "NEW"),
        )
        confirmations = [
            {"rule_id": "atomic-ok", "status": "CANCELLED"},
            {"rule_id": "atomic-bad", "status": "CANCELLED"},
        ]
    else:
        rows = ()
        confirmations = [{"rule_id": "SECRET-MISSING-MAPPING", "status": "TRIGGERED"}]
    if case == "non_mapping_row":
        raw = _raw_snapshot(
            gtts_section=readiness.SectionRead(status="OK", rows=("not-a-mapping",))
        )
    else:
        raw = _raw_snapshot(gtts_rows=rows)
    document = _owner_doc(tmp_path, gtt_status_confirmations=confirmations)
    transformed = _transform(raw, document)
    assert transformed.gtts == raw.gtts
    assert transformed.funds.owner_attestation is False
    blockers = readiness.verify_delivery_cash(transformed.funds)["blockers"]
    assert "OWNER_ATTESTATION_GTT_CONFIRMATION_INVALID" in blockers
    assert all("SECRET" not in blocker for blocker in blockers)
    if case != "non_mapping_row":
        snapshot_blockers = readiness.verify_snapshot(transformed)["blockers"]
        assert "OWNER_ATTESTATION_GTT_CONFIRMATION_INVALID" in snapshot_blockers
        if case in {
            "nonblank_active_status",
            "nonblank_active_status_executed",
        }:
            assert transformed.gtts.rows[0]["status"] == "NEW"
        if case in {"unknown_rule", "duplicate_rows", "mixed_atomic"}:
            assert "GTT_STATUS_UNAVAILABLE" in snapshot_blockers


def test_owner_gtt_confirmation_digest_and_recheck_swap_blocks(tmp_path):
    raw = _raw_snapshot(gtts_rows=(_gtt_row("gtt-state-1", ""),))
    first_doc = _owner_doc(
        tmp_path,
        gtt_status_confirmations=[{"rule_id": "gtt-state-1", "status": "CANCELLED"}],
    )
    second_doc = _owner_doc(
        tmp_path,
        gtt_status_confirmations=[{"rule_id": "gtt-state-1", "status": "EXPIRED"}],
    )
    first = _transform(raw, first_doc)
    second = _transform(raw, second_doc)
    assert first.state_digest() != raw.state_digest()
    assert second.state_digest() != raw.state_digest()
    assert first.state_digest() != second.state_digest()
    assert (
        first.funds.owner_attestation_gtt_confirmations_digest
        != second.funds.owner_attestation_gtt_confirmations_digest
    )
    evidence = _evidence()
    blockers = readiness._recheck_blockers(
        first,
        evidence,
        second,
        evidence,
        required_symbols=set(SHORTLIST),
    )
    assert "EVIDENCE_CHANGED_DURING_CALCULATION" in blockers


@pytest.mark.parametrize(
    "mutation",
    ["status_change", "delete_confirmations", "delete_file", "swap_reference"],
)
def test_owner_gtt_confirmation_changes_between_reads_block(tmp_path, mutation):
    case = tmp_path / mutation
    case.mkdir(mode=0o700)
    rule_id = "gtt-mutation-rule-1"
    setup = _owner_setup(
        case,
        doc_overrides={
            "gtt_status_confirmations": [{"rule_id": rule_id, "status": "CANCELLED"}]
        },
        gtts_rows=(_gtt_row(rule_id, ""),),
    )
    evidence = _evidence()
    calls = {"count": 0}

    def reader(root_arg, observed, expected):
        calls["count"] += 1
        if calls["count"] == 2:
            path = setup["owner_path"]
            if mutation == "delete_file":
                path.unlink()
            elif mutation == "status_change":
                _write_owner_private(
                    case,
                    _attestation_doc(
                        gtt_status_confirmations=[
                            {"rule_id": rule_id, "status": "EXPIRED"}
                        ]
                    ),
                )
            elif mutation == "delete_confirmations":
                _write_owner_private(case, _attestation_doc())
            else:
                _write_owner_private(
                    case,
                    _attestation_doc(
                        reference="swapped-owner-attestation",
                        gtt_status_confirmations=[
                            {"rule_id": rule_id, "status": "CANCELED"}
                        ],
                    ),
                )
        return setup["reader"](root_arg, observed, expected)

    result = readiness.run_private_review(
        setup["root"],
        ledger_path=setup["ledger_path"],
        now=NOW,
        owner_attestation_path=setup["owner_path"],
        snapshot_reader=reader,
        market_builder=lambda **_kwargs: evidence,
    )
    report = result["report"]
    assert report["assessment_status"] == "BLOCKED"
    assert "OWNER_ATTESTATION_CHANGED" in report["blockers"]
    assert report["manual_entry_table"] == []
    assert all(rule_id not in blocker for blocker in report["blockers"])


def test_opening_proposal_gtt_confirmation_triggered_blank_row_and_ledger(tmp_path):
    root = tmp_path / "data"
    root.mkdir(mode=0o700)
    rule_id = "gtt-ui-triggered-rule"
    owner_path = _write_owner_private(
        tmp_path,
        _attestation_doc(
            gtt_status_confirmations=[{"rule_id": rule_id, "status": "TRIGGERED"}]
        ),
    )
    raw = _raw_snapshot(gtts_rows=(_gtt_row(rule_id, ""),))
    proposal = readiness.run_opening_proposal(
        root,
        opening_session=OPENING,
        all_holdings_external=True,
        now=NOW,
        owner_attestation_path=owner_path,
        snapshot_reader=lambda _root, _obs, _expected: raw,
    )
    assert proposal["status"] == "AWAITING_OWNER_CONFIRMATION"
    assert proposal["blockers"] == []
    assert not any("GTT" in blocker for blocker in proposal["blockers"])
    assert len(proposal["external_gtts"]) == 1
    assert proposal["external_gtts"][0]["status"] == "TRIGGERED"
    proposal_path = _proposal_file(tmp_path, proposal)
    ledger_path = root / "rotation4-readiness" / "ledger.json"
    initialized = readiness.initialize_private_ledger(
        proposal_path=proposal_path,
        proposal_digest=proposal["proposal_digest"],
        confirmed_by="synthetic-owner",
        reference="owner-confirmation-gtt-1",
        ledger_path=ledger_path,
        confirmed_at=datetime(2026, 12, 24, 16, 5, tzinfo=IST),
    )
    assert initialized["status"] == "LEDGER_INITIALIZED"
    ledger = readiness.load_ledger(ledger_path)
    assert ledger["external_gtts"][0]["status"] == "TRIGGERED"
    assert readiness.replay_ledger(ledger)["status"] == "REPLAY_MATCH"


def test_review_owner_gtt_confirmation_terminal_blank_row_not_blocked(tmp_path):
    rule_id = "gtt-review-cancelled-rule"
    setup = _owner_setup(
        tmp_path,
        doc_overrides={
            "gtt_status_confirmations": [{"rule_id": rule_id, "status": "CANCELLED"}]
        },
        gtts_rows=(_gtt_row(rule_id, ""),),
    )
    evidence = _evidence()
    result = readiness.run_private_review(
        setup["root"],
        ledger_path=setup["ledger_path"],
        now=NOW,
        owner_attestation_path=setup["owner_path"],
        snapshot_reader=setup["reader"],
        market_builder=lambda **_kwargs: evidence,
    )
    report = result["report"]
    assert result["ledger_loaded"] is True
    assert report["assessment_status"] == "OWNER_ATTESTED_REVIEW"
    assert report["blockers"] == []
    assert "OWNER_ATTESTED_GTT_CONFIRMATIONS:1" in report["warnings"]
    assert not any(blocker.startswith("GTT_") for blocker in report["blockers"])
    assert "GTT_STATUS_UNAVAILABLE" not in report["blockers"]
    assert "GTT_STATUS_UNKNOWN" not in report["blockers"]
    assert report["external_gtts"][0]["status"] == "CANCELLED"
    assert report["gtt_reconciliation"]["blockers"] == []

    no_ledger = readiness.run_private_review(
        setup["root"],
        ledger_path=setup["root"] / "missing-ledger.json",
        now=NOW,
        owner_attestation_path=setup["owner_path"],
        snapshot_reader=setup["reader"],
        market_builder=lambda **_kwargs: evidence,
    )
    no_ledger_report = no_ledger["report"]
    assert no_ledger["ledger_loaded"] is False
    assert no_ledger_report["assessment_status"] == "BLOCKED"
    assert "OPENING_LEDGER_MISSING" in no_ledger_report["blockers"]
    assert not any(
        blocker.startswith("GTT_") for blocker in no_ledger_report["blockers"]
    )
    assert "OWNER_ATTESTED_GTT_CONFIRMATIONS:1" in no_ledger_report["warnings"]
    assert no_ledger_report["manual_entry_table"] == []


def test_owner_gtt_confirmation_warning_count_multiple(tmp_path):
    case = tmp_path / "multiple"
    case.mkdir(mode=0o700)
    rows = (
        _gtt_row("gtt-multi-a", ""),
        _gtt_row("gtt-multi-b", "", symbol=HOLDING),
    )
    setup = _owner_setup(
        case,
        doc_overrides={
            "gtt_status_confirmations": [
                {"rule_id": "gtt-multi-a", "status": "CANCELLED"},
                {"rule_id": "gtt-multi-b", "status": "EXPIRED"},
            ]
        },
        gtts_rows=rows,
    )
    result = readiness.run_private_review(
        setup["root"],
        ledger_path=setup["ledger_path"],
        now=NOW,
        owner_attestation_path=setup["owner_path"],
        snapshot_reader=setup["reader"],
        market_builder=lambda **_kwargs: _evidence(),
    )
    report = result["report"]
    assert report["assessment_status"] == "OWNER_ATTESTED_REVIEW"
    assert report["blockers"] == []
    assert "OWNER_ATTESTED_GTT_CONFIRMATIONS:2" in report["warnings"]
    warning_text = " ".join(report["warnings"])
    assert "gtt-multi-a" not in warning_text
    assert "gtt-multi-b" not in warning_text


def test_owner_gtt_confirmation_unknown_rule_report_and_cli_sanitized(
    tmp_path, capsys, monkeypatch
):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    root = tmp_path / "data"
    root.mkdir(mode=0o700)
    row_rule = "SECRET-ROW-RULE-ID-9"
    unknown_rule = "SECRET-UNKNOWN-RULE-ID-8"
    owner_path = _write_owner_private(
        tmp_path,
        _attestation_doc(
            gtt_status_confirmations=[{"rule_id": unknown_rule, "status": "TRIGGERED"}]
        ),
    )
    raw = _raw_snapshot(gtts_rows=(_gtt_row(row_rule, ""),))
    result = readiness.run_private_review(
        root,
        ledger_path=root / "missing-ledger.json",
        now=NOW,
        owner_attestation_path=owner_path,
        snapshot_reader=lambda _root, _obs, _expected: raw,
        market_builder=lambda **_kwargs: _evidence(),
    )
    report = result["report"]
    assert report["assessment_status"] == "BLOCKED"
    assert "OWNER_ATTESTATION_GTT_CONFIRMATION_INVALID" in report["blockers"]
    assert unknown_rule not in " ".join(report["warnings"])
    assert unknown_rule not in " ".join(report["blockers"])
    assert row_rule not in " ".join(report["warnings"])
    assert row_rule not in " ".join(report["blockers"])
    monkeypatch.setattr(
        readiness,
        "run_private_review",
        lambda *_args, **_kwargs: result,
    )
    output = tmp_path / "cache" / "swing-trading-ai-assistant" / "tmp" / "gtt-fail"
    code = readiness.main(
        [
            "review",
            "--data-root",
            str(root),
            "--owner-attestation",
            str(owner_path),
            "--output",
            str(output),
        ]
    )
    assert code == 0
    stdout = capsys.readouterr().out
    assert unknown_rule not in stdout
    assert row_rule not in stdout
    assert json.loads(stdout)["status"] == "BLOCKED"


def test_cli_invalid_gtt_confirmation_rule_id_sanitized(tmp_path, capsys):
    root = tmp_path / "data"
    root.mkdir(mode=0o700)
    sentinel = "SECRET-GTT-RULE-ID-CLI"
    bad = _write_owner_private(
        tmp_path,
        _attestation_doc(
            gtt_status_confirmations=[
                {"rule_id": sentinel, "status": "TRIGGERED"},
                {"rule_id": sentinel, "status": "CANCELLED"},
            ]
        ),
        name="secret-gtt-owner.json",
    )
    code = readiness.main(
        [
            "review",
            "--data-root",
            str(root),
            "--owner-attestation",
            str(bad),
        ]
    )
    assert code == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload == {"status": "BLOCKED", "error": "OWNER_ATTESTATION_INVALID"}
    assert sentinel not in json.dumps(payload)
    assert list(root.rglob("*")) == []


def test_strict_default_blank_gtt_row_is_not_bypassed(tmp_path):
    raw = _raw_snapshot(gtts_rows=(_gtt_row("gtt-strict-default", ""),))
    assert "GTT_STATUS_UNAVAILABLE" in readiness.verify_snapshot(raw)["blockers"]
    root = tmp_path / "data"
    root.mkdir(mode=0o700)
    proposal = readiness.run_opening_proposal(
        root,
        opening_session=OPENING,
        all_holdings_external=True,
        now=NOW,
        snapshot_reader=lambda _root, _obs, _expected: raw,
    )
    assert proposal["status"] == "BLOCKED"
    assert "GTT_STATUS_UNAVAILABLE" in proposal["blockers"]


def test_terminal_gtt_statuses_include_triggered_executed_and_keep_plain_triggered_child_rule():
    expected = frozenset(
        {
            "TRIGGERED",
            "TRIGGERED_EXECUTED",
            "CANCELLED",
            "CANCELED",
            "EXPIRED",
        }
    )
    assert expected == readiness.TERMINAL_GTT_STATUSES
    executed = _gtt_row("gtt-executed", "TRIGGERED_EXECUTED")
    assert readiness._gtt_row_active(executed, {}, "gtt-executed") is False
    assert readiness._classify_gtt_transition("NEW", "TRIGGERED_EXECUTED") == (
        "STATUS_CHANGE",
        True,
        "GTT_SYNC_REQUIRED",
    )
    plain = _gtt_row("gtt-plain", "TRIGGERED")
    snapshot = replace(
        _strict_snapshot(),
        gtts=readiness.SectionRead(status="OK", rows=(executed, plain)),
    )
    assert readiness.verify_snapshot(snapshot)["blockers"] == []
    reconcile = readiness._reconcile_gtts(
        {"account_id": ACCOUNT, "external_gtts": []}, snapshot
    )
    assert reconcile["blockers"] == ["GTT_TRIGGER_CHILD_ORDER_UNRESOLVED"]


def test_owner_gtt_triggered_executed_proposal_and_review_no_child_order(tmp_path):
    case = tmp_path / "executed"
    case.mkdir(mode=0o700)
    rule_id = "gtt-ui-triggered-executed-rule"
    setup = _owner_setup(
        case,
        doc_overrides={
            "gtt_status_confirmations": [
                {"rule_id": rule_id, "status": "TRIGGERED_EXECUTED"}
            ]
        },
        gtts_rows=(_gtt_row(rule_id, ""),),
    )
    assert setup["proposal"]["status"] == "AWAITING_OWNER_CONFIRMATION"
    assert setup["proposal"]["blockers"] == []
    assert setup["proposal"]["external_gtts"][0]["status"] == "TRIGGERED_EXECUTED"
    assert setup["ledger"]["external_gtts"][0]["status"] == "TRIGGERED_EXECUTED"
    assert setup["ledger"]["orders"] == []
    assert setup["ledger"].get("trades", []) == []
    evidence = _evidence()
    result = readiness.run_private_review(
        setup["root"],
        ledger_path=setup["ledger_path"],
        now=NOW,
        owner_attestation_path=setup["owner_path"],
        snapshot_reader=setup["reader"],
        market_builder=lambda **_kwargs: evidence,
    )
    report = result["report"]
    assert report["assessment_status"] == "OWNER_ATTESTED_REVIEW"
    assert report["blockers"] == []
    assert "GTT_TRIGGER_CHILD_ORDER_UNRESOLVED" not in report["blockers"]
    assert "GTT_STATUS_UNAVAILABLE" not in report["blockers"]
    assert "GTT_STATUS_UNKNOWN" not in report["blockers"]
    assert "OWNER_ATTESTED_GTT_CONFIRMATIONS:1" in report["warnings"]
    assert report["external_gtts"][0]["status"] == "TRIGGERED_EXECUTED"
    assert report["gtt_reconciliation"]["blockers"] == []
    rule = report["gtt_reconciliation"]["rules"][0]
    assert rule["broker_status"] == "TRIGGERED_EXECUTED"
    assert rule["classification"] == "MATCHED"
    assert rule["child_order_id"] is None

    no_ledger = readiness.run_private_review(
        setup["root"],
        ledger_path=setup["root"] / "missing-ledger.json",
        now=NOW,
        owner_attestation_path=setup["owner_path"],
        snapshot_reader=setup["reader"],
        market_builder=lambda **_kwargs: evidence,
    )
    no_ledger_report = no_ledger["report"]
    assert no_ledger["ledger_loaded"] is False
    assert no_ledger_report["assessment_status"] == "BLOCKED"
    assert "OPENING_LEDGER_MISSING" in no_ledger_report["blockers"]
    assert not any(
        blocker.startswith("GTT_") for blocker in no_ledger_report["blockers"]
    )
    assert "OWNER_ATTESTED_GTT_CONFIRMATIONS:1" in no_ledger_report["warnings"]
    assert no_ledger_report["manual_entry_table"] == []


def test_owner_gtt_plain_triggered_still_requires_child_order_when_empty(tmp_path):
    case = tmp_path / "plain-triggered"
    case.mkdir(mode=0o700)
    rule_id = "gtt-plain-triggered-rule"
    setup = _owner_setup(
        case,
        doc_overrides={
            "gtt_status_confirmations": [{"rule_id": rule_id, "status": "TRIGGERED"}]
        },
        gtts_rows=(_gtt_row(rule_id, ""),),
    )
    assert setup["proposal"]["status"] == "AWAITING_OWNER_CONFIRMATION"
    assert setup["ledger"]["external_gtts"][0]["status"] == "TRIGGERED"
    result = readiness.run_private_review(
        setup["root"],
        ledger_path=setup["ledger_path"],
        now=NOW,
        owner_attestation_path=setup["owner_path"],
        snapshot_reader=setup["reader"],
        market_builder=lambda **_kwargs: _evidence(),
    )
    report = result["report"]
    assert report["assessment_status"] == "BLOCKED"
    assert "GTT_TRIGGER_CHILD_ORDER_UNRESOLVED" in report["blockers"]
    assert report["manual_entry_table"] == []
    rule = report["gtt_reconciliation"]["rules"][0]
    assert rule["broker_status"] == "TRIGGERED"
    assert rule["child_order_id"] is None

    strict_snapshot = replace(
        _strict_snapshot(),
        gtts=readiness.SectionRead(
            status="OK", rows=(_gtt_row("strict-gtt", "TRIGGERED"),)
        ),
    )
    ledger, _path = _strict_ledger(tmp_path)
    strict_reconcile = readiness.reconcile_ledger_to_snapshot(ledger, strict_snapshot)
    assert "GTT_TRIGGER_CHILD_ORDER_UNRESOLVED" in strict_reconcile["blockers"]


@pytest.mark.parametrize(
    "status",
    [
        "TRIGGERED & EXECUTED",
        "TRIGGERED EXECUTED",
        "triggered_executed",
        "TRIGGERED_EXECUTED ",
        "TRIGGERED_EXECUTED_EXTRA",
        "TRIGGERED&EXECUTED",
        "TRIGGERED_EXECUTED@",
    ],
)
def test_owner_attestation_rejects_ui_literal_and_unknown_executed_statuses(
    tmp_path, status
):
    sentinel = "SECRET-TRIGGERED-RULE-ID"
    path = _write_owner_private(
        tmp_path,
        _attestation_doc(
            gtt_status_confirmations=[{"rule_id": sentinel, "status": status}]
        ),
        name="bad-triggered-status.json",
    )
    with pytest.raises(readiness.ReadinessError) as excinfo:
        readiness._load_owner_attestation(path, now=NOW)
    assert excinfo.value.code == "OWNER_ATTESTATION_INVALID"
    assert str(excinfo.value) == "OWNER_ATTESTATION_INVALID"
    assert sentinel not in str(excinfo.value)
    assert "TRIGGERED" not in str(excinfo.value)
