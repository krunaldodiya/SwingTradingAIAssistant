from __future__ import annotations

import dataclasses
import sys
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import ROUND_CEILING, Decimal
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "research" / "rotation_challenger"))

import rotation4_readiness as readiness  # noqa: E402

IST = ZoneInfo("Asia/Kolkata")
OPENING = "2026-12-18"
REQUEST = datetime(2026, 12, 21, 10, 0, tzinfo=IST)
SESSION_OPEN = datetime(2026, 12, 21, 9, 15, tzinfo=IST)
SESSION_CLOSE = datetime(2026, 12, 21, 15, 30, tzinfo=IST)
TOTAL_CASH = 100_000_000

_MISSING = object()


def _valid_isin(index: int) -> str:
    for check in "0123456789":
        code = f"INE{index:04X}A010{check}"
        if readiness.valid_isin(code):
            return code
    raise AssertionError("no valid test ISIN")


SYMBOLS = ["RELIANCE", "TCS", "INFY"]
INDUSTRIES = ["Energy", "IT", "IT"]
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
assert len(SHORTLIST) == len(SYMBOLS)


def _quote(
    symbol: str = HOLDING,
    *,
    quoted_at=_MISSING,
    retrieved_at=_MISSING,
    last_traded_at=_MISSING,
    **overrides,
) -> readiness.Quote:
    quoted = REQUEST - timedelta(minutes=1) if quoted_at is _MISSING else quoted_at
    retrieved = quoted if retrieved_at is _MISSING else retrieved_at
    last_traded = quoted if last_traded_at is _MISSING else last_traded_at
    security = SECURITIES[symbol]
    values = {
        "symbol": symbol,
        "isin": security.isin,
        "exchange": "NSE",
        "series": "EQ",
        "trading_status": "ACTIVE",
        "bid_paise": 9_990,
        "ask_paise": 10_000,
        "last_paise": 9_995,
        "lower_circuit_paise": 9_000,
        "upper_circuit_paise": 11_000,
        "quoted_at": quoted,
        "retrieved_at": retrieved,
        "last_traded_at": last_traded,
    }
    values.update(overrides)
    return readiness.Quote(**values)


def _validate(
    quote,
    *,
    request_time=REQUEST,
    session_open=SESSION_OPEN,
    original_limit_paise=None,
    security=None,
):
    return readiness._validate_quote(
        quote,
        security or SECURITIES[HOLDING],
        request_time,
        session_open,
        original_limit_paise,
    )


def _action_checks(checked_through: str = "2026-12-21"):
    return {
        symbol: readiness.ActionCheck(
            symbol=symbol,
            isin=SECURITIES[symbol].isin,
            coverage="VERIFIED",
            checked_through=checked_through,
        )
        for symbol in SYMBOLS
    }


def _returns() -> tuple[float, ...]:
    values = [0.01 if i % 2 else -0.009 for i in range(232)]
    values.extend((0.06 if i % 2 else -0.06) for i in range(20))
    return tuple(values)


def _scan() -> readiness.SessionScan:
    sessions = readiness._reference_sessions(OPENING, 252)
    return readiness.SessionScan(
        session=OPENING,
        receipt="receipt-" + OPENING,
        ranking=RANKING,
        shortlist=SHORTLIST,
        securities=SECURITIES,
        closes_paise={
            symbol: (index + 1) * 10_000 for index, symbol in enumerate(SYMBOLS)
        },
        breadth_pct=60.0,
        median_pct=0.0,
        reference_history={
            "25": readiness.ReferenceHistory(
                extra_bps=0,
                sessions=sessions,
                returns=_returns(),
                account_receipt="synthetic-reference-receipt-25",
            ),
            "50": readiness.ReferenceHistory(
                extra_bps=25,
                sessions=sessions,
                returns=_returns(),
                account_receipt="synthetic-reference-receipt-50",
            ),
        },
        liquidity_reference_paise=dict.fromkeys(SYMBOLS, 10_000_000_000),
        action_checks=_action_checks(),
        calendar_verified=True,
    )


def _calendar(scan) -> tuple[str, ...]:
    sessions = {"2026-12-21"}
    for history in scan.reference_history.values():
        sessions.update(history.sessions)
    return tuple(sorted(sessions))


def _open_evidence(
    request_time: datetime = REQUEST,
    *,
    quotes: dict[str, readiness.Quote] | None = None,
    scan: readiness.SessionScan | None = None,
) -> readiness.MarketEvidence:
    open_scan = scan or _scan()
    if quotes is None:
        quoted = request_time - timedelta(minutes=1)
        quotes = {
            symbol: _quote(
                symbol,
                quoted_at=quoted,
                retrieved_at=quoted,
                last_traded_at=quoted,
            )
            for symbol in SYMBOLS
        }
    return readiness.MarketEvidence(
        request_time=request_time,
        market_state="OPEN",
        calendar_verified=True,
        latest_completed_session=OPENING,
        current_session_open=SESSION_OPEN,
        current_session_close=SESSION_CLOSE,
        scans={OPENING: open_scan},
        quotes=quotes,
        exchange_sessions=_calendar(open_scan),
    )


def _funds(observed_at: datetime) -> readiness.FundsSnapshot:
    return readiness.FundsSnapshot(
        provider_status="OK",
        available_paise=TOTAL_CASH,
        net_paise=TOTAL_CASH,
        utilised_payout_paise=0,
        payout_status="NONE",
        semantics={
            "available_includes_unsettled_credits": False,
            "available_includes_blocked": False,
            "available_includes_reservations": False,
            "available_includes_borrowings": False,
            "available_includes_collateral": False,
        },
        withdrawable_paise=TOTAL_CASH,
        observed_at=observed_at.isoformat(),
        statement_reference="statement-1",
    )


def _snapshot(observed_at: datetime) -> readiness.BrokerSnapshot:
    return readiness.BrokerSnapshot(
        account_id="synthetic-account",
        observed_at=observed_at,
        funds=_funds(observed_at),
        holdings=readiness.SectionRead(
            status="OK",
            rows=(
                {
                    "symbol": HOLDING,
                    "isin": SECURITIES[HOLDING].isin,
                    "settled_shares": 20,
                    "unsettled_shares": 0,
                },
            ),
        ),
        positions=readiness.SectionRead(status="CONFIRMED_EMPTY"),
        orders=readiness.SectionRead(status="CONFIRMED_EMPTY"),
        trades=readiness.SectionRead(status="CONFIRMED_EMPTY"),
        gtts=readiness.SectionRead(status="CONFIRMED_EMPTY"),
    )


def _ledger(tmp_path: Path):
    observed = datetime(2026, 12, 18, 15, 45, tzinfo=IST)
    proposal = readiness.propose_opening_inventory(
        account_id="synthetic-account",
        opening_session=OPENING,
        snapshot=_snapshot(observed),
        strategy_assignments=[
            {
                "lot_id": "open-1",
                "symbol": HOLDING,
                "isin": SECURITIES[HOLDING].isin,
                "allocation": "0",
                "shares": 20,
            }
        ],
        source_receipts=["statement-receipt-1"],
    )
    assert proposal["status"] == "AWAITING_OWNER_CONFIRMATION"
    ledger = readiness.initialize_ledger(
        proposal,
        readiness.Confirmation(
            approved=True,
            proposal_digest=proposal["proposal_digest"],
            confirmed_by="synthetic-owner",
            confirmed_at=datetime(2026, 12, 18, 16, 0, tzinfo=IST),
            reference="confirmation-1",
        ),
        path=tmp_path / "ledger.json",
    )
    return ledger


def _run_review(ledger, snapshot, evidence, request_time=REQUEST):
    return readiness.run_review(
        ledger,
        snapshot,
        evidence,
        request_time=request_time,
        recheck=lambda: (snapshot, evidence),
    )


def _epoch_millis(value: datetime) -> int:
    delta = value - datetime(1970, 1, 1, tzinfo=UTC)
    return (delta.days * 86_400 + delta.seconds) * 1_000 + delta.microseconds // 1_000


def _fake_quote_row(
    *,
    last_trade_ms: int,
    quote_time: datetime | None = None,
    retrieved_at: datetime | None = None,
):
    quote_time = quote_time or datetime(2026, 12, 22, 4, 0, 0, tzinfo=UTC)
    retrieved_at = retrieved_at or quote_time + timedelta(seconds=1)
    return SimpleNamespace(
        best_bid=Decimal("99.90"),
        best_ask=Decimal("100.00"),
        last_price=Decimal("99.95"),
        lower_circuit_limit=Decimal("90.00"),
        upper_circuit_limit=Decimal("110.00"),
        quote_timestamp=quote_time,
        retrieved_at=retrieved_at,
        last_trade_time_millis=last_trade_ms,
    )


def _patch_reader(monkeypatch, rows_by_symbol, calls=None):
    class FakeProvider:
        def get_access_token(self):
            return "synthetic-token"

    class FakeTransport:
        def __init__(self, **_kwargs):
            pass

    class FakeClient:
        def __init__(self, transport, *, clock):
            pass

        def fetch(self, isin, symbol, token):
            if calls is not None:
                calls.append((isin, symbol))
            result = rows_by_symbol[symbol]
            if isinstance(result, Exception):
                raise result
            return result

    def fake_statuses(securities, symbols, token, now):
        return dict.fromkeys(symbols, "UNVERIFIED"), set()

    monkeypatch.setattr(
        "swing_trading_ai_assistant.market_data.credentials."
        "EnvironmentAccessTokenProvider",
        FakeProvider,
    )
    monkeypatch.setattr(
        "swing_trading_ai_assistant.market_data.http.UrllibHttpTransport",
        FakeTransport,
    )
    monkeypatch.setattr(
        "swing_trading_ai_assistant.market_data.upstox_full_quote_v3."
        "UpstoxFullQuoteV3Client",
        FakeClient,
    )
    monkeypatch.setattr(readiness, "_read_public_quote_trading_statuses", fake_statuses)


def _plan_quote(symbol: str, *, bid: int, ask: int, last: int) -> readiness.Quote:
    return readiness.Quote(
        symbol=symbol,
        isin=_valid_isin(10),
        exchange="NSE",
        series="EQ",
        trading_status="ACTIVE",
        bid_paise=bid,
        ask_paise=ask,
        last_paise=last,
        lower_circuit_paise=9_000,
        upper_circuit_paise=11_000,
        quoted_at=REQUEST - timedelta(minutes=1),
        retrieved_at=REQUEST - timedelta(minutes=1),
        last_traded_at=REQUEST - timedelta(minutes=1),
    )


def test_quote_contract_state_payload_and_digest_sensitivity():
    quote = _quote()
    field_names = [field.name for field in dataclasses.fields(readiness.Quote)]
    assert field_names[-3:] == ["quoted_at", "retrieved_at", "last_traded_at"]
    with pytest.raises(TypeError):
        readiness.Quote(
            **{
                key: value
                for key, value in quote.__dict__.items()
                if key != "last_traded_at"
            }
        )
    assert quote.state_payload() == {
        "symbol": quote.symbol,
        "isin": quote.isin,
        "exchange": quote.exchange,
        "series": quote.series,
        "trading_status": quote.trading_status,
        "bid_paise": quote.bid_paise,
        "ask_paise": quote.ask_paise,
        "last_paise": quote.last_paise,
        "lower_circuit_paise": quote.lower_circuit_paise,
        "upper_circuit_paise": quote.upper_circuit_paise,
    }
    evidence = _open_evidence(quotes={HOLDING: quote})
    shifted = replace(
        quote, last_traded_at=quote.last_traded_at + timedelta(milliseconds=1)
    )
    shifted_evidence = _open_evidence(quotes={HOLDING: shifted})
    assert evidence.state_digest() == shifted_evidence.state_digest()
    assert evidence.digest() != shifted_evidence.digest()


def test_public_quote_reader_maps_exact_millisecond_utc_and_blocks_epoch(monkeypatch):
    target = datetime(2026, 12, 22, 4, 0, 0, 123_000, tzinfo=UTC)
    rows = {
        HOLDING: _fake_quote_row(
            last_trade_ms=_epoch_millis(target),
            quote_time=target,
            retrieved_at=target + timedelta(seconds=1),
        )
    }
    _patch_reader(monkeypatch, rows)
    quotes, error, warnings = readiness._read_public_open_quotes(
        {HOLDING: SECURITIES[HOLDING]}, {HOLDING}
    )
    assert error is None
    assert warnings == {"QUOTE_TRADING_STATUS_NOT_PROVIDED_BY_UPSTOX_FULL_QUOTE_V3"}
    quote = quotes[HOLDING]
    assert quote.last_traded_at == target
    assert quote.last_traded_at.utcoffset() == timedelta(0)
    assert quote.quoted_at == target
    assert quote.retrieved_at == target + timedelta(seconds=1)
    assert quote.trading_status == "UNVERIFIED"
    assert quote.bid_paise == 9_990
    assert quote.ask_paise == 10_000
    assert quote.last_paise == 9_995
    assert quote.lower_circuit_paise == 9_000
    assert quote.upper_circuit_paise == 11_000

    epoch_time = datetime(2026, 12, 21, 9, 30, tzinfo=IST)
    monkeypatch_rows = {
        HOLDING: _fake_quote_row(
            last_trade_ms=0,
            quote_time=epoch_time,
            retrieved_at=epoch_time,
        )
    }
    _patch_reader(monkeypatch, monkeypatch_rows)
    epoch_quotes, epoch_error, _ = readiness._read_public_open_quotes(
        {HOLDING: SECURITIES[HOLDING]}, {HOLDING}
    )
    epoch_quote = epoch_quotes[HOLDING]
    assert epoch_error is None
    assert epoch_quote.last_traded_at == datetime(1970, 1, 1, tzinfo=UTC)
    issues, row = _validate(epoch_quote)
    assert "QUOTE_BEFORE_OPEN" in issues
    assert "QUOTE_LAST_TRADE_STALE" in issues
    assert row["status"] == "BLOCKED"


def test_public_quote_reader_skips_overflow_and_preserves_status_warning(monkeypatch):
    target = datetime(2026, 12, 22, 4, 0, 0, 123_000, tzinfo=UTC)
    rows = {
        HOLDING: _fake_quote_row(last_trade_ms=(1 << 63) - 1),
        "TCS": _fake_quote_row(last_trade_ms=_epoch_millis(target)),
    }
    _patch_reader(monkeypatch, rows)
    quotes, error, warnings = readiness._read_public_open_quotes(
        {HOLDING: SECURITIES[HOLDING], "TCS": SECURITIES["TCS"]},
        {HOLDING, "TCS"},
    )
    assert error is None
    assert set(quotes) == {"TCS"}
    assert quotes["TCS"].trading_status == "UNVERIFIED"
    assert "QUOTE_PROVIDER_SYMBOL_INVALID" in warnings
    assert "QUOTE_TRADING_STATUS_NOT_PROVIDED_BY_UPSTOX_FULL_QUOTE_V3" in warnings


def test_public_quote_reader_requests_only_shortlist_and_missing_token_unchanged(
    monkeypatch,
):
    target = datetime(2026, 12, 22, 4, 0, 0, 123_000, tzinfo=UTC)
    rows = {
        HOLDING: _fake_quote_row(last_trade_ms=_epoch_millis(target)),
        "TCS": _fake_quote_row(last_trade_ms=_epoch_millis(target)),
        "INFY": _fake_quote_row(last_trade_ms=_epoch_millis(target)),
    }
    calls = []
    _patch_reader(monkeypatch, rows, calls)
    requested = {HOLDING, "TCS"}
    quotes, error, _ = readiness._read_public_open_quotes(
        SECURITIES,
        requested,
    )
    assert error is None
    assert set(quotes) == requested
    assert calls == [(SECURITIES[symbol].isin, symbol) for symbol in sorted(requested)]


def test_public_quote_reader_without_token_reports_unavailable(monkeypatch):
    monkeypatch.delenv("UPSTOX_ACCESS_TOKEN", raising=False)
    quotes, error, warnings = readiness._read_public_open_quotes(
        {HOLDING: SECURITIES[HOLDING]}, {HOLDING}
    )
    assert quotes == {}
    assert error == "QUOTE_PROVIDER_UNAVAILABLE"
    assert warnings == {"QUOTE_PROVIDER_UNAVAILABLE"}


def test_recheck_last_traded_at_invalid_rollback_and_forward_no_economic_change(
    tmp_path,
):
    ledger = _ledger(tmp_path)
    first_request = REQUEST
    first_snapshot = _snapshot(first_request - timedelta(minutes=5))
    first_quoted = first_request - timedelta(minutes=1)
    first_quotes = {
        symbol: _quote(
            symbol,
            quoted_at=first_quoted,
            retrieved_at=first_quoted,
            last_traded_at=first_request - timedelta(minutes=1, seconds=10),
        )
        for symbol in SYMBOLS
    }
    first_evidence = _open_evidence(first_request, quotes=first_quotes)
    second_request = first_request + timedelta(minutes=2)
    second_snapshot = _snapshot(second_request - timedelta(minutes=1))
    second_quoted = second_request - timedelta(minutes=1)
    forward_quotes = {
        symbol: _quote(
            symbol,
            quoted_at=second_quoted,
            retrieved_at=second_quoted,
            last_traded_at=second_request - timedelta(minutes=1, seconds=10),
        )
        for symbol in SYMBOLS
    }
    forward_evidence = _open_evidence(second_request, quotes=forward_quotes)
    assert first_evidence.state_digest() == forward_evidence.state_digest()
    assert first_evidence.digest() != forward_evidence.digest()
    forward = readiness.run_review(
        ledger,
        first_snapshot,
        first_evidence,
        request_time=first_request,
        recheck=lambda: (second_snapshot, forward_evidence),
    )
    assert forward["assessment_status"] == "VERIFIED_REVIEW"
    assert "EVIDENCE_CHANGED_DURING_CALCULATION" not in forward["blockers"]
    assert "RECHECK_CLOCK_ROLLBACK" not in forward["blockers"]

    invalid_first_quotes = dict(first_quotes)
    invalid_first_quotes[HOLDING] = replace(
        invalid_first_quotes[HOLDING], last_traded_at=None
    )
    invalid_first = readiness.run_review(
        ledger,
        first_snapshot,
        _open_evidence(first_request, quotes=invalid_first_quotes),
        request_time=first_request,
        recheck=lambda: (second_snapshot, forward_evidence),
    )
    assert "RECHECK_OBSERVATION_INVALID" in invalid_first["blockers"]
    assert invalid_first["manual_entry_table"] == []

    naive_second_quotes = dict(forward_quotes)
    naive_second_quotes[HOLDING] = replace(
        naive_second_quotes[HOLDING],
        last_traded_at=datetime(2026, 12, 21, 10, 1),
    )
    naive_second = readiness.run_review(
        ledger,
        first_snapshot,
        first_evidence,
        request_time=first_request,
        recheck=lambda: (
            second_snapshot,
            _open_evidence(second_request, quotes=naive_second_quotes),
        ),
    )
    assert "RECHECK_OBSERVATION_INVALID" in naive_second["blockers"]
    assert naive_second["manual_entry_table"] == []

    rolled_quotes = dict(forward_quotes)
    rolled_quotes[HOLDING] = replace(
        rolled_quotes[HOLDING],
        last_traded_at=first_request - timedelta(minutes=2),
    )
    rolled = readiness.run_review(
        ledger,
        first_snapshot,
        first_evidence,
        request_time=first_request,
        recheck=lambda: (
            second_snapshot,
            _open_evidence(second_request, quotes=rolled_quotes),
        ),
    )
    assert "RECHECK_CLOCK_ROLLBACK" in rolled["blockers"]
    assert "EVIDENCE_CHANGED_DURING_CALCULATION" not in rolled["blockers"]
    assert rolled["manual_entry_table"] == []


def test_validate_quote_none_baseline_and_timestamp_validation():
    security = SECURITIES[HOLDING]
    assert readiness._validate_quote(None, security, REQUEST, SESSION_OPEN, None) == (
        ["QUOTE_UNAVAILABLE"],
        {"status": "UNAVAILABLE"},
    )
    base = _quote()
    issues, row = _validate(base)
    assert issues == []
    assert row == {
        "status": "VERIFIED",
        "symbol": base.symbol,
        "isin": base.isin,
        "bid_paise": base.bid_paise,
        "ask_paise": base.ask_paise,
        "last_paise": base.last_paise,
        "quoted_at": base.quoted_at.isoformat(),
        "retrieved_at": base.retrieved_at.isoformat(),
        "issues": [],
    }
    for field in ("quoted_at", "retrieved_at", "last_traded_at"):
        for bad in (
            None,
            datetime(2026, 12, 21, 9, 59),
            "not-a-datetime",
            1_000,
        ):
            issues, row = _validate(replace(base, **{field: bad}))
            assert issues == ["QUOTE_TIMESTAMP_INVALID"]
            assert row == {"status": "INVALID_TIMESTAMP"}
    partial = SimpleNamespace(
        quoted_at=base.quoted_at,
        retrieved_at=base.retrieved_at,
        symbol=base.symbol,
        isin=base.isin,
        exchange=base.exchange,
        series=base.series,
    )
    assert readiness._validate_quote(
        partial, security, REQUEST, SESSION_OPEN, None
    ) == (
        ["QUOTE_TIMESTAMP_INVALID"],
        {"status": "INVALID_TIMESTAMP"},
    )
    for bad_request in (None, datetime(2026, 12, 21, 10, 0), "bad"):
        assert readiness._validate_quote(
            base, security, bad_request, SESSION_OPEN, None
        ) == (
            ["QUOTE_TIMESTAMP_INVALID"],
            {"status": "INVALID_TIMESTAMP"},
        )


def test_validate_quote_freshness_boundaries():
    max_age = readiness.QUOTE_MAX_AGE
    assert max_age == timedelta(minutes=15)
    exact = REQUEST - max_age
    fresh = REQUEST - timedelta(minutes=1)
    assert (
        _validate(_quote(quoted_at=exact, retrieved_at=exact, last_traded_at=exact))[0]
        == []
    )
    assert (
        _validate(_quote(quoted_at=exact, retrieved_at=fresh, last_traded_at=exact))[0]
        == []
    )
    assert (
        _validate(_quote(quoted_at=fresh, retrieved_at=fresh, last_traded_at=exact))[0]
        == []
    )
    over = exact - timedelta(microseconds=1)
    quoted_over = _validate(
        _quote(quoted_at=over, retrieved_at=fresh, last_traded_at=over)
    )[0]
    assert "QUOTE_STALE" in quoted_over
    assert "QUOTE_LAST_TRADE_STALE" in quoted_over
    retrieved_over = _validate(
        _quote(
            quoted_at=exact - timedelta(microseconds=2),
            retrieved_at=over,
            last_traded_at=exact - timedelta(microseconds=2),
        )
    )[0]
    assert "QUOTE_STALE" in retrieved_over
    last_over = _validate(
        _quote(quoted_at=fresh, retrieved_at=fresh, last_traded_at=over)
    )[0]
    assert last_over == ["QUOTE_LAST_TRADE_STALE"]


def test_validate_quote_preopen_and_rollback_ordering():
    before = SESSION_OPEN - timedelta(minutes=1)
    request_before = _validate(
        _quote(
            quoted_at=before - timedelta(minutes=1),
            retrieved_at=before - timedelta(minutes=1),
            last_traded_at=before - timedelta(minutes=1),
        ),
        request_time=before,
    )[0]
    assert "QUOTE_BEFORE_OPEN" in request_before
    early_request = SESSION_OPEN + timedelta(minutes=5)
    quoted_before = _validate(
        _quote(
            quoted_at=SESSION_OPEN - timedelta(seconds=1),
            retrieved_at=SESSION_OPEN + timedelta(seconds=10),
            last_traded_at=SESSION_OPEN - timedelta(seconds=2),
        ),
        request_time=early_request,
    )[0]
    assert quoted_before == ["QUOTE_BEFORE_OPEN"]
    retrieved_before = _validate(
        _quote(
            quoted_at=SESSION_OPEN - timedelta(seconds=2),
            retrieved_at=SESSION_OPEN - timedelta(seconds=1),
            last_traded_at=SESSION_OPEN - timedelta(seconds=2),
        ),
        request_time=early_request,
    )[0]
    assert retrieved_before == ["QUOTE_BEFORE_OPEN"]
    last_before = _validate(
        _quote(
            quoted_at=SESSION_OPEN + timedelta(seconds=10),
            retrieved_at=SESSION_OPEN + timedelta(seconds=20),
            last_traded_at=SESSION_OPEN - timedelta(seconds=1),
        ),
        request_time=early_request,
    )[0]
    assert last_before == ["QUOTE_BEFORE_OPEN"]

    last_after_quote = _validate(
        _quote(
            quoted_at=REQUEST - timedelta(minutes=1),
            retrieved_at=REQUEST - timedelta(seconds=30),
            last_traded_at=REQUEST - timedelta(seconds=30),
        )
    )[0]
    assert last_after_quote == ["QUOTE_TIME_ROLLBACK"]
    quote_after_retrieved = _validate(
        _quote(
            quoted_at=REQUEST - timedelta(minutes=1),
            retrieved_at=REQUEST - timedelta(minutes=2),
            last_traded_at=REQUEST - timedelta(minutes=2),
        )
    )[0]
    assert quote_after_retrieved == ["QUOTE_TIME_ROLLBACK"]
    retrieved_after_request = _validate(
        _quote(
            quoted_at=REQUEST - timedelta(minutes=1),
            retrieved_at=REQUEST + timedelta(seconds=1, microseconds=1),
            last_traded_at=REQUEST - timedelta(minutes=1),
        )
    )[0]
    assert retrieved_after_request == ["QUOTE_TIME_ROLLBACK"]
    assert (
        _validate(
            _quote(
                quoted_at=REQUEST - timedelta(minutes=1),
                retrieved_at=REQUEST + timedelta(seconds=1),
                last_traded_at=REQUEST - timedelta(minutes=1),
            )
        )[0]
        == []
    )


def test_validate_quote_trading_status_and_price_field_matrix():
    base = _quote()
    for status in ("ACTIVE", "TRADING", "OPEN", "active", "trading", "open"):
        issues, _ = _validate(replace(base, trading_status=status))
        assert "QUOTE_TRADING_STATUS_BLOCKED" not in issues
    for status in ("UNVERIFIED", "SUSPENDED", "HALTED", ""):
        issues, _ = _validate(replace(base, trading_status=status))
        assert issues == ["QUOTE_TRADING_STATUS_BLOCKED"]
    for status in (None, 1, True, b"ACTIVE", ["ACTIVE"], {"status": "ACTIVE"}):
        issues, row = _validate(replace(base, trading_status=status))
        assert issues == ["QUOTE_TRADING_STATUS_BLOCKED"]
        assert row["status"] == "BLOCKED"

    for field in (
        "bid_paise",
        "ask_paise",
        "lower_circuit_paise",
        "upper_circuit_paise",
    ):
        for bad in (True, False, "10000", 10_000.0, None, -1):
            issues, row = _validate(replace(base, **{field: bad}))
            assert "QUOTE_CIRCUIT_OR_CROSSED" in issues, (field, bad, issues)
            assert row["status"] == "BLOCKED"
    for overrides in (
        {"lower_circuit_paise": 0},
        {"lower_circuit_paise": 10_000, "upper_circuit_paise": 10_000},
        {"bid_paise": 9_000},
        {"bid_paise": 8_999},
        {"bid_paise": 10_010, "ask_paise": 10_000},
        {"ask_paise": 11_000},
    ):
        issues, _ = _validate(replace(base, **overrides))
        assert "QUOTE_CIRCUIT_OR_CROSSED" in issues, (overrides, issues)
    assert (
        _validate(replace(base, bid_paise=9_990, ask_paise=10_000, last_paise=9_950))[0]
        == []
    )
    assert (
        _validate(replace(base, bid_paise=10_000, ask_paise=10_000, last_paise=10_000))[
            0
        ]
        == []
    )
    for bad in (True, False, "9995", 9_995.0, None, 0, -1):
        issues, _ = _validate(replace(base, last_paise=bad))
        assert issues == ["QUOTE_LAST_OUTSIDE_CIRCUIT"]
    for last in (9_000, 11_000, 8_999, 11_001):
        issues, _ = _validate(replace(base, last_paise=last))
        assert issues == ["QUOTE_LAST_OUTSIDE_CIRCUIT"]


def test_validate_quote_identity_limit_and_deterministic_issue_order():
    base = _quote()
    for field, value in (
        ("symbol", "OTHER"),
        ("isin", SECURITIES["TCS"].isin),
        ("exchange", "BSE"),
        ("series", "BE"),
    ):
        issues, _ = _validate(replace(base, **{field: value}))
        assert issues == ["QUOTE_IDENTITY_MISMATCH"]
    assert _validate(base, original_limit_paise=10_000)[0] == []
    above_limit = replace(base, bid_paise=9_990, ask_paise=10_001)
    issues, _ = _validate(above_limit, original_limit_paise=10_000)
    assert issues == ["QUOTE_ABOVE_ORIGINAL_LIMIT"]
    assert _validate(above_limit)[0] == []

    combined = replace(
        base,
        symbol="OTHER",
        trading_status="SUSPENDED",
        bid_paise=10_010,
        ask_paise=10_001,
        last_paise=11_500,
        quoted_at=SESSION_OPEN - timedelta(minutes=1),
        retrieved_at=REQUEST - timedelta(minutes=20),
        last_traded_at=SESSION_OPEN - timedelta(seconds=30),
    )
    issues, row = _validate(combined, original_limit_paise=10_000)
    assert issues == [
        "QUOTE_IDENTITY_MISMATCH",
        "QUOTE_TRADING_STATUS_BLOCKED",
        "QUOTE_CIRCUIT_OR_CROSSED",
        "QUOTE_LAST_OUTSIDE_CIRCUIT",
        "QUOTE_TIME_ROLLBACK",
        "QUOTE_BEFORE_OPEN",
        "QUOTE_STALE",
        "QUOTE_LAST_TRADE_STALE",
        "QUOTE_ABOVE_ORIGINAL_LIMIT",
    ]
    assert row["status"] == "BLOCKED"
    assert _validate(combined, original_limit_paise=10_000)[0] == issues


def test_plan_active_allocation_open_buy_ask_and_exact_participation_floor():
    quote = _plan_quote("A", bid=10_100, ask=10_125, last=10_112)
    kwargs = {
        "allocation": "0",
        "strategy_holdings": {},
        "cash_paise": 10_000_000,
        "weights": {"A": 0.5},
        "closes_paise": {"A": 10_000},
        "stress_bps": 0,
        "market_state": "OPEN",
    }
    limit = readiness._tick_limit(10_000)
    assert limit == 10_300
    exact_reference = 5 * 200 * limit
    plan = readiness.plan_active_allocation(
        **kwargs,
        quotes={"A": quote},
        liquidity_reference_paise={"A": exact_reference},
    )
    row = plan["rows"]["A"]
    assert row["requested_change"] == 500
    assert row["execution_price_paise"] == 10_125
    assert row["limit_price_paise"] == limit
    assert row["volume_limited_change"] == 5
    assert row["planned_change"] == 5
    assert row["action"] == "BUY"
    assert row["reserved_cost"] > 10_125 * 5
    assert row["estimated_cash_effect_paise"] == -row["reserved_cost"]

    floored = readiness.plan_active_allocation(
        **kwargs,
        quotes={"A": quote},
        liquidity_reference_paise={"A": exact_reference - 1},
    )
    assert floored["rows"]["A"]["volume_limited_change"] == 4

    zero = readiness.plan_active_allocation(
        **kwargs,
        quotes={"A": quote},
        liquidity_reference_paise={"A": 10_000},
    )
    zero_row = zero["rows"]["A"]
    assert zero_row["volume_limited_change"] == 0
    assert zero_row["planned_change"] == 0
    assert zero_row["action"] == "BLOCKED"
    assert zero_row["reason"] == "LIQUIDITY_CAP_ZERO"

    ceiling_quote = _plan_quote("A", bid=10_200, ask=limit, last=10_250)
    ceiling = readiness.plan_active_allocation(
        **kwargs,
        liquidity_reference_paise={"A": 10**13},
        quotes={"A": ceiling_quote},
    )
    assert ceiling["rows"]["A"]["execution_price_paise"] == limit
    assert ceiling["rows"]["A"]["limit_price_paise"] == limit
    with pytest.raises(readiness.ReadinessError) as exc:
        readiness.plan_active_allocation(
            **kwargs,
            liquidity_reference_paise={"A": 10**13},
            quotes={"A": replace(quote, bid_paise=10_300, ask_paise=10_301)},
        )
    assert exc.value.code == "QUOTE_ABOVE_ORIGINAL_LIMIT"


def test_plan_active_allocation_fee_inclusive_reservation_and_sale_proceeds():
    ask = 10_000
    stress_bps = 25
    stress = Decimal(stress_bps) / Decimal(20_000)
    price = Decimal(ask) / Decimal(100)
    cost10 = int(
        (readiness.delivery_costs.buy_total(price, 10, stress) * 100).to_integral_value(
            rounding=ROUND_CEILING
        )
    )
    cost9 = int(
        (readiness.delivery_costs.buy_total(price, 9, stress) * 100).to_integral_value(
            rounding=ROUND_CEILING
        )
    )
    cash = cost10 - 1
    assert cost9 <= cash < cost10
    quote = _plan_quote("A", bid=9_990, ask=ask, last=9_995)
    plan = readiness.plan_active_allocation(
        allocation="0",
        strategy_holdings={},
        cash_paise=cash,
        weights={"A": 1.0},
        closes_paise={"A": 10_000},
        liquidity_reference_paise={"A": 10**13},
        stress_bps=stress_bps,
        quotes={"A": quote},
        market_state="OPEN",
    )
    row = plan["rows"]["A"]
    assert row["requested_change"] == 10
    assert row["volume_limited_change"] == 9
    assert row["reserved_cost"] == cost9
    assert row["reserved_cost"] > ask * 9
    assert row["estimated_cash_effect_paise"] == -cost9
    assert row["estimated_fees_paise"] == cost9 - ask * 9
    assert row["reason"] == "CASH_RESERVATION_LIMIT"
    assert plan["reserved_buy_cost_paise"] == cost9
    assert plan["cash_after_reservation_paise"] == cash - cost9

    sale_plan = readiness.plan_active_allocation(
        allocation="0",
        strategy_holdings={"B": 100},
        cash_paise=200_000,
        weights={"A": 0.5},
        closes_paise={"A": 10_000, "B": 10_000},
        liquidity_reference_paise={"A": 10**13, "B": 10**13},
        stress_bps=0,
        quotes={
            "A": _plan_quote("A", bid=9_990, ask=10_000, last=9_995),
            "B": _plan_quote("B", bid=9_900, ask=9_950, last=9_925),
        },
        market_state="OPEN",
    )
    buy_row = sale_plan["rows"]["A"]
    sell_row = sale_plan["rows"]["B"]
    assert buy_row["requested_change"] == 60
    assert 0 < buy_row["planned_change"] < 60
    assert buy_row["volume_limited_change"] == buy_row["planned_change"]
    assert buy_row["reserved_cost"] <= 200_000
    assert sell_row["planned_change"] == -100
    assert sell_row["action"] == "EXIT"
    assert sell_row["estimated_cash_effect_paise"] > 0
    assert (
        sale_plan["unsettled_sale_proceeds_not_reinvested"]
        == sell_row["estimated_cash_effect_paise"]
    )
    assert sale_plan["reserved_buy_cost_paise"] == buy_row["reserved_cost"]
    assert (
        sale_plan["cash_after_reservation_paise"] == 200_000 - buy_row["reserved_cost"]
    )
    assert (
        sale_plan["cash_after_reservation_paise"]
        < sell_row["estimated_cash_effect_paise"]
    )


def test_plan_active_allocation_open_sell_uses_bid_sellable_and_floor_cap():
    bid = 9_900
    quote = _plan_quote("A", bid=bid, ask=9_950, last=9_925)
    plan = readiness.plan_active_allocation(
        allocation="0",
        strategy_holdings={"A": 100},
        cash_paise=1_000_000,
        weights={},
        closes_paise={"A": 10_000},
        liquidity_reference_paise={"A": 10**13},
        stress_bps=0,
        settled_sellable_by_symbol={"A": 40},
        quotes={"A": quote},
        market_state="OPEN",
    )
    row = plan["rows"]["A"]
    assert row["execution_price_paise"] == bid
    assert row["limit_price_paise"] == bid
    assert row["planned_change"] == -40
    assert row["volume_limited_change"] == -40
    assert row["resulting_quantity"] == 60
    assert row["action"] == "TRIM"
    assert row["reason"] == "UNSETTLED_SHARES_LOCKED"
    assert row["estimated_fees_paise"] > 0
    assert row["estimated_cash_effect_paise"] == bid * 40 - row["estimated_fees_paise"]

    exact_reference = 10 * 200 * bid
    capped = readiness.plan_active_allocation(
        allocation="0",
        strategy_holdings={"A": 100},
        cash_paise=1_000_000,
        weights={},
        closes_paise={"A": 10_000},
        liquidity_reference_paise={"A": exact_reference},
        stress_bps=0,
        quotes={"A": quote},
        market_state="OPEN",
    )
    capped_row = capped["rows"]["A"]
    assert capped_row["volume_limited_change"] == -10
    assert capped_row["planned_change"] == -10
    assert capped_row["resulting_quantity"] == 90
    assert capped_row["action"] == "TRIM"
    assert capped_row["reason"] == "LIQUIDITY_CAPPED"
    floored = readiness.plan_active_allocation(
        allocation="0",
        strategy_holdings={"A": 100},
        cash_paise=1_000_000,
        weights={},
        closes_paise={"A": 10_000},
        liquidity_reference_paise={"A": exact_reference - 1},
        stress_bps=0,
        quotes={"A": quote},
        market_state="OPEN",
    )
    assert floored["rows"]["A"]["volume_limited_change"] == -9
    zero = readiness.plan_active_allocation(
        allocation="0",
        strategy_holdings={"A": 100},
        cash_paise=1_000_000,
        weights={},
        closes_paise={"A": 10_000},
        liquidity_reference_paise={"A": 1_000},
        stress_bps=0,
        quotes={"A": quote},
        market_state="OPEN",
    )
    zero_row = zero["rows"]["A"]
    assert zero_row["volume_limited_change"] == 0
    assert zero_row["planned_change"] == 0
    assert zero_row["resulting_quantity"] == 100
    assert zero_row["action"] == "BLOCKED"
    assert zero_row["reason"] == "LIQUIDITY_CAP_ZERO"


def test_open_quote_report_pricing_basis_and_withheld_manual_table(tmp_path):
    ledger = _ledger(tmp_path)
    snapshot = _snapshot(REQUEST - timedelta(minutes=5))
    verified_evidence = _open_evidence()
    verified = _run_review(ledger, snapshot, verified_evidence)
    assert verified["assessment_status"] == "VERIFIED_REVIEW"
    assert verified["blockers"] == []
    assert verified["pricing_basis"] == "VERIFIED_OPEN_QUOTES"
    assert verified["manual_entry_table"]
    assert all(row["status"] == "VERIFIED" for row in verified["quotes"].values())
    verified_text = readiness.render_report_text(verified)
    assert "Pricing basis: VERIFIED_OPEN_QUOTES" in verified_text
    assert "Manual Angel One entry table" in verified_text

    base_quotes = {
        symbol: _quote(
            symbol,
            quoted_at=REQUEST - timedelta(minutes=1),
            retrieved_at=REQUEST - timedelta(minutes=1),
            last_traded_at=REQUEST - timedelta(minutes=1),
        )
        for symbol in SYMBOLS
    }
    unverified_quotes = {
        symbol: replace(quote, trading_status="UNVERIFIED")
        for symbol, quote in base_quotes.items()
    }
    unverified = _run_review(
        ledger,
        snapshot,
        _open_evidence(quotes=unverified_quotes),
    )
    assert unverified["assessment_status"] == "BLOCKED"
    assert "QUOTE_TRADING_STATUS_BLOCKED" in unverified["blockers"]
    assert unverified["pricing_basis"] == "UNVERIFIED_OPEN_QUOTES"
    assert unverified["manual_entry_table"] == []
    assert unverified["allocation_plan"] is None
    assert all(row["planned_change"] is None for row in unverified["holdings"])
    assert all(row["action"] == "NOT_ASSESSED" for row in unverified["holdings"])
    assert all(
        row["status"] == "BLOCKED" and "QUOTE_TRADING_STATUS_BLOCKED" in row["issues"]
        for row in unverified["quotes"].values()
    )
    unverified_text = readiness.render_report_text(unverified)
    assert "Pricing basis: UNVERIFIED_OPEN_QUOTES" in unverified_text
    assert "No verified manual entry rows" in unverified_text

    ask_above_quotes = dict(base_quotes)
    ask_above_quotes[HOLDING] = replace(
        base_quotes[HOLDING],
        bid_paise=10_350,
        ask_paise=10_400,
        last_paise=10_375,
    )
    ask_above_evidence = _open_evidence(quotes=ask_above_quotes)
    market = readiness.verify_market_evidence(
        ask_above_evidence, required_symbols=set(SYMBOLS)
    )
    assert "QUOTE_ABOVE_ORIGINAL_LIMIT" in market["blockers"]
    assert market["quote_rows"][HOLDING]["status"] == "BLOCKED"
    ask_above = _run_review(ledger, snapshot, ask_above_evidence)
    assert ask_above["assessment_status"] == "BLOCKED"
    assert "QUOTE_ABOVE_ORIGINAL_LIMIT" in ask_above["blockers"]
    assert ask_above["pricing_basis"] == "UNVERIFIED_OPEN_QUOTES"
    assert ask_above["manual_entry_table"] == []
    assert ask_above["allocation_plan"] is None

    stale_last_quotes = dict(base_quotes)
    stale_last_quotes[HOLDING] = replace(
        base_quotes[HOLDING],
        last_traded_at=REQUEST - timedelta(minutes=15, microseconds=1),
    )
    stale_market = readiness.verify_market_evidence(
        _open_evidence(quotes=stale_last_quotes),
        required_symbols=set(SYMBOLS),
    )
    assert "QUOTE_LAST_TRADE_STALE" in stale_market["blockers"]
    assert stale_market["quote_rows"][HOLDING]["status"] == "BLOCKED"
    assert "QUOTE_LAST_TRADE_STALE" in stale_market["quote_rows"][HOLDING]["issues"]
