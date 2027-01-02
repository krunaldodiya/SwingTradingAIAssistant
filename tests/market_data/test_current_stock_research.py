from __future__ import annotations

import copy
import gzip
import hashlib
import json
import os
import sys
import zipfile
from collections.abc import Callable
from dataclasses import dataclass, fields, replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from email.message import Message
from functools import partial
from http.client import HTTPResponse
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Literal, cast
from urllib.request import HTTPSHandler
from urllib.response import addinfourl
from zoneinfo import ZoneInfo

import pytest

import swing_trading_ai_assistant.market_data.current_stock_research_v2 as current_stock_research_v2
from swing_trading_ai_assistant.market_data import agent_research_run as agent_api
from swing_trading_ai_assistant.market_data import bharatstock_capture as capture_api
from swing_trading_ai_assistant.market_data import (
    capture_forward_adjusted_ohlcv as private_store,
)
from swing_trading_ai_assistant.market_data import catalog as catalog_api
from swing_trading_ai_assistant.market_data import (
    current_evidence_acquisition as calendar_api,
)
from swing_trading_ai_assistant.market_data import (
    current_stock_research as workflow,
)
from swing_trading_ai_assistant.market_data import (
    current_stock_research_v2 as workflow_v2,
)
from swing_trading_ai_assistant.market_data import instrument_snapshot as snapshots
from swing_trading_ai_assistant.market_data import watchlist_screen as watchlist_api
from swing_trading_ai_assistant.market_data.bharatstock import (
    BharatStockClient,
    BharatStockDailyPrice,
    BharatStockError,
    BharatStockHistory,
    BharatStockInstrument,
)
from swing_trading_ai_assistant.market_data.catalog import DuckDBCatalog
from swing_trading_ai_assistant.market_data.cli import main
from swing_trading_ai_assistant.market_data.current_evidence_acquisition import (
    UPSTOX_HOLIDAYS_URL,
    CurrentCalendarEvidenceBundleV1,
    nse_holiday_master_url_v1,
)
from swing_trading_ai_assistant.market_data.current_stock_research import (
    CurrentStockResearchResultV1,
    research_current_stock_v1,
)
from swing_trading_ai_assistant.market_data.current_stock_research_runtime_identity_manifest import (
    CURRENT_STOCK_RESEARCH_RUNTIME_SOURCE_SHA256_V1,
)
from swing_trading_ai_assistant.market_data.current_stock_research_v2 import (
    CurrentStockResearchResultV2,
    research_current_stock_v2,
)
from swing_trading_ai_assistant.market_data.current_stock_research_v2_runtime_identity_manifest import (
    CURRENT_STOCK_RESEARCH_RUNTIME_SOURCE_SHA256_V2,
)
from swing_trading_ai_assistant.market_data.http import (
    HttpResponse,
    HttpResponseHeaders,
    HttpTransport,
)
from swing_trading_ai_assistant.market_data.instrument_snapshot import (
    InstrumentSnapshotClientV1,
    InstrumentSnapshotStoreV1,
)
from swing_trading_ai_assistant.market_data.instruments import (
    DEFAULT_MAX_CATALOG_COMPRESSED_BYTES,
    UPSTOX_NSE_INSTRUMENTS_URL,
)
from swing_trading_ai_assistant.market_data.schedule_evidence import (
    ScheduleEvidenceStore,
)
from swing_trading_ai_assistant.market_data.signal_decisions_scan_v3 import (
    _latest_session_missing,
)
from swing_trading_ai_assistant.market_data.storage_root_lease import (
    LeaseOutcome,
    StorageRootLease,
)
from swing_trading_ai_assistant.market_structure.current_live import (
    current_market_structure_identity_sha256_v1,
)
from swing_trading_ai_assistant.research_packet import bharatstock_v2 as packet_v2

_NOW = datetime(2026, 8, 26, 4, 15, tzinfo=UTC)


def _watchlist_sources() -> _OfficialSources:
    sources = _OfficialSources()
    sources.rows.append(
        {
            "segment": "NSE_EQ",
            "name": "Reliance Industries",
            "exchange": "NSE",
            "isin": "INE002A01018",
            "instrument_type": "EQ",
            "instrument_key": "NSE_EQ|INE002A01018",
            "trading_symbol": "RELIANCE",
        }
    )
    sources.rows.append(
        {
            "segment": "NSE_EQ",
            "name": "Tata Consultancy Services",
            "exchange": "NSE",
            "isin": "INE467B01029",
            "instrument_type": "EQ",
            "instrument_key": "NSE_EQ|INE467B01029",
            "trading_symbol": "TCS",
        }
    )
    return sources


def test_watchlist_screen_admitted_match_nonmatch_and_no_raw_bars(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    clock, sources = _Clock(), _watchlist_sources()
    prices = _Prices(clock)

    def research(
        symbol: str,
        storage_root: Path,
        *,
        question: Literal[
            "LATEST_COMPLETED_CANDLE",
            "PRICE_BEHAVIOR",
            "CURRENT_STRUCTURE",
            "INTEGRATED_CURRENT_RESEARCH",
        ],
        refresh: bool = False,
    ) -> CurrentStockResearchResultV2:
        prices.close = Decimal(
            105 if symbol == "PNB" else 95 if symbol == "RELIANCE" else 100
        )
        return research_current_stock_v2(
            symbol,
            storage_root,
            question=question,
            refresh=refresh,
            clock=clock,
            calendar_transport=sources,
            snapshot_transport=sources,
            price_client=cast(BharatStockClient, prices),
        )

    assert (
        main(
            [
                "watchlist-screen-current",
                "--symbol",
                "PNB",
                "--symbol",
                "RELIANCE",
                "--symbol",
                "TCS",
                "--storage-root",
                str(tmp_path),
                "--close-direction",
                "UP",
                "--output",
                "json",
            ],
            current_stock_research_v2=research,
        )
        == 0
    )
    captured = capsys.readouterr()
    payload = json.loads(captured.out)
    assert captured.err == ""
    assert payload["contract_version"] == "explicit-watchlist-price-screen@v1"
    assert len(payload["runtime_code_identity_sha256"]) == 64
    assert payload["jointly_comparable"] is True
    assert [row["status"] for row in payload["members"]] == [
        "MATCH",
        "NO_MATCH",
        "NO_MATCH",
    ]
    assert [row["close_vs_previous_close"] for row in payload["members"]] == [
        "UP",
        "DOWN",
        "UNCHANGED",
    ]
    assert all(row["feature_source_identity_sha256"] for row in payload["members"])
    assert all(row["feature_known_at"] for row in payload["members"])
    assert all(row["research_evidence_known_at"] for row in payload["members"])
    assert "source_bars" not in captured.out
    assert "private provider detail" not in captured.out
    assert len(prices.calls) == 6


def test_watchlist_screen_rejects_bad_selection_before_provider_call(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    def forbidden(*_args: object, **_kwargs: object) -> CurrentStockResearchResultV2:
        raise AssertionError("provider called")

    for symbols in (("PNB", "PNB"), tuple(f"S{i}" for i in range(11)), ("pnb", "REL")):
        assert (
            main(
                [
                    "watchlist-screen-current",
                    *[part for symbol in symbols for part in ("--symbol", symbol)],
                    "--storage-root",
                    str(tmp_path),
                    "--close-direction",
                    "UP",
                    "--output",
                    "json",
                ],
                current_stock_research_v2=forbidden,
            )
            == 2
        )
        captured = capsys.readouterr()
        assert captured.out == "" and captured.err == "request_invalid\n"


@pytest.mark.parametrize(
    ("failure_reason", "expected_support"),
    (("EMPTY_HISTORY", "NOT_ESTABLISHED"), ("IDENTITY_MISMATCH", "CONFLICTED")),
)
def test_watchlist_screen_preserves_admitted_member_when_peer_lacks_evidence(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    failure_reason: str,
    expected_support: str,
) -> None:
    clock, sources = _Clock(), _watchlist_sources()
    prices = _Prices(clock)

    def research(
        symbol: str,
        storage_root: Path,
        *,
        question: Literal[
            "LATEST_COMPLETED_CANDLE",
            "PRICE_BEHAVIOR",
            "CURRENT_STRUCTURE",
            "INTEGRATED_CURRENT_RESEARCH",
        ],
        refresh: bool = False,
    ) -> CurrentStockResearchResultV2:
        prices.failure = (
            BharatStockError(failure_reason, member_local=True)
            if symbol == "RELIANCE"
            else None
        )
        return research_current_stock_v2(
            symbol,
            storage_root,
            question=question,
            refresh=refresh,
            clock=clock,
            calendar_transport=sources,
            snapshot_transport=sources,
            price_client=cast(BharatStockClient, prices),
        )

    assert (
        main(
            [
                "watchlist-screen-current",
                "--symbol",
                "PNB",
                "--symbol",
                "RELIANCE",
                "--storage-root",
                str(tmp_path),
                "--close-direction",
                "UP",
                "--output",
                "json",
            ],
            current_stock_research_v2=research,
        )
        == 1
    )
    report = json.loads(capsys.readouterr().out)
    assert report["members"][0]["status"] == "MATCH"
    assert report["members"][1]["status"] == "UNKNOWN"
    assert report["members"][1]["feature_availability"] != "OBSERVED"
    assert report["members"][1]["feature_support"] == expected_support
    assert report["jointly_comparable"] is False


def test_watchlist_screen_rejects_duplicate_canonical_identity_after_mapping(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    clock, sources = _Clock(), _watchlist_sources()
    sources.rows[1]["isin"] = sources.rows[0]["isin"]
    sources.rows[1]["instrument_key"] = sources.rows[0]["instrument_key"]
    prices = _Prices(clock)

    def research(
        symbol: str,
        storage_root: Path,
        *,
        question: Literal[
            "LATEST_COMPLETED_CANDLE",
            "PRICE_BEHAVIOR",
            "CURRENT_STRUCTURE",
            "INTEGRATED_CURRENT_RESEARCH",
        ],
        refresh: bool = False,
    ) -> CurrentStockResearchResultV2:
        return research_current_stock_v2(
            symbol,
            storage_root,
            question=question,
            refresh=refresh,
            clock=clock,
            calendar_transport=sources,
            snapshot_transport=sources,
            price_client=cast(BharatStockClient, prices),
        )

    assert (
        main(
            [
                "watchlist-screen-current",
                "--symbol",
                "PNB",
                "--symbol",
                "RELIANCE",
                "--storage-root",
                str(tmp_path),
                "--close-direction",
                "UP",
                "--output",
                "json",
            ],
            current_stock_research_v2=research,
        )
        == 2
    )
    captured = capsys.readouterr()
    assert captured.out == "" and captured.err == "request_invalid\n"


def test_watchlist_screen_marks_different_completed_sessions_incomparable(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    clock, sources = _Clock(), _watchlist_sources()
    prices = _Prices(clock)

    def research(
        symbol: str,
        storage_root: Path,
        *,
        question: Literal[
            "LATEST_COMPLETED_CANDLE",
            "PRICE_BEHAVIOR",
            "CURRENT_STRUCTURE",
            "INTEGRATED_CURRENT_RESEARCH",
        ],
        refresh: bool = False,
    ) -> CurrentStockResearchResultV2:
        if symbol == "RELIANCE":
            clock.value = _NOW + timedelta(days=1)
        return research_current_stock_v2(
            symbol,
            storage_root,
            question=question,
            refresh=refresh,
            clock=clock,
            calendar_transport=sources,
            snapshot_transport=sources,
            price_client=cast(BharatStockClient, prices),
        )

    assert (
        main(
            [
                "watchlist-screen-current",
                "--symbol",
                "PNB",
                "--symbol",
                "RELIANCE",
                "--storage-root",
                str(tmp_path),
                "--close-direction",
                "UP",
                "--output",
                "json",
            ],
            current_stock_research_v2=research,
        )
        == 0
    )
    report = json.loads(capsys.readouterr().out)
    assert [row["status"] for row in report["members"]] == ["MATCH", "MATCH"]
    assert report["members"][0]["session"] != report["members"][1]["session"]
    assert report["jointly_comparable"] is False


def test_watchlist_screen_unexpected_provider_failure_emits_no_partial_json(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    clock, sources = _Clock(), _watchlist_sources()
    prices = _Prices(clock)

    def research(
        symbol: str,
        storage_root: Path,
        *,
        question: Literal[
            "LATEST_COMPLETED_CANDLE",
            "PRICE_BEHAVIOR",
            "CURRENT_STRUCTURE",
            "INTEGRATED_CURRENT_RESEARCH",
        ],
        refresh: bool = False,
    ) -> CurrentStockResearchResultV2:
        if symbol == "RELIANCE":
            raise RuntimeError("PRIVATE_PROVIDER_PAYLOAD")
        return research_current_stock_v2(
            symbol,
            storage_root,
            question=question,
            refresh=refresh,
            clock=clock,
            calendar_transport=sources,
            snapshot_transport=sources,
            price_client=cast(BharatStockClient, prices),
        )

    assert (
        main(
            [
                "watchlist-screen-current",
                "--symbol",
                "PNB",
                "--symbol",
                "RELIANCE",
                "--storage-root",
                str(tmp_path),
                "--close-direction",
                "UP",
                "--output",
                "json",
            ],
            current_stock_research_v2=research,
        )
        == 2
    )
    captured = capsys.readouterr()
    assert captured.out == "" and captured.err == "internal_error\n"


def test_watchlist_screen_different_price_bases_are_not_joint() -> None:
    # Current V2 capture emits only source-reported OHLC; test the projection's
    # basis guard without forging an admitted adjusted-basis packet.
    shared = ("2026-08-25", "BHARATSTOCK_SOURCE_REPORTED_OHLC", "s" * 64, "BHARATSTOCK")
    adjusted = (
        "2026-08-25",
        "BHARATSTOCK_SPLIT_BONUS_FACTOR_ADJUSTED_OHLC",
        "s" * 64,
        "BHARATSTOCK",
    )
    assert watchlist_api._jointly_comparable([shared, shared], 2)  # pyright: ignore[reportPrivateUsage]
    assert not watchlist_api._jointly_comparable([shared, adjusted], 2)  # pyright: ignore[reportPrivateUsage]


def test_watchlist_screen_rejects_runtime_source_drift_before_provider_call(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def forbidden(*_args: object, **_kwargs: object) -> CurrentStockResearchResultV2:
        raise AssertionError("provider called")

    relative = "src/swing_trading_ai_assistant/market_data/watchlist_screen.py"
    monkeypatch.setitem(
        watchlist_api.WATCHLIST_SCREEN_RUNTIME_SOURCE_SHA256_V1,
        relative,
        "0" * 64,
    )
    assert (
        main(
            [
                "watchlist-screen-current",
                "--symbol",
                "PNB",
                "--symbol",
                "RELIANCE",
                "--storage-root",
                str(tmp_path),
                "--close-direction",
                "UP",
                "--output",
                "json",
            ],
            current_stock_research_v2=forbidden,
        )
        == 2
    )
    captured = capsys.readouterr()
    assert captured.out == "" and captured.err == "internal_error\n"


@dataclass
class _Clock:
    value: datetime = _NOW

    def now(self) -> datetime:
        return self.value


class _V2BoundaryClock(_Clock):
    """Inject an input effect between stages, without replacing any validator."""

    def __init__(self, boundary: int, effect: Callable[[], None]) -> None:
        self.value = _NOW
        self.boundary = boundary
        self.effect = effect
        self.observations = 0

    def now(self) -> datetime:
        if sys._getframe(2).f_code.co_name == "_observe_v2_time":
            self.observations += 1
            if self.observations == self.boundary:
                self.effect()
        return self.value


class _OfficialSources:
    def __init__(self) -> None:
        self.requests: list[str] = []
        self.failure_url: str | None = None
        self.forbid_requests = False
        self.after_get: Callable[[str], None] | None = None
        self.calendar_payloads: dict[str, object] = {}
        self.rows = [
            {
                "segment": "NSE_EQ",
                "name": "Punjab National Bank",
                "exchange": "NSE",
                "isin": "INE160A01022",
                "instrument_type": "EQ",
                "instrument_key": "NSE_EQ|INE160A01022",
                "trading_symbol": "PNB",
            }
        ]

    def get(self, url: str, headers: dict[str, str]) -> HttpResponse:
        del headers
        assert not self.forbid_requests, (
            "warm reuse unexpectedly acquired official data"
        )
        self.requests.append(url)
        if url == self.failure_url:
            return HttpResponse(503, b"private provider detail")
        if url in self.calendar_payloads:
            body = json.dumps(self.calendar_payloads[url]).encode()
        elif url == UPSTOX_NSE_INSTRUMENTS_URL:
            body = gzip.compress(
                json.dumps(self.rows).encode(),
                mtime=0,
            )
        elif url == UPSTOX_HOLIDAYS_URL:
            body = json.dumps(
                {
                    "status": "success",
                    "data": [
                        {
                            "date": "2026-08-26",
                            "description": "Settlement holiday",
                            "holiday_type": "SETTLEMENT_HOLIDAY",
                            "closed_exchanges": ["CDS"],
                            "open_exchanges": [
                                {
                                    "exchange": "NSE",
                                    "start_time": 1787715900000,
                                    "end_time": 1787738400000,
                                }
                            ],
                        }
                    ],
                }
            ).encode()
        else:
            assert url == nse_holiday_master_url_v1(2026)
            payload: dict[str, list[object]] = {
                segment: []
                for segment in (
                    "CBM",
                    "CD",
                    "CM",
                    "CMOT",
                    "COM",
                    "EGR",
                    "FO",
                    "IRD",
                    "MF",
                    "NDM",
                    "NTRP",
                    "SLBS",
                )
            }
            payload["CM"] = [
                {
                    "tradingDate": "15-Aug-2026",
                    "weekDay": "Saturday",
                    "description": "Independence Day",
                    "morning_session": None,
                    "evening_session": None,
                }
            ]
            body = json.dumps(payload).encode()
        response = HttpResponse(
            200,
            body,
            HttpResponseHeaders.from_items((("Content-Type", "application/json"),)),
            request_url=url,
            response_url=url,
        )
        if self.after_get is not None:
            self.after_get(url)
        return response


class _Prices:
    def __init__(self, clock: _Clock) -> None:
        self.clock = clock
        self.calls: list[tuple[BharatStockInstrument, date, date]] = []
        self.close = Decimal(105)
        self.failure: Exception | None = None
        self.after_history: Callable[[], None] | None = None
        self.missing_last = False
        self.full_history = False
        self.closed_days: set[date] = set()

    def history(
        self,
        instrument: BharatStockInstrument,
        start: date,
        end: date,
        *,
        effect_guard: Callable[[], None] | None = None,
    ) -> BharatStockHistory:
        if effect_guard is not None:
            effect_guard()
        self.calls.append((instrument, start, end))
        if self.failure is not None:
            raise self.failure
        result = BharatStockHistory(
            instrument=instrument,
            rows=tuple(
                BharatStockDailyPrice(
                    session=day,
                    open=Decimal(100),
                    high=Decimal(110),
                    low=Decimal(90),
                    close=self.close if day == end else Decimal(100),
                    volume=1000,
                    adjusted_close=None,
                    adjustment_factor=None,
                )
                for day in (
                    tuple(
                        start + timedelta(days=index)
                        for index in range((end - start).days + 1)
                        if (start + timedelta(days=index)).weekday() < 5
                        and start + timedelta(days=index) not in self.closed_days
                    )
                    if self.full_history
                    else tuple(dict.fromkeys((start, end)))
                )
                if not self.missing_last or day != end
            ),
            retrieved_at=self.clock.now(),
            response_sha256s=("5" * 64, "6" * 64),
            request_count=2,
        )
        if self.after_history is not None:
            self.after_history()
        if effect_guard is not None:
            effect_guard()
        return result


def _research(
    root: Path,
    clock: _Clock,
    sources: _OfficialSources,
    prices: _Prices,
    *,
    refresh: bool = False,
) -> CurrentStockResearchResultV1:
    return research_current_stock_v1(
        "PNB",
        root,
        refresh=refresh,
        clock=clock,
        calendar_transport=sources,
        snapshot_transport=sources,
        price_client=cast(BharatStockClient, prices),
    )


def test_v2_cli_is_explicit_and_preserves_unversioned_v1_admission(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    def v2(
        symbol: str,
        storage_root: Path,
        *,
        question: Literal[
            "LATEST_COMPLETED_CANDLE",
            "PRICE_BEHAVIOR",
            "CURRENT_STRUCTURE",
            "INTEGRATED_CURRENT_RESEARCH",
        ],
        refresh: bool = False,
    ) -> CurrentStockResearchResultV2:
        del storage_root, refresh
        return CurrentStockResearchResultV2(
            "current-stock-research@v2",
            "UNAVAILABLE",
            "provider",
            "PRICE_EVIDENCE_UNAVAILABLE",
            question,
            symbol,
            _NOW,
            _NOW + timedelta(minutes=1),
            "a" * 64,
            None,
            ("fixture_only",),
        )

    assert (
        main(
            [
                "research-current",
                "--symbol",
                "PNB",
                "--storage-root",
                str(tmp_path),
                "--contract-version",
                "v2",
                "--question",
                "LATEST_COMPLETED_CANDLE",
                "--output",
                "json",
            ],
            current_stock_research_v2=v2,
        )
        == 1
    )
    payload = json.loads(capsys.readouterr().out)
    assert payload["contract_version"] == "current-stock-research@v2"
    assert payload["question"] == "LATEST_COMPLETED_CANDLE"

    assert (
        main(
            [
                "research-current",
                "--symbol",
                "PNB",
                "--storage-root",
                str(tmp_path),
                "--contract-version",
                "v2",
                "--output",
                "json",
            ]
        )
        == 2
    )
    assert capsys.readouterr().err == "request_invalid\n"


@pytest.mark.parametrize(
    "field,value",
    (
        ("question", "PRICE_BEHAVIOR"),
        ("question", "CURRENT_STRUCTURE"),
        ("symbol", "OTHER"),
        ("data_selection_time", _NOW - timedelta(seconds=1)),
        ("acquisition_deadline", _NOW + timedelta(days=1)),
        ("packet", "unadmitted_copy"),
    ),
)
@pytest.mark.parametrize("at_serialization", (False, True))
def test_v2_result_rejects_substituted_question_identity_and_unadmitted_packet(
    tmp_path: Path, field: str, value: object, at_serialization: bool
) -> None:
    clock, sources = _Clock(), _OfficialSources()
    result = research_current_stock_v2(
        "PNB",
        tmp_path,
        question="LATEST_COMPLETED_CANDLE",
        clock=clock,
        calendar_transport=sources,
        snapshot_transport=sources,
        price_client=cast(BharatStockClient, _Prices(clock)),
    )
    assert result.status == "READY"
    assert type(result.packet) is packet_v2.BharatStockResearchPacketV2
    replacement = copy.deepcopy(result.packet) if field == "packet" else value
    with pytest.raises(ValueError):
        if at_serialization:
            object.__setattr__(result, field, replacement)
            result.canonical_json_bytes()
        else:
            replace(result, **{field: replacement})


def test_v2_closed_questions_execute_real_service_and_preserve_selection_time(
    tmp_path: Path,
) -> None:
    expected = {
        "LATEST_COMPLETED_CANDLE": "READY",
        "PRICE_BEHAVIOR": "READY",
        "CURRENT_STRUCTURE": "NOT_READY",
        "INTEGRATED_CURRENT_RESEARCH": "NOT_READY",
    }
    for question, status in expected.items():
        clock, sources = _Clock(), _OfficialSources()
        root = tmp_path / question
        root.mkdir(mode=0o700)
        result = research_current_stock_v2(
            "PNB",
            root,
            question=cast(
                Literal[
                    "LATEST_COMPLETED_CANDLE",
                    "PRICE_BEHAVIOR",
                    "CURRENT_STRUCTURE",
                    "INTEGRATED_CURRENT_RESEARCH",
                ],
                question,
            ),
            clock=clock,
            calendar_transport=sources,
            snapshot_transport=sources,
            price_client=cast(BharatStockClient, _Prices(clock)),
        )
        assert result.status == status, (result.stage, result.code)
        assert result.packet is not None
        assert result.data_selection_time == _NOW
        assert result.evidence_known_at == (
            None if question == "CURRENT_STRUCTURE" else _NOW
        )
        assert b'"source_bars"' not in result.canonical_json_bytes()
        if question == "INTEGRATED_CURRENT_RESEARCH":
            assert tuple(item.feature for item in result.context_outcomes) == (
                "EVENT_NOTICES",
                "MARKET_REGIME",
                "INDUSTRY_PARTICIPATION",
            )
            assert all(
                item.availability == "NOT_ATTEMPTED"
                and item.support == "NOT_ESTABLISHED"
                and item.reason == "RETAINED_CONTEXT_NOT_PROVIDED"
                for item in result.context_outcomes
            )
        else:
            assert result.context_outcomes == ()


@pytest.mark.parametrize("available", (1, 2, 10, 20))
def test_v2_integrated_short_calendar_retains_independent_windows_without_structure_effect(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, available: int
) -> None:
    clock, sources = _Clock(), _OfficialSources()
    prices = _Prices(clock)
    completed = [
        clock.value.date() - timedelta(days=offset)
        for offset in range(1, 32)
        if (clock.value.date() - timedelta(days=offset)).weekday() < 5
    ]
    retained_sessions = set(completed[:available])
    _declare_closures(
        sources,
        [
            clock.value.date() - timedelta(days=offset)
            for offset in range(40)
            if clock.value.date() - timedelta(days=offset) not in retained_sessions
        ],
    )
    attempted_windows: list[tuple[date, ...]] = []
    original_capture = workflow_v2._capture_window

    def capture_and_record(
        *args: object, **kwargs: object
    ) -> tuple[capture_api.CaptureResultV2, capture_api.CaptureRequestV2]:
        request = cast(capture_api.CaptureRequestV2, args[0])
        attempted_windows.append(request.sessions)
        return original_capture(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(workflow_v2, "_capture_window", capture_and_record)
    root = tmp_path / f"short-calendar-{available}"
    root.mkdir(mode=0o700)
    result = research_current_stock_v2(
        "PNB",
        root,
        question="INTEGRATED_CURRENT_RESEARCH",
        clock=clock,
        calendar_transport=sources,
        snapshot_transport=sources,
        price_client=cast(BharatStockClient, prices),
    )

    assert type(result) is CurrentStockResearchResultV2
    assert result.status == "NOT_READY"
    assert type(result.packet) is packet_v2.BharatStockResearchPacketV2
    slots = result.packet.feature_slots
    features = result.packet.members[0].features
    assert slots[0].state == "RETAINED_REVISION"
    assert features[0].availability == "OBSERVED"
    if available == 1:
        assert slots[1].state == "NOT_ATTEMPTED_PREREQUISITE"
        assert features[1].availability == "INSUFFICIENT_EVIDENCE"
    else:
        assert slots[1].state == "RETAINED_REVISION"
        assert features[1].availability == "OBSERVED"
    assert slots[2].state == "NOT_ATTEMPTED_PREREQUISITE"
    assert slots[2].request_provenance is None
    assert slots[2].source is None
    assert features[2].availability == "INSUFFICIENT_EVIDENCE"
    assert features[2].reason == "INSUFFICIENT_COMPLETED_SESSIONS"
    assert all(len(window) != 21 for window in attempted_windows)
    assert sum(len(window) == 21 for window in attempted_windows) == 0


def test_v2_price_source_rejects_fully_rehashed_provenance_substitutions(
    tmp_path: Path,
) -> None:
    clock, sources = _Clock(), _OfficialSources()
    prices = _Prices(clock)
    prices.full_history = True
    root = tmp_path / "price-source-negative"
    root.mkdir(mode=0o700)
    result = research_current_stock_v2(
        "PNB",
        root,
        question="INTEGRATED_CURRENT_RESEARCH",
        clock=clock,
        calendar_transport=sources,
        snapshot_transport=sources,
        price_client=cast(BharatStockClient, prices),
    )
    assert type(result.packet) is packet_v2.BharatStockResearchPacketV2

    for replacement in (
        {"projection_runtime_code_identity_sha256": "0" * 64},
        {"capture_schema_identity_sha256": "0" * 64},
        {"capture_configuration_identity_sha256": "0" * 64},
        {"capture_runtime_code_identity_sha256": "0" * 64},
        {"provider_source": "substituted-provider@v1"},
        {"source_profile": "SUBSTITUTED_SOURCE_PROFILE"},
        {"selection_identity_sha256": "0" * 64},
        {
            "source_profile": "BHARATSTOCK_CAPTURE_FORWARD_DAILY_V2",
            "price_basis": "BHARATSTOCK_SPLIT_BONUS_FACTOR_ADJUSTED_OHLC",
            "volume_basis": "SOURCE_REPORTED_UNADJUSTED",
        },
        {"volume_basis": "SOURCE_REPORTED_UNADJUSTED"},
    ):
        tampered = copy.deepcopy(result.packet)
        slot = tampered.feature_slots[0]
        assert slot.source is not None
        source = slot.source
        for name, value in replacement.items():
            object.__setattr__(source, name, value)
        object.__setattr__(
            source,
            "source_identity_sha256",
            packet_v2._digest(  # pyright: ignore[reportPrivateUsage]
                {
                    "provider_source": source.provider_source,
                    "source_profile": source.source_profile,
                    "revision_identity_sha256": source.capture_revision_identity_sha256,
                    "schedule_evidence_sha256": source.schedule_evidence_sha256,
                    "schedule_source": source.schedule_source,
                    "schedule_source_release": source.schedule_source_release,
                    "price_basis": source.price_basis,
                    "volume_basis": source.volume_basis,
                }
            ),
        )
        object.__setattr__(
            source,
            "source_projection_identity_sha256",
            packet_v2._digest(  # pyright: ignore[reportPrivateUsage]
                {
                    item.name: getattr(source, item.name)
                    for item in fields(source)
                    if item.name != "source_projection_identity_sha256"
                }
            ),
        )
        object.__setattr__(
            slot,
            "slot_identity_sha256",
            packet_v2._digest(  # pyright: ignore[reportPrivateUsage]
                {
                    item.name: getattr(slot, item.name)
                    for item in fields(slot)
                    if item.name != "slot_identity_sha256"
                }
            ),
        )
        object.__setattr__(
            tampered,
            "result_identity_sha256",
            packet_v2._digest(  # pyright: ignore[reportPrivateUsage]
                {
                    item.name: getattr(tampered, item.name)
                    for item in fields(tampered)
                    if item.name not in {"result_identity_sha256", "_admission_seal"}
                }
            ),
        )
        assert not packet_v2.bharatstock_research_packet_semantics_are_valid_v2(
            tampered
        )


def test_v2_current_structure_with_21_official_sessions_is_ready(
    tmp_path: Path,
) -> None:
    root = tmp_path / "structure-ready"
    root.mkdir(mode=0o700)
    clock, sources = _Clock(), _OfficialSources()
    prices = _Prices(clock)
    prices.full_history = True

    result = research_current_stock_v2(
        "PNB",
        root,
        question="CURRENT_STRUCTURE",
        clock=clock,
        calendar_transport=sources,
        snapshot_transport=sources,
        price_client=cast(BharatStockClient, prices),
    )

    assert result.status == "READY", (result.stage, result.code)
    assert result.packet is not None
    structure = result.packet.members[0].features[0]
    assert structure.feature == "MARKET_STRUCTURE"
    assert structure.availability == "OBSERVED"
    # CURRENT_STRUCTURE does not acquire or require an unrequested two-session
    # comparison capture.
    assert len(prices.calls) == 1

    tampered = copy.deepcopy(result.packet)
    tampered_fact = tampered.members[0].features[0].fact
    assert tampered_fact is not None
    changed_identities = (
        "b" * 64,
        *tampered_fact.calculation.input_bar_identities_sha256[1:],
    )
    object.__setattr__(
        tampered_fact.calculation,
        "input_bar_identities_sha256",
        changed_identities,
    )
    object.__setattr__(
        tampered_fact.calculation,
        "member_identity_sha256",
        current_market_structure_identity_sha256_v1(
            tampered_fact.calculation,
            omit=frozenset({"member_identity_sha256"}),
        ),
    )
    object.__setattr__(
        tampered_fact, "adjusted_bar_identities_sha256", changed_identities
    )
    preimage = {
        item.name: getattr(tampered, item.name)
        for item in fields(tampered)
        if item.name not in {"result_identity_sha256", "_admission_seal"}
    }
    object.__setattr__(
        tampered,
        "result_identity_sha256",
        packet_v2._digest(preimage),  # pyright: ignore[reportPrivateUsage]
    )
    assert not packet_v2.bharatstock_research_packet_semantics_are_valid_v2(tampered)


def test_v2_default_calendar_window_is_40_days_for_single_session_question(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "single-session-40-day-calendar"
    root.mkdir(mode=0o700)
    clock, sources = _Clock(), _OfficialSources()
    coverage_starts: list[date] = []
    original_acquire = workflow_v2.acquire_current_calendar_evidence_v1

    def record_calendar_request(
        *,
        transport: HttpTransport,
        clock: Callable[[], datetime],
        coverage_from: date,
        as_of: datetime,
        storage_root: Path | None = None,
    ) -> CurrentCalendarEvidenceBundleV1:
        coverage_starts.append(coverage_from)
        return original_acquire(
            transport=transport,
            clock=clock,
            coverage_from=coverage_from,
            as_of=as_of,
            storage_root=storage_root,
        )

    monkeypatch.setattr(
        workflow_v2,
        "acquire_current_calendar_evidence_v1",
        record_calendar_request,
    )
    result = research_current_stock_v2(
        "PNB",
        root,
        question="LATEST_COMPLETED_CANDLE",
        clock=clock,
        calendar_transport=sources,
        snapshot_transport=sources,
        price_client=cast(BharatStockClient, _Prices(clock)),
    )

    expected_start = clock.value.astimezone(
        ZoneInfo("Asia/Kolkata")
    ).date() - timedelta(days=39)
    assert coverage_starts == [expected_start]
    assert result.status == "READY"


def test_current_structure_names_a_missing_latest_provider_session(
    tmp_path: Path,
) -> None:
    clock, sources = _Clock(), _OfficialSources()
    prices = _Prices(clock)
    prices.full_history = True
    prices.missing_last = True

    result = research_current_stock_v2(
        "PNB",
        tmp_path,
        question="CURRENT_STRUCTURE",
        clock=clock,
        calendar_transport=sources,
        snapshot_transport=sources,
        price_client=cast(BharatStockClient, prices),
    )

    assert result.status == "NOT_READY"
    assert result.packet is not None
    structure = result.packet.members[0].features[0]
    assert structure.availability == "INSUFFICIENT_EVIDENCE"
    assert structure.reason == "LATEST_SESSION_MISSING"
    assert structure.fact is None

    assert _latest_session_missing(result)


def test_v2_current_structure_finds_21_sessions_across_holiday_margin(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    clock, sources = _Clock(), _OfficialSources()
    prices = _Prices(clock)
    prices.full_history = True
    closures = [date(2026, 8, 3), date(2026, 8, 10)]
    prices.closed_days.update(closures)
    _declare_closures(sources, closures)
    attempted_windows: list[tuple[date, ...]] = []
    original_capture = workflow_v2._capture_window

    def capture_and_record(
        *args: object, **kwargs: object
    ) -> tuple[capture_api.CaptureResultV2, capture_api.CaptureRequestV2]:
        request = cast(capture_api.CaptureRequestV2, args[0])
        attempted_windows.append(request.sessions)
        return original_capture(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(workflow_v2, "_capture_window", capture_and_record)
    root = tmp_path / "structure-holiday-margin"
    root.mkdir(mode=0o700)

    result = research_current_stock_v2(
        "PNB",
        root,
        question="CURRENT_STRUCTURE",
        clock=clock,
        calendar_transport=sources,
        snapshot_transport=sources,
        price_client=cast(BharatStockClient, prices),
    )

    assert result.status == "READY", (result.stage, result.code)
    assert len(attempted_windows) == 1
    assert attempted_windows[0] == tuple(sorted(attempted_windows[0]))
    assert len(attempted_windows[0]) == 21
    assert not set(attempted_windows[0]).intersection(closures)
    assert attempted_windows[0][-1] == date(2026, 8, 25)
    assert len(prices.calls) == 1


def test_v2_failed_two_session_slot_keeps_independent_price_and_structure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "local-two-session-failure"
    root.mkdir(mode=0o700)
    clock, sources = _Clock(), _OfficialSources()
    prices = _Prices(clock)
    prices.full_history = True
    original = workflow_v2._capture_window

    def fail_two_sessions(
        *args: object, **kwargs: object
    ) -> tuple[capture_api.CaptureResultV2, capture_api.CaptureRequestV2]:
        request = cast(capture_api.CaptureRequestV2, args[0])
        if len(request.sessions) == 2:
            return (
                capture_api.CaptureResultV2(
                    "INSUFFICIENT_EVIDENCE", None, "MISSING_HISTORY"
                ),
                request,
            )
        return original(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(workflow_v2, "_capture_window", fail_two_sessions)
    result = research_current_stock_v2(
        "PNB",
        root,
        question="INTEGRATED_CURRENT_RESEARCH",
        clock=clock,
        calendar_transport=sources,
        snapshot_transport=sources,
        price_client=cast(BharatStockClient, prices),
    )

    assert result.status == "NOT_READY"
    assert result.packet is not None
    features = result.packet.members[0].features
    assert [item.availability for item in features[:3]] == [
        "OBSERVED",
        "INSUFFICIENT_EVIDENCE",
        "OBSERVED",
    ]
    failed_slot = result.packet.feature_slots[1]
    assert failed_slot.state == "ATTEMPTED_NO_REVISION"
    assert failed_slot.source is None
    assert len(failed_slot.requested_sessions) == 2
    assert failed_slot.failure_reason == "MISSING_HISTORY"
    assert failed_slot.executed_at is not None


def test_v2_storage_failure_after_first_window_is_publication_fatal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "storage-failure"
    root.mkdir(mode=0o700)
    clock, sources = _Clock(), _OfficialSources()
    prices = _Prices(clock)
    original = workflow_v2._capture_window

    def fail_second_window(
        *args: object, **kwargs: object
    ) -> tuple[capture_api.CaptureResultV2, capture_api.CaptureRequestV2]:
        request = cast(capture_api.CaptureRequestV2, args[0])
        if len(request.sessions) == 2:
            return (
                capture_api.CaptureResultV2(
                    "STORE_UNAVAILABLE", None, "EVIDENCE_CONFLICT"
                ),
                request,
            )
        return original(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(workflow_v2, "_capture_window", fail_second_window)
    result = research_current_stock_v2(
        "PNB",
        root,
        question="INTEGRATED_CURRENT_RESEARCH",
        clock=clock,
        calendar_transport=sources,
        snapshot_transport=sources,
        price_client=cast(BharatStockClient, prices),
    )

    assert result.status == "UNAVAILABLE"
    assert result.stage == "storage"
    assert result.packet is None


@pytest.mark.parametrize(
    "category", ("AUTHENTICATION_FAILED", "UNRECOGNIZED_PROVIDER_DEFECT")
)
def test_v2_unknown_shared_producer_reason_remains_fatal(
    tmp_path: Path, category: str
) -> None:
    root = tmp_path / "unknown-shared-stop"
    root.mkdir(mode=0o700)
    clock, sources = _Clock(), _OfficialSources()
    prices = _Prices(clock)
    prices.failure = BharatStockError(category, member_local=False)
    with pytest.raises(ValueError, match="unexpected BharatStock V2 producer reason"):
        research_current_stock_v2(
            "PNB",
            root,
            question="INTEGRATED_CURRENT_RESEARCH",
            clock=clock,
            calendar_transport=sources,
            snapshot_transport=sources,
            price_client=cast(BharatStockClient, prices),
        )
    assert len(prices.calls) == 1


@pytest.mark.parametrize(
    "category",
    (
        "AUTHENTICATION",
        "AUTHORIZATION",
        "RATE_LIMITED",
        "PROVIDER_UNAVAILABLE",
        "REDIRECT_REJECTED",
        "RESPONSE_LIMIT_EXCEEDED",
        "TRANSPORT_FAILED",
        "REQUEST_BUDGET_EXHAUSTED",
    ),
)
@pytest.mark.parametrize("failure_effect", (1, 2, 3))
def test_v2_shared_stop_is_explicit_for_first_middle_and_final_effect(
    tmp_path: Path, failure_effect: int, category: str
) -> None:
    root = tmp_path / f"shared-stop-{failure_effect}"
    root.mkdir(mode=0o700)
    clock, sources = _Clock(), _OfficialSources()
    prices = _Prices(clock)
    prices.full_history = True
    history = prices.history

    def selective_failure(*args: object, **kwargs: object) -> BharatStockHistory:
        if len(prices.calls) + 1 == failure_effect:
            prices.failure = BharatStockError(category, member_local=False)
        try:
            return history(*args, **kwargs)  # type: ignore[arg-type]
        finally:
            prices.failure = None

    prices.history = selective_failure  # type: ignore[method-assign]
    result = research_current_stock_v2(
        "PNB",
        root,
        question="INTEGRATED_CURRENT_RESEARCH",
        clock=clock,
        calendar_transport=sources,
        snapshot_transport=sources,
        price_client=cast(BharatStockClient, prices),
    )

    assert result.status == "NOT_READY"
    assert result.packet is not None
    assert result.packet.execution_state == "STOPPED"
    assert result.packet.shared_stop_code == category
    assert (
        result.packet.shared_stop_trigger_feature
        == (
            "CANDLE_GEOMETRY",
            "PREVIOUS_CLOSE_COMPARISON",
            "MARKET_STRUCTURE",
        )[failure_effect - 1]
    )
    assert len(prices.calls) == failure_effect
    features = result.packet.members[0].features
    assert all(
        feature.availability == "OBSERVED" and feature.fact is not None
        for feature in features[: failure_effect - 1]
    )
    assert features[failure_effect - 1].availability == "INSUFFICIENT_EVIDENCE"
    assert all(
        feature.availability == "NOT_ATTEMPTED" for feature in features[failure_effect:]
    )
    assert all(
        slot.state == "NOT_ATTEMPTED_SHARED_STOP"
        for slot in result.packet.feature_slots[failure_effect:]
    )
    if failure_effect == 1:
        assert result.evidence_known_at is None


@pytest.mark.parametrize("expired_effect", (1, 2, 3))
@pytest.mark.parametrize("phase", ("before", "inside"))
def test_v2_deadline_before_or_inside_capture_preserves_completed_facts_and_stops(
    tmp_path: Path, expired_effect: int, phase: str
) -> None:
    root = tmp_path / "capture-deadline"
    root.mkdir(mode=0o700)
    clock: _Clock = (
        _V2BoundaryClock(
            2 * expired_effect - 1,
            lambda: setattr(clock, "value", _NOW + timedelta(minutes=31)),
        )
        if phase == "before"
        else _Clock()
    )
    sources = _OfficialSources()
    prices = _Prices(clock)
    prices.full_history = True

    def expire_inside_capture() -> None:
        if len(prices.calls) == expired_effect:
            clock.value = _NOW + timedelta(minutes=31)

    if phase == "inside":
        prices.after_history = expire_inside_capture
    result = research_current_stock_v2(
        "PNB",
        root,
        question="INTEGRATED_CURRENT_RESEARCH",
        clock=clock,
        calendar_transport=sources,
        snapshot_transport=sources,
        price_client=cast(BharatStockClient, prices),
    )
    assert result.status == "NOT_READY" and result.code == "QUESTION_NOT_READY"
    assert type(result.packet) is packet_v2.BharatStockResearchPacketV2
    packet = result.packet
    assert packet.execution_state == "STOPPED"
    assert packet.shared_stop_code == "DEADLINE_EXCEEDED"
    assert packet.shared_stop_phase == "CAPTURE"
    assert (
        packet.shared_stop_trigger_feature
        == ("CANDLE_GEOMETRY", "PREVIOUS_CLOSE_COMPARISON", "MARKET_STRUCTURE")[
            expired_effect - 1
        ]
    )
    assert len(prices.calls) == expired_effect - (1 if phase == "before" else 0)
    features = packet.members[0].features
    assert all(
        f.availability == "OBSERVED" and f.fact is not None
        for f in features[: expired_effect - 1]
    )
    if expired_effect > 1:
        geometry = features[0].fact
        assert isinstance(geometry, packet_v2.BharatStockCandleGeometryFactV2)
        assert geometry.candle_direction == "UP"
        assert (
            geometry.range_size,
            geometry.body_size,
            geometry.upper_wick_size,
            geometry.lower_wick_size,
        ) == (Decimal(20), Decimal(5), Decimal(5), Decimal(10))
    if expired_effect > 2:
        comparison = features[1].fact
        assert isinstance(
            comparison, packet_v2.BharatStockPreviousCloseComparisonFactV2
        )
        assert comparison.open_vs_previous_close == "UNCHANGED"
        assert comparison.open_to_previous_close_distance == Decimal(0)
        assert comparison.close_vs_previous_close == "UP"
        assert comparison.close_to_previous_close_distance == Decimal(5)
    assert features[expired_effect - 1].availability == "INSUFFICIENT_EVIDENCE"
    assert features[expired_effect - 1].reason == "ACQUISITION_DEADLINE_EXCEEDED"
    assert all(f.availability == "NOT_ATTEMPTED" for f in features[expired_effect:])
    assert all(
        s.state == "NOT_ATTEMPTED_SHARED_STOP"
        for s in packet.feature_slots[expired_effect:]
    )
    if expired_effect == 1:
        assert result.evidence_known_at is None


def test_v2_schedule_lost_before_capture_is_a_shared_calendar_failure(
    tmp_path: Path,
) -> None:
    root = tmp_path / "lost-schedule"
    root.mkdir(mode=0o700)

    def remove_schedule() -> None:
        schedules = tuple((root / "calendar-schedules" / "sha256").glob("*.json"))
        assert schedules
        for path in schedules:
            path.unlink()

    clock = _V2BoundaryClock(1, remove_schedule)
    sources = _OfficialSources()
    prices = _Prices(clock)
    prices.full_history = True
    result = research_current_stock_v2(
        "PNB",
        root,
        question="INTEGRATED_CURRENT_RESEARCH",
        clock=clock,
        calendar_transport=sources,
        snapshot_transport=sources,
        price_client=cast(BharatStockClient, prices),
    )
    assert result.status == "UNAVAILABLE" and result.stage == "calendar"
    assert result.code == "SCHEDULE_EVIDENCE_MISMATCH"
    assert result.packet is None and prices.calls == []
    assert clock.observations == 2  # One capture preflight and its completion only.


def test_v2_prepared_noop_correction_is_insufficient_without_another_effect(
    tmp_path: Path,
) -> None:
    root = tmp_path / "prepared-noop"
    root.mkdir(mode=0o700)
    clock, sources = _Clock(), _OfficialSources()
    prices = _Prices(clock)
    first = research_current_stock_v2(
        "PNB",
        root,
        question="LATEST_COMPLETED_CANDLE",
        clock=clock,
        calendar_transport=sources,
        snapshot_transport=sources,
        price_client=cast(BharatStockClient, prices),
    )
    assert first.status == "READY"
    assert type(first.packet) is packet_v2.BharatStockResearchPacketV2
    source = first.packet.feature_slots[0].source
    assert source is not None
    parent = capture_api.read_bharatstock_capture_revision_v2(
        root, source.capture_revision_identity_sha256
    )
    request = replace(
        parent.request, parent_revision_sha256=parent.revision_identity_sha256
    )
    prepared = replace(parent, request=request)
    # Synthetic valid recovery state, not a claim of an observed writer interruption.
    path = (
        root
        / "bharatstock-capture-v3"
        / "prepared"
        / f"{request.request_identity_sha256}.json"
    )
    path.write_bytes(prepared.canonical_json_bytes())
    path.chmod(0o600)
    result = research_current_stock_v2(
        "PNB",
        root,
        question="LATEST_COMPLETED_CANDLE",
        refresh=True,
        clock=clock,
        calendar_transport=sources,
        snapshot_transport=sources,
        price_client=cast(BharatStockClient, prices),
    )
    assert result.status == "NOT_READY" and result.code == "QUESTION_NOT_READY"
    assert type(result.packet) is packet_v2.BharatStockResearchPacketV2
    assert result.packet.execution_state == "COMPLETED"
    feature = result.packet.members[0].features[0]
    assert feature.availability == "INSUFFICIENT_EVIDENCE"
    assert feature.reason == "CORRECTION_CONTENT_UNCHANGED" and feature.fact is None
    assert len(prices.calls) == 1


@pytest.mark.parametrize("completed_effect", (1, 2, 3))
def test_v2_finalization_deadline_preserves_prior_facts_and_effect_count(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, completed_effect: int
) -> None:
    root = tmp_path / f"deadline-stop-{completed_effect}"
    root.mkdir(mode=0o700)
    clock, sources = _Clock(), _OfficialSources()
    prices = _Prices(clock)
    prices.full_history = True
    original = workflow_v2._capture_window
    completed = 0

    def expire_after_capture(*args: object, **kwargs: object):
        nonlocal completed
        result = original(*args, **kwargs)  # type: ignore[arg-type]
        completed += 1
        if completed == completed_effect:
            clock.value = _NOW + timedelta(minutes=31)
        return result

    monkeypatch.setattr(workflow_v2, "_capture_window", expire_after_capture)
    result = research_current_stock_v2(
        "PNB",
        root,
        question="INTEGRATED_CURRENT_RESEARCH",
        clock=clock,
        calendar_transport=sources,
        snapshot_transport=sources,
        price_client=cast(BharatStockClient, prices),
    )

    assert result.status == "NOT_READY"
    assert result.packet is not None
    assert result.packet.execution_state == "STOPPED"
    assert result.packet.shared_stop_code == "DEADLINE_EXCEEDED"
    assert result.packet.shared_stop_phase == "FINALIZATION"
    assert len(prices.calls) == completed_effect
    assert (
        sum(slot.state == "RETAINED_REVISION" for slot in result.packet.feature_slots)
        == completed_effect
    )


def test_v2_advancing_clock_retains_invocation_selection_time(tmp_path: Path) -> None:
    root = tmp_path / "advancing"
    root.mkdir(mode=0o700)
    clock, sources = _Clock(), _OfficialSources()
    prices = _Prices(clock)
    prices.after_history = lambda: setattr(clock, "value", _NOW + timedelta(minutes=1))

    result = research_current_stock_v2(
        "PNB",
        root,
        question="LATEST_COMPLETED_CANDLE",
        clock=clock,
        calendar_transport=sources,
        snapshot_transport=sources,
        price_client=cast(BharatStockClient, prices),
    )

    assert result.status == "READY"
    assert result.data_selection_time == _NOW
    assert result.evidence_known_at == _NOW + timedelta(minutes=1)


def test_v2_cli_runs_each_closed_question_against_the_real_service(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    for question in (
        "LATEST_COMPLETED_CANDLE",
        "PRICE_BEHAVIOR",
        "CURRENT_STRUCTURE",
        "INTEGRATED_CURRENT_RESEARCH",
    ):
        root = tmp_path / question
        root.mkdir(mode=0o700)
        clock, sources = _Clock(), _OfficialSources()

        def v2(
            symbol: str,
            storage_root: Path,
            *,
            question: Literal[
                "LATEST_COMPLETED_CANDLE",
                "PRICE_BEHAVIOR",
                "CURRENT_STRUCTURE",
                "INTEGRATED_CURRENT_RESEARCH",
            ],
            refresh: bool = False,
            _root: Path = root,
            _clock: _Clock = clock,
            _sources: _OfficialSources = sources,
        ) -> CurrentStockResearchResultV2:
            del storage_root
            return research_current_stock_v2(
                symbol,
                _root,
                question=question,
                refresh=refresh,
                clock=_clock,
                calendar_transport=_sources,
                snapshot_transport=_sources,
                price_client=cast(BharatStockClient, _Prices(_clock)),
            )

        assert main(
            [
                "research-current",
                "--symbol",
                "PNB",
                "--storage-root",
                str(root),
                "--contract-version",
                "v2",
                "--question",
                question,
                "--output",
                "json",
            ],
            current_stock_research_v2=v2,
        ) == (0 if question in {"LATEST_COMPLETED_CANDLE", "PRICE_BEHAVIOR"} else 1)
        payload = json.loads(capsys.readouterr().out)
        assert payload["question"] == question
        assert payload["status"] in {"READY", "NOT_READY"}


def test_cold_research_computes_two_completed_session_fact_and_sanitized_cli(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    clock, sources = _Clock(), _OfficialSources()
    prices = _Prices(clock)

    def research(
        symbol: str, storage_root: Path, *, refresh: bool = False
    ) -> CurrentStockResearchResultV1:
        return research_current_stock_v1(
            symbol,
            storage_root,
            refresh=refresh,
            clock=clock,
            calendar_transport=sources,
            snapshot_transport=sources,
            price_client=cast(BharatStockClient, prices),
        )

    assert (
        main(
            [
                "research-current",
                "--symbol",
                "PNB",
                "--storage-root",
                str(tmp_path),
                "--output",
                "json",
            ],
            current_stock_research=research,
        )
        == 0
    )
    captured = capsys.readouterr()
    payload = json.loads(captured.out)
    assert captured.err == ""
    assert payload["status"] == "OBSERVED"
    assert payload["selected_sessions"] == ["2026-08-24", "2026-08-25"]
    assert payload["price_action"]["close_to_previous_close_distance"] == "5"
    assert payload["price_action"]["candle_direction"] == "UP"
    assert payload["price_basis"] == "BHARATSTOCK_SOURCE_REPORTED_OHLC"
    assert "structure_not_claimed" in payload["limitations"]
    assert len(prices.calls) == 1 and prices.calls[0][1:] == (
        date(2026, 8, 24),
        date(2026, 8, 25),
    )
    assert all(
        token not in captured.out
        for token in (str(tmp_path), "adjusted_bars", "headers", "compressed_bytes")
    )


def test_advancing_clock_warm_reuse_keeps_exact_original_evidence_without_calls(
    tmp_path: Path,
) -> None:
    clock, sources = _Clock(), _OfficialSources()
    prices = _Prices(clock)
    first = _research(tmp_path, clock, sources, prices)
    assert first.status == "OBSERVED"
    clock.value += timedelta(minutes=1)
    sources.forbid_requests = True
    prices.failure = AssertionError("warm reuse unexpectedly acquired prices")

    warm = _research(tmp_path, clock, sources, prices)

    assert warm.status == "OBSERVED" and warm.reuse_state == "REUSED"
    assert warm.data_selection_time == clock.now() > first.data_selection_time
    assert warm.capture_revision_sha256 == first.capture_revision_sha256
    assert warm.schedule_evidence_sha256 == first.schedule_evidence_sha256
    assert warm.calendar_source_manifest_sha256 == first.calendar_source_manifest_sha256
    assert warm.mapping_observation_sha256 == first.mapping_observation_sha256
    assert warm.capture_observed_at == first.capture_observed_at
    assert warm.price_action == first.price_action
    assert len(prices.calls) == 1


def test_refresh_advances_cached_observation_without_replacing_earlier_evidence(
    tmp_path: Path,
) -> None:
    clock, sources = _Clock(), _OfficialSources()
    prices = _Prices(clock)
    first = _research(tmp_path, clock, sources, prices)
    assert first.status == "OBSERVED"
    clock.value += timedelta(minutes=1)
    prices.close = Decimal(106)
    refreshed = _research(tmp_path, clock, sources, prices, refresh=True)
    assert refreshed.status == "OBSERVED" and refreshed.reuse_state == "REFRESHED"
    assert refreshed.capture_revision_sha256 != first.capture_revision_sha256
    assert refreshed.price_action is not None
    assert refreshed.price_action.close_to_previous_close_distance == Decimal(6)
    clock.value += timedelta(minutes=1)
    sources.forbid_requests = True
    prices.failure = AssertionError("latest refresh was not retained")
    warm = _research(tmp_path, clock, sources, prices)
    assert warm.capture_revision_sha256 == refreshed.capture_revision_sha256
    assert warm.price_action == refreshed.price_action
    assert len(prices.calls) == 2


@pytest.mark.parametrize("close", [Decimal(105), Decimal(106)])
def test_exact_refresh_preserves_or_corrects_observed_content(
    tmp_path: Path, close: Decimal
) -> None:
    clock, sources = _Clock(), _OfficialSources()
    prices = _Prices(clock)
    first = _research(tmp_path, clock, sources, prices)
    revision_path = (
        tmp_path
        / "bharatstock-capture-v3"
        / "revisions"
        / f"{first.capture_revision_sha256}.json"
    )
    original = revision_path.read_bytes()
    prices.close = close
    refreshed = _research(tmp_path, clock, sources, prices, refresh=True)
    assert refreshed.status == "OBSERVED" and refreshed.reuse_state == "REFRESHED"
    assert refreshed.price_action is not None
    assert refreshed.price_action.body_size == close - Decimal(100)
    assert (refreshed.capture_revision_sha256 == first.capture_revision_sha256) == (
        close == Decimal(105)
    )
    assert revision_path.read_bytes() == original
    assert len(prices.calls) == 2
    sources.forbid_requests = True
    prices.failure = AssertionError("refreshed evidence must be reusable")
    reused = _research(tmp_path, clock, sources, prices)
    assert reused.capture_revision_sha256 == refreshed.capture_revision_sha256
    assert reused.price_action == refreshed.price_action
    assert len(prices.calls) == 2
    sources.forbid_requests = False
    prices.failure = None
    prices.close = Decimal(107)
    corrected_again = _research(tmp_path, clock, sources, prices, refresh=True)
    assert corrected_again.status == "OBSERVED"
    assert corrected_again.price_action is not None
    assert corrected_again.price_action.body_size == Decimal(7)
    assert len(prices.calls) == 3
    assert revision_path.read_bytes() == original


@pytest.mark.parametrize("initial_receipt", [False, True])
@pytest.mark.parametrize("last_close", [Decimal(107), Decimal(108)])
def test_refresh_revalidates_after_repeated_receipt_publication_interruptions(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    initial_receipt: bool,
    last_close: Decimal,
) -> None:
    clock, sources = _Clock(), _OfficialSources()
    prices = _Prices(clock)
    if initial_receipt:
        assert _research(tmp_path, clock, sources, prices).status == "OBSERVED"
    retain = workflow._retain_immutable

    def interrupt_receipt(*args, **kwargs):
        if args[2] == "receipts":
            raise RuntimeError("synthetic receipt interruption")
        return retain(*args, **kwargs)

    with monkeypatch.context() as interrupted:
        interrupted.setattr(workflow, "_retain_immutable", interrupt_receipt)
        for close in (Decimal(106), Decimal(107)):
            prices.close = close
            with pytest.raises(RuntimeError, match="synthetic receipt interruption"):
                _research(tmp_path, clock, sources, prices, refresh=True)
    retained = {
        path: path.read_bytes()
        for path in (tmp_path / "bharatstock-capture-v3" / "revisions").glob("*.json")
    }
    prices.close = last_close
    refreshed = _research(tmp_path, clock, sources, prices, refresh=True)
    assert refreshed.status == "OBSERVED"
    assert refreshed.reuse_state == ("REFRESHED" if initial_receipt else "CAPTURED")
    assert refreshed.price_action is not None
    assert refreshed.price_action.body_size == last_close - Decimal(100)
    assert len(prices.calls) == 3 + int(initial_receipt)
    assert all(path.read_bytes() == raw for path, raw in retained.items())
    prices.failure = AssertionError("published refresh must be reusable")
    reused = _research(tmp_path, clock, sources, prices)
    assert reused.capture_revision_sha256 == refreshed.capture_revision_sha256
    assert reused.price_action == refreshed.price_action


@pytest.mark.parametrize("boundary", ["revision", "request"])
@pytest.mark.parametrize("initial_receipt", [False, True])
def test_refresh_revalidates_prepared_capture_recovery(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    boundary: str,
    initial_receipt: bool,
) -> None:
    clock, sources = _Clock(), _OfficialSources()
    prices = _Prices(clock)
    if initial_receipt:
        assert _research(tmp_path, clock, sources, prices).status == "OBSERVED"
    publish = capture_api._publish

    def interrupt_publication(directory, name, raw, *, held=False):
        pointer = set(json.loads(raw)) == {
            "request_identity_sha256",
            "revision_identity_sha256",
        }
        if not held and pointer == (boundary == "request"):
            raise OSError("synthetic capture publication interruption")
        return publish(directory, name, raw, held=held)

    prices.close = Decimal(106)
    with monkeypatch.context() as interrupted:
        interrupted.setattr(capture_api, "_publish", interrupt_publication)
        failed = _research(tmp_path, clock, sources, prices, refresh=True)
    assert failed.status == "UNAVAILABLE" and failed.stage == "storage"
    retained = {
        path: path.read_bytes()
        for path in (tmp_path / "bharatstock-capture-v3" / "revisions").glob("*.json")
    }
    prices.close = Decimal(107)
    refreshed = _research(tmp_path, clock, sources, prices, refresh=True)
    assert refreshed.status == "OBSERVED"
    assert refreshed.reuse_state == ("REFRESHED" if initial_receipt else "CAPTURED")
    assert refreshed.price_action is not None
    assert refreshed.price_action.body_size == Decimal(7)
    assert len(prices.calls) == 2 + int(initial_receipt)
    assert all(path.read_bytes() == raw for path, raw in retained.items())
    prices.failure = AssertionError("recovered refresh must be reusable")
    reused = _research(tmp_path, clock, sources, prices)
    assert reused.capture_revision_sha256 == refreshed.capture_revision_sha256
    assert reused.price_action == refreshed.price_action


def test_prepared_noop_is_not_current_acquisition(
    tmp_path: Path,
) -> None:
    clock, sources = _Clock(), _OfficialSources()
    prices = _Prices(clock)
    first = _research(tmp_path, clock, sources, prices)
    assert first.capture_revision_sha256 is not None
    parent = capture_api.read_bharatstock_capture_revision_v2(
        tmp_path, first.capture_revision_sha256
    )
    request = replace(
        parent.request, parent_revision_sha256=parent.revision_identity_sha256
    )
    prepared = replace(parent, request=request)
    path = (
        tmp_path
        / "bharatstock-capture-v3"
        / "prepared"
        / f"{request.request_identity_sha256}.json"
    )
    raw = prepared.canonical_json_bytes()
    path.write_bytes(raw)
    path.chmod(0o600)
    prices.close = Decimal(107)
    result = _research(tmp_path, clock, sources, prices, refresh=True)
    assert result.status == "INSUFFICIENT_EVIDENCE"
    assert result.code == "CORRECTION_CONTENT_UNCHANGED"
    assert result.price_action is None
    assert len(prices.calls) == 1
    assert path.read_bytes() == raw


def test_new_completed_session_requires_new_bounded_window(tmp_path: Path) -> None:
    clock, sources = _Clock(), _OfficialSources()
    prices = _Prices(clock)
    assert _research(tmp_path, clock, sources, prices).status == "OBSERVED"
    clock.value = datetime(2026, 8, 26, 10, 1, tzinfo=UTC)
    result = _research(tmp_path, clock, sources, prices)
    assert result.status == "OBSERVED"
    assert result.selected_sessions == (date(2026, 8, 25), date(2026, 8, 26))
    assert len(prices.calls) == 2
    assert prices.calls[-1][1:] == result.selected_sessions


def test_shared_calendar_failure_prevents_mapping_and_prices(tmp_path: Path) -> None:
    clock, sources = _Clock(), _OfficialSources()
    sources.failure_url = UPSTOX_HOLIDAYS_URL
    prices = _Prices(clock)
    result = _research(tmp_path, clock, sources, prices)
    assert result.status == "UNAVAILABLE" and result.stage == "calendar"
    assert sources.requests == [UPSTOX_HOLIDAYS_URL] and prices.calls == []
    assert "private provider detail" not in result.canonical_json_bytes().decode()
    held = StorageRootLease.try_acquire_existing(tmp_path)
    assert held.outcome is LeaseOutcome.ACQUIRED and held.lease is not None
    held.lease.close()


def test_member_missing_prices_stays_scoped_insufficient(tmp_path: Path) -> None:
    clock, sources = _Clock(), _OfficialSources()
    prices = _Prices(clock)
    prices.failure = BharatStockError("EMPTY_HISTORY", member_local=True)
    result = _research(tmp_path, clock, sources, prices)
    assert result.status == "INSUFFICIENT_EVIDENCE"
    assert result.price_action is None and result.price_action_reason == "EMPTY_HISTORY"


@pytest.mark.parametrize("error", [ValueError, OSError])
def test_unexpected_provider_defect_propagates_and_cli_is_sanitized(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], error: type[Exception]
) -> None:
    clock, sources = _Clock(), _OfficialSources()
    prices = _Prices(clock)
    prices.failure = error("private implementation detail")
    with pytest.raises(error, match="private implementation detail"):
        _research(tmp_path, clock, sources, prices)

    def broken(
        symbol: str, storage_root: Path, *, refresh: bool = False
    ) -> CurrentStockResearchResultV1:
        return research_current_stock_v1(
            symbol,
            storage_root,
            refresh=refresh,
            clock=clock,
            calendar_transport=sources,
            snapshot_transport=sources,
            price_client=cast(BharatStockClient, prices),
        )

    assert (
        main(
            [
                "research-current",
                "--symbol",
                "PNB",
                "--storage-root",
                str(tmp_path),
                "--output",
                "json",
            ],
            current_stock_research=broken,
        )
        == 2
    )
    captured = capsys.readouterr()
    assert captured.out == "" and captured.err == "internal_error\n"


def test_research_current_cli_rejects_non_absolute_root(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert (
        main(
            [
                "research-current",
                "--symbol",
                "PNB",
                "--storage-root",
                "relative",
                "--output",
                "json",
            ]
        )
        == 2
    )
    assert capsys.readouterr().err == "request_invalid\n"


@pytest.mark.parametrize("days", [0, 1, 7, 30])
def test_inactivity_revalidates_the_bounded_window_without_mutating_old_evidence(
    tmp_path: Path, days: int
) -> None:
    clock, sources = _Clock(), _OfficialSources()
    prices = _Prices(clock)
    first = _research(tmp_path, clock, sources, prices)
    original = (
        tmp_path
        / "bharatstock-capture-v3"
        / "revisions"
        / f"{first.capture_revision_sha256}.json"
    )
    raw = original.read_bytes()
    clock.value += timedelta(days=days)
    result = _research(tmp_path, clock, sources, prices)
    assert result.status == "OBSERVED"
    assert len(prices.calls) == (1 if days == 0 else 2)
    expected_end = clock.value.date() - timedelta(days=1)
    if days:
        assert result.selected_sessions == (
            expected_end - timedelta(days=1),
            expected_end,
        )
        assert result.mapping_observation_sha256 != first.mapping_observation_sha256
    assert original.read_bytes() == raw


@pytest.mark.parametrize("refresh", [False, True])
@pytest.mark.parametrize(
    ("writer", "capture_writer"),
    [
        (
            "e99a63c009a99827dccf4e5b2c45c7760321670ab7b295867193670b60d1fb48",
            "c5f74daf212167b3d4dac510e83e5602b2dbafa0d02a9dc9036b7c9c9cd81c10",
        ),
        (
            "d31d596fa0097312aa755050c1251de963721f638b051ba569a37c504d0fb8fe",
            "c903f7c2e87a867c0aa8d76c1056c08d72bd91a005f670c9028d4970bb177cb3",
        ),
        (
            "d31d596fa0097312aa755050c1251de963721f638b051ba569a37c504d0fb8fe",
            "29698ddcb2499ebbbee3030c731147855ba0f99a57ceac65456a93648deb9f0c",
        ),
    ],
)
def test_released_calendar_survives_reader_upgrade_and_refresh(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    writer: str,
    capture_writer: str,
    refresh: bool,
) -> None:
    clock, sources = _Clock(), _OfficialSources()
    prices = _Prices(clock)
    with monkeypatch.context() as old_writer:
        old_writer.setattr(
            calendar_api,
            "current_evidence_acquisition_runtime_code_identity_v1",
            lambda: writer,
        )
        old_writer.setattr(workflow, "_runtime_identity", lambda: "a" * 64)
        old_writer.setattr(capture_api, "_runtime_identity", lambda: capture_writer)
        old_writer.setattr(
            workflow,
            "CaptureRequestV2",
            partial(
                capture_api.CaptureRequestV2,
                runtime_code_identity_sha256=capture_writer,
            ),
        )
        first = _research(tmp_path, clock, sources, prices)
        assert first.status == "OBSERVED"
    originals = {
        path: path.read_bytes()
        for directory in (
            "current-stock-research-v1/calendars",
            "current-stock-research-v1/receipts",
            "bharatstock-capture-v3/revisions",
            "calendar-schedules",
        )
        for path in (tmp_path / directory).rglob("*.json")
    }
    assert originals
    clock.value += timedelta(days=1 if not refresh else 0, minutes=1)

    result = _research(tmp_path, clock, sources, prices, refresh=refresh)

    assert result.status == "OBSERVED" and result.price_action is not None
    assert result.runtime_code_identity_sha256 != first.runtime_code_identity_sha256
    assert (
        result.calendar_source_manifest_sha256 != first.calendar_source_manifest_sha256
    )
    assert len(prices.calls) == 2
    assert all(path.read_bytes() == raw for path, raw in originals.items())
    sources.forbid_requests = True
    prices.failure = AssertionError("new current evidence must support warm reuse")
    warm = _research(tmp_path, clock, sources, prices)
    assert warm.reuse_state == "REUSED"
    assert warm.capture_revision_sha256 == result.capture_revision_sha256
    assert warm.price_action == result.price_action
    assert len(prices.calls) == 2


def test_unknown_calendar_writer_stops_refresh_before_new_provider_effects(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    clock, sources = _Clock(), _OfficialSources()
    prices = _Prices(clock)
    with monkeypatch.context() as unknown_writer:
        unknown_writer.setattr(
            calendar_api,
            "current_evidence_acquisition_runtime_code_identity_v1",
            lambda: "0" * 64,
        )
        first = _research(tmp_path, clock, sources, prices)
        assert first.status == "OBSERVED"
    original_files = {
        path: path.read_bytes()
        for path in (tmp_path / "current-stock-research-v1").rglob("*.json")
    }
    assert original_files
    prior_calls = len(prices.calls)
    sources.forbid_requests = True
    prices.failure = AssertionError("unknown writer must fail before provider work")

    result = _research(tmp_path, clock, sources, prices, refresh=True)

    assert result.status == "UNAVAILABLE"
    assert result.stage == "storage" and result.code == "CALENDAR_EVIDENCE_INVALID"
    assert len(prices.calls) == prior_calls
    assert all(path.read_bytes() == raw for path, raw in original_files.items())


@pytest.mark.parametrize(
    ("selected", "sessions"),
    [
        (
            datetime(2026, 8, 26, 3, 30, tzinfo=UTC),
            (date(2026, 8, 24), date(2026, 8, 25)),
        ),
        (
            datetime(2026, 8, 26, 9, 59, 59, tzinfo=UTC),
            (date(2026, 8, 24), date(2026, 8, 25)),
        ),
        (datetime(2026, 8, 26, 10, tzinfo=UTC), (date(2026, 8, 25), date(2026, 8, 26))),
        (
            datetime(2026, 8, 29, 4, 15, tzinfo=UTC),
            (date(2026, 8, 27), date(2026, 8, 28)),
        ),
    ],
)
def test_selection_uses_official_completion_not_the_future_deadline(
    tmp_path: Path, selected: datetime, sessions: tuple[date, date]
) -> None:
    clock, sources = _Clock(selected), _OfficialSources()
    prices = _Prices(clock)
    result = _research(tmp_path, clock, sources, prices)
    assert result.status == "OBSERVED" and result.selected_sessions == sessions
    assert prices.calls[0][1:] == sessions


@pytest.mark.parametrize("mapping", ["absent", "unsupported", "ambiguous"])
def test_mapping_failure_prevents_price_effects(tmp_path: Path, mapping: str) -> None:
    clock, sources = _Clock(), _OfficialSources()
    if mapping == "absent":
        sources.rows[0]["trading_symbol"] = "OTHER"
    elif mapping == "unsupported":
        sources.rows[0]["instrument_type"] = "ETF"
    else:
        sources.rows.append(
            {
                **sources.rows[0],
                "isin": "INE238A01034",
                "instrument_key": "NSE_EQ|INE238A01034",
            }
        )
    prices = _Prices(clock)
    result = _research(tmp_path, clock, sources, prices)
    assert result.status == "UNAVAILABLE" and result.stage == "mapping"
    assert (
        result.code
        == {
            "absent": "MAPPING_MISSING",
            "unsupported": "UNSUPPORTED_NSE_EQ_IDENTITY",
            "ambiguous": "MAPPING_AMBIGUOUS",
        }[mapping]
    )
    assert prices.calls == []


def test_missing_required_session_cannot_be_padded(tmp_path: Path) -> None:
    clock, sources = _Clock(), _OfficialSources()
    prices = _Prices(clock)
    prices.missing_last = True
    result = _research(tmp_path, clock, sources, prices)
    assert result.status == "INSUFFICIENT_EVIDENCE" and result.price_action is None


@pytest.mark.parametrize("category", ["AUTHENTICATION_FAILED", "RATE_LIMITED"])
def test_shared_price_failure_is_not_retried(tmp_path: Path, category: str) -> None:
    clock, sources = _Clock(), _OfficialSources()
    prices = _Prices(clock)
    prices.failure = BharatStockError(category, member_local=False)
    result = _research(tmp_path, clock, sources, prices)
    assert result.status == "UNAVAILABLE" and result.price_action_reason == category
    assert len(prices.calls) == 1


@pytest.mark.parametrize("stage", ["calendar", "mapping", "price"])
def test_deadline_after_response_stops_later_effects(
    tmp_path: Path, stage: str
) -> None:
    clock, sources = _Clock(), _OfficialSources()
    prices = _Prices(clock)

    def expire() -> None:
        clock.value += timedelta(minutes=31)

    if stage == "price":
        prices.after_history = expire
    else:

        def after_get(url: str) -> None:
            if url == (
                UPSTOX_HOLIDAYS_URL
                if stage == "calendar"
                else UPSTOX_NSE_INSTRUMENTS_URL
            ):
                expire()

        sources.after_get = after_get
    result = _research(tmp_path, clock, sources, prices)
    assert result.status == "UNAVAILABLE" and result.stage == "deadline"
    assert len(prices.calls) == (1 if stage == "price" else 0)
    if stage == "calendar":
        assert sources.requests == [UPSTOX_HOLIDAYS_URL]
    assert not (tmp_path / "current-stock-research-v1" / "locators").exists()


@pytest.mark.parametrize("point", ["capture", "receipt", "locator"])
def test_expiry_during_publication_prevents_the_next_commit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, point: str
) -> None:
    clock, sources = _Clock(), _OfficialSources()
    prices = _Prices(clock)
    publish = private_store.publish_capture_bytes

    def expire_after_publication(operation, directory, name, content, **kwargs):
        publish(operation, directory, name, content, **kwargs)
        if (point == "receipt" and directory.name == "receipts") or (
            point == "locator" and name.endswith(".pending")
        ):
            clock.value += timedelta(minutes=31)

    if point == "capture":
        capture_publish = capture_api._publish

        def expire_after_prepared(directory, name, raw, **kwargs):
            capture_publish(directory, name, raw, **kwargs)
            if directory.name == "prepared":
                clock.value += timedelta(minutes=31)

        monkeypatch.setattr(capture_api, "_publish", expire_after_prepared)
    else:
        monkeypatch.setattr(
            private_store, "publish_capture_bytes", expire_after_publication
        )
    result = _research(tmp_path, clock, sources, prices)
    assert result.status == "UNAVAILABLE" and result.stage == "deadline"
    assert not list(
        (tmp_path / "current-stock-research-v1" / "locators").glob("*.json")
    )
    if point == "capture":
        assert not list(
            (tmp_path / "bharatstock-capture-v3" / "revisions").glob("*.json")
        )


@pytest.mark.parametrize(
    "point", ["before_link", "after_link", "before_exchange", "after_exchange"]
)
def test_interrupted_locator_publication_recovers_without_price_transport(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, point: str
) -> None:
    clock, sources = _Clock(), _OfficialSources()
    prices = _Prices(clock)
    initial = "link" in point
    if not initial:
        assert _research(tmp_path, clock, sources, prices).status == "OBSERVED"
        clock.value += timedelta(minutes=1)
        prices.close = Decimal(106)
    with monkeypatch.context() as patch:
        if initial:
            link = os.link

            def interrupt_link(source, target, **kwargs):
                if str(source).endswith(".pending"):
                    if point == "after_link":
                        link(source, target, **kwargs)
                    raise OSError("interrupted locator link")
                return link(source, target, **kwargs)

            patch.setattr(os, "link", interrupt_link)
        else:
            exchange = catalog_api._atomic_exchange_catalog_entries

            def interrupt_exchange(descriptor, left, right):
                if not left.endswith(".pending"):
                    return exchange(descriptor, left, right)
                if point == "after_exchange":
                    exchange(descriptor, left, right)
                raise OSError("interrupted locator exchange")

            patch.setattr(
                catalog_api, "_atomic_exchange_catalog_entries", interrupt_exchange
            )
        failed = _research(tmp_path, clock, sources, prices, refresh=not initial)
    assert failed.status == "UNAVAILABLE" and failed.stage == "storage"
    assert len(prices.calls) == (1 if initial else 2)
    clock.value += timedelta(minutes=1)
    sources.forbid_requests = True
    prices.failure = AssertionError("recovery must precede price access")
    recovered = _research(tmp_path, clock, sources, prices)
    assert recovered.status == "OBSERVED" and recovered.reuse_state == "REUSED"
    assert recovered.price_action is not None
    assert recovered.price_action.close_to_previous_close_distance == (
        Decimal(5) if initial else Decimal(6)
    )


def test_interrupted_staged_locator_corruption_stops_recovery_before_acquisition(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    clock, sources = _Clock(), _OfficialSources()
    prices = _Prices(clock)
    link = os.link

    def interrupt_after_link(source, target, **kwargs):
        link(source, target, **kwargs)
        if str(source).endswith(".pending"):
            raise OSError("interrupted locator link")

    with monkeypatch.context() as patch:
        patch.setattr(os, "link", interrupt_after_link)
        failed = _research(tmp_path, clock, sources, prices)
    assert failed.status == "UNAVAILABLE" and failed.stage == "storage"

    pending = next(
        (tmp_path / "current-stock-research-v1" / "locators").glob("*.pending")
    )
    receipt = (
        tmp_path
        / "current-stock-research-v1"
        / "receipts"
        / (f"{json.loads(pending.read_bytes())['receipt_sha256']}.json")
    )
    retained_receipt = json.loads(receipt.read_bytes())
    capture = (
        tmp_path
        / "bharatstock-capture-v3"
        / "revisions"
        / f"{retained_receipt['capture_revision_sha256']}.json"
    )
    capture.chmod(0o600)
    capture.write_bytes(b"corrupt retained capture\n")
    capture.chmod(0o400)
    pending_before = pending.read_bytes()
    current = pending.with_suffix(".json")
    current_before = current.read_bytes()
    sources.forbid_requests = True
    prices.failure = AssertionError("corrupt staged target must not reacquire")

    result = _research(tmp_path, clock, sources, prices)

    assert result.status == "UNAVAILABLE" and result.stage == "storage"
    assert len(prices.calls) == 1
    assert pending.read_bytes() == pending_before
    assert current.read_bytes() == current_before


@pytest.mark.parametrize("kind", ["locator", "receipt", "calendar", "capture"])
def test_corrupt_retained_evidence_stops_before_reacquisition(
    tmp_path: Path, kind: str
) -> None:
    clock, sources = _Clock(), _OfficialSources()
    prices = _Prices(clock)
    first = _research(tmp_path, clock, sources, prices)
    namespace = tmp_path / "current-stock-research-v1"
    locator = next((namespace / "locators").glob("*.json"))
    locator_value = json.loads(locator.read_bytes())
    receipt = namespace / "receipts" / f"{locator_value['receipt_sha256']}.json"
    receipt_value = json.loads(receipt.read_bytes())
    paths = {
        "locator": locator,
        "receipt": receipt,
        "calendar": namespace
        / "calendars"
        / f"{receipt_value['calendar_bundle_sha256']}.json",
        "capture": tmp_path
        / "bharatstock-capture-v3"
        / "revisions"
        / f"{first.capture_revision_sha256}.json",
    }
    target = paths[kind]
    target.chmod(0o600)
    target.write_bytes(b"invalid retained evidence\n")
    target.chmod(0o400)
    sources.forbid_requests = True
    prices.failure = AssertionError("unsafe evidence cannot trigger acquisition")
    clock.value += timedelta(minutes=1)
    result = _research(tmp_path, clock, sources, prices)
    assert result.status == "UNAVAILABLE" and result.stage == "storage"


def test_new_same_day_mapping_invalidates_warm_canonical_identity(
    tmp_path: Path,
) -> None:
    clock, sources = _Clock(), _OfficialSources()
    prices = _Prices(clock)
    first = _research(tmp_path, clock, sources, prices)
    clock.value += timedelta(minutes=1)
    sources.rows[0]["isin"] = "INE238A01034"
    sources.rows[0]["instrument_key"] = "NSE_EQ|INE238A01034"
    fetched = InstrumentSnapshotClientV1(sources, clock=clock.now).fetch()
    acquired = StorageRootLease.try_acquire_existing(tmp_path)
    assert acquired.lease is not None
    with acquired.lease as lease, DuckDBCatalog(tmp_path, lease=lease) as catalog:
        InstrumentSnapshotStoreV1(tmp_path, lease, catalog).retain(fetched)
    result = _research(tmp_path, clock, sources, prices)
    assert result.status == "OBSERVED" and result.isin == "INE238A01034"
    assert result.mapping_observation_sha256 != first.mapping_observation_sha256
    assert result.selection_identity_sha256 is not None
    assert result.selection_identity_sha256 != first.selection_identity_sha256
    assert len(prices.calls) == 2 and prices.calls[-1][0].isin == result.isin


@pytest.mark.parametrize("kind", ["permissions", "symlink", "held"])
def test_unsafe_or_held_root_prevents_all_transport(tmp_path: Path, kind: str) -> None:
    clock, sources = _Clock(), _OfficialSources()
    prices = _Prices(clock)
    root = tmp_path / "store"
    root.mkdir(mode=0o700)
    held = None
    if kind == "permissions":
        root.chmod(0o755)
    elif kind == "symlink":
        moved = tmp_path / "original"
        root.rename(moved)
        root.symlink_to(moved, target_is_directory=True)
    else:
        held = StorageRootLease.try_acquire(root).lease
        assert held is not None
    try:
        result = _research(root, clock, sources, prices)
        assert result.status == "UNAVAILABLE" and result.stage == "storage"
        assert sources.requests == [] and prices.calls == []
    finally:
        if held is not None:
            held.close()


def test_root_replacement_during_price_response_prevents_publication(
    tmp_path: Path,
) -> None:
    clock, sources = _Clock(), _OfficialSources()
    prices = _Prices(clock)
    root = tmp_path / "store"
    root.mkdir(mode=0o700)

    def replace_root() -> None:
        root.rename(tmp_path / "original")
        root.mkdir(mode=0o700)

    prices.after_history = replace_root
    result = _research(root, clock, sources, prices)
    assert result.status == "UNAVAILABLE" and result.stage == "storage"
    assert not list(root.iterdir())


def _declare_closures(sources: _OfficialSources, days: list[date]) -> None:
    response = sources.get(nse_holiday_master_url_v1(2026), {})
    master = json.loads(response.body)
    master["CM"] = [
        {
            "tradingDate": day.strftime("%d-%b-%Y"),
            "weekDay": day.strftime("%A"),
            "description": "Declared synthetic closure",
            "morning_session": None,
            "evening_session": None,
        }
        for day in days
    ]
    sources.calendar_payloads[nse_holiday_master_url_v1(2026)] = master
    sources.calendar_payloads[UPSTOX_HOLIDAYS_URL] = {
        "status": "success",
        "data": [
            {
                "date": day.isoformat(),
                "description": "Declared synthetic closure",
                "holiday_type": "TRADING_HOLIDAY",
                "closed_exchanges": ["NSE"],
                "open_exchanges": [],
            }
            for day in days
        ],
    }
    sources.requests.clear()


def test_holiday_selection_uses_the_previous_actual_sessions(tmp_path: Path) -> None:
    clock, sources = _Clock(), _OfficialSources()
    prices = _Prices(clock)
    _declare_closures(sources, [date(2026, 8, 25)])
    result = _research(tmp_path, clock, sources, prices)
    assert result.status == "OBSERVED"
    assert result.selected_sessions == (date(2026, 8, 21), date(2026, 8, 24))


@pytest.mark.parametrize("available", [0, 1])
def test_fewer_than_two_completed_sessions_stops_before_mapping(
    tmp_path: Path, available: int
) -> None:
    clock, sources = _Clock(), _OfficialSources()
    prices = _Prices(clock)
    days = [clock.value.date() - timedelta(days=offset) for offset in range(32)]
    if available:
        days.remove(date(2026, 8, 25))
    _declare_closures(sources, days)
    result = _research(tmp_path, clock, sources, prices)
    assert result.status == "INSUFFICIENT_EVIDENCE"
    assert result.code == "INSUFFICIENT_COMPLETED_SESSIONS"
    assert result.selected_sessions == ((date(2026, 8, 25),) if available else ())
    assert UPSTOX_NSE_INSTRUMENTS_URL not in sources.requests and prices.calls == []


def test_ist_rollover_caps_publication_even_inside_thirty_minutes(
    tmp_path: Path,
) -> None:
    clock = _Clock(datetime(2026, 8, 26, 18, 29, tzinfo=UTC))
    sources, prices = _OfficialSources(), _Prices(clock)

    def cross_midnight() -> None:
        clock.value += timedelta(minutes=1)

    prices.after_history = cross_midnight
    result = _research(tmp_path, clock, sources, prices)
    assert result.stage == "deadline" and result.status == "UNAVAILABLE"
    assert result.acquisition_deadline == datetime(
        2026, 8, 26, 18, 29, 59, 999999, tzinfo=UTC
    )
    assert not list((tmp_path / "bharatstock-capture-v3" / "revisions").glob("*.json"))


def test_clock_before_selection_stops_later_acquisition(tmp_path: Path) -> None:
    clock, sources = _Clock(), _OfficialSources()
    prices = _Prices(clock)

    def rewind_after_response(url: str) -> None:
        clock.value -= timedelta(seconds=1)

    sources.after_get = rewind_after_response
    result = _research(tmp_path, clock, sources, prices)
    assert result.status == "UNAVAILABLE" and result.code == "CLOCK_PRECEDES_SELECTION"
    assert sources.requests == [UPSTOX_HOLIDAYS_URL] and prices.calls == []


def test_locator_parent_must_match_its_exact_receipt(tmp_path: Path) -> None:
    clock, sources = _Clock(), _OfficialSources()
    prices = _Prices(clock)
    assert _research(tmp_path, clock, sources, prices).status == "OBSERVED"
    locator = next((tmp_path / "current-stock-research-v1" / "locators").glob("*.json"))
    value = json.loads(locator.read_bytes())
    value["previous_receipt_sha256"] = "0" * 64
    locator.chmod(0o600)
    locator.write_bytes(
        (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode()
    )
    locator.chmod(0o400)
    clock.value += timedelta(minutes=1)
    sources.forbid_requests = True
    result = _research(tmp_path, clock, sources, prices)
    assert result.status == "UNAVAILABLE" and result.stage == "storage"


@pytest.mark.parametrize("refresh", [False, True])
@pytest.mark.parametrize("kind", ["calendar", "capture"])
def test_stale_or_refresh_cannot_bypass_retained_integrity(
    tmp_path: Path, refresh: bool, kind: str
) -> None:
    clock, sources = _Clock(), _OfficialSources()
    prices = _Prices(clock)
    first = _research(tmp_path, clock, sources, prices)
    namespace = tmp_path / "current-stock-research-v1"
    locator = next((namespace / "locators").glob("*.json"))
    receipt = json.loads(
        (
            namespace
            / "receipts"
            / f"{json.loads(locator.read_bytes())['receipt_sha256']}.json"
        ).read_bytes()
    )
    target = (
        namespace / "calendars" / f"{receipt['calendar_bundle_sha256']}.json"
        if kind == "calendar"
        else tmp_path
        / "bharatstock-capture-v3"
        / "revisions"
        / f"{first.capture_revision_sha256}.json"
    )
    target.chmod(0o600)
    target.write_bytes(b"corrupt retained evidence\n")
    target.chmod(0o400)
    clock.value += timedelta(minutes=1) if refresh else timedelta(days=1)
    sources.forbid_requests = True
    prices.failure = AssertionError("corrupt evidence must prevent price access")
    result = _research(tmp_path, clock, sources, prices, refresh=refresh)
    assert result.status == "UNAVAILABLE" and result.stage == "storage"


def test_calendar_root_loss_stops_the_next_official_request(tmp_path: Path) -> None:
    root = tmp_path / "root"
    root.mkdir(mode=0o700)
    clock, sources = _Clock(), _OfficialSources()
    prices = _Prices(clock)

    def replace_root(url: str) -> None:
        if url == UPSTOX_HOLIDAYS_URL:
            root.rename(tmp_path / "displaced")
            root.mkdir(mode=0o700)

    sources.after_get = replace_root
    result = _research(root, clock, sources, prices)
    assert result.status == "UNAVAILABLE" and result.stage == "storage"
    assert sources.requests == [UPSTOX_HOLIDAYS_URL]
    assert prices.calls == []


@pytest.mark.parametrize("boundary", ["retention", "serialization"])
def test_calendar_deadline_prevents_the_next_publication(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, boundary: str
) -> None:
    clock, sources = _Clock(), _OfficialSources()
    prices = _Prices(clock)
    retained = False
    retain = ScheduleEvidenceStore.retain
    serialize = CurrentCalendarEvidenceBundleV1.canonical_json_bytes

    def retain_then_advance(self, schedule):
        nonlocal retained
        result = retain(self, schedule)
        retained = True
        if boundary == "retention":
            clock.value += timedelta(minutes=31)
        return result

    def serialize_then_advance(self):
        result = serialize(self)
        if retained and boundary == "serialization":
            clock.value += timedelta(minutes=31)
        return result

    monkeypatch.setattr(ScheduleEvidenceStore, "retain", retain_then_advance)
    monkeypatch.setattr(
        CurrentCalendarEvidenceBundleV1, "canonical_json_bytes", serialize_then_advance
    )
    result = _research(tmp_path, clock, sources, prices)
    assert result.stage == "deadline" and result.status == "UNAVAILABLE"
    assert not list(
        (tmp_path / "current-stock-research-v1" / "calendars").glob("*.json")
    )
    assert UPSTOX_NSE_INSTRUMENTS_URL not in sources.requests and prices.calls == []


def test_mapping_deadline_stops_after_journal_before_snapshot_publication(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    clock, sources = _Clock(), _OfficialSources()
    prices = _Prices(clock)
    publish = snapshots._publish_exact

    def publish_then_expire(operation, parent_fd, temporary, final, value):
        publish(operation, parent_fd, temporary, final, value)
        if final == "pending-observation-v1.json":
            clock.value += timedelta(minutes=31)

    monkeypatch.setattr(snapshots, "_publish_exact", publish_then_expire)
    result = _research(tmp_path, clock, sources, prices)

    assert result.stage == "deadline" and result.status == "UNAVAILABLE"
    assert prices.calls == []
    assert not list(
        (tmp_path / "instrument_snapshots").glob("sha256=*/snapshot.json.gz")
    )


@pytest.mark.parametrize("boundary", ["calendar", "mapping", "clock"])
def test_unexpected_nonstorage_oserror_propagates(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, boundary: str
) -> None:
    clock, sources = _Clock(), _OfficialSources()
    prices = _Prices(clock)
    original_get = sources.get
    fault = OSError("unexpected non-storage port failure")

    def get(url: str, headers: dict[str, str]) -> HttpResponse:
        if (boundary == "calendar" and url == UPSTOX_HOLIDAYS_URL) or (
            boundary == "mapping" and url == UPSTOX_NSE_INSTRUMENTS_URL
        ):
            raise fault
        return original_get(url, headers)

    def now() -> datetime:
        if sources.requests:
            raise fault
        return clock.value

    monkeypatch.setattr(sources, "get", get)
    if boundary == "clock":
        monkeypatch.setattr(clock, "now", now)
    with pytest.raises(OSError) as caught:
        _research(tmp_path, clock, sources, prices)
    assert caught.value is fault


def test_first_invocation_with_refresh_reports_a_capture(tmp_path: Path) -> None:
    clock, sources = _Clock(), _OfficialSources()
    result = _research(tmp_path, clock, sources, _Prices(clock), refresh=True)
    assert result.status == "OBSERVED" and result.reuse_state == "CAPTURED"


def test_advancing_acquisition_clock_allows_current_receipt_publication(
    tmp_path: Path,
) -> None:
    clock, sources = _Clock(), _OfficialSources()
    prices = _Prices(clock)

    def advance_after_response(url: str) -> None:
        clock.value += timedelta(seconds=1)

    sources.after_get = advance_after_response
    result = _research(tmp_path, clock, sources, prices)
    assert result.status == "OBSERVED"
    assert result.calculation_known_at > result.data_selection_time
    sources.forbid_requests = True
    prices.failure = AssertionError("valid advancing-clock capture must be reusable")
    clock.value += timedelta(minutes=1)
    reused = _research(tmp_path, clock, sources, prices)
    assert reused.reuse_state == "REUSED"
    assert reused.capture_revision_sha256 == result.capture_revision_sha256


@pytest.mark.parametrize(
    "failure_type", [OSError, snapshots.SnapshotInstrumentNotFoundError]
)
def test_clock_error_during_retained_admission_keeps_its_origin(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure_type: type[Exception]
) -> None:
    clock, sources = _Clock(), _OfficialSources()
    prices = _Prices(clock)
    assert _research(tmp_path, clock, sources, prices).status == "OBSERVED"
    clock.value += timedelta(minutes=1)
    sources.forbid_requests = True
    resolve = InstrumentSnapshotStoreV1.resolve_equity
    reading_mapping = False
    fault = failure_type("clock callback failed during retained admission")

    def now() -> datetime:
        if reading_mapping:
            raise fault
        return clock.value

    def resolve_with_clock_failure(self, **kwargs):
        nonlocal reading_mapping
        reading_mapping = True
        return resolve(self, **kwargs)

    monkeypatch.setattr(clock, "now", now)
    monkeypatch.setattr(
        InstrumentSnapshotStoreV1, "resolve_equity", resolve_with_clock_failure
    )
    with pytest.raises(failure_type) as caught:
        _research(tmp_path, clock, sources, prices)
    assert caught.value is fault


@pytest.mark.parametrize(
    "mode",
    ["valid", "oversized-body", "deadline", "root-replaced", "private-mode-lost"],
)
def test_default_mapping_redirect_bounds_reads_and_rechecks_next_request(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mode: str
) -> None:
    clock, sources = _Clock(), _OfficialSources()
    prices = _Prices(clock)
    body = sources.get(UPSTOX_NSE_INSTRUMENTS_URL, {}).body
    requests: list[str] = []
    redirected_url = "https://assets.upstox.com/redirected-nse.json.gz"
    consumed = 0

    class RedirectBody(BytesIO):
        invalidated = False

        def read(self, size: int = -1) -> bytes:
            nonlocal consumed
            value = super().read(size)
            consumed += len(value)
            return value

        def close(self) -> None:
            if not self.invalidated:
                self.invalidated = True
                if mode == "deadline":
                    clock.value += timedelta(minutes=31)
                elif mode == "root-replaced":
                    tmp_path.rename(tmp_path.with_name(tmp_path.name + "-detached"))
                    tmp_path.mkdir(mode=0o700)
                elif mode == "private-mode-lost":
                    tmp_path.chmod(0o755)
            super().close()

    def https_open(self, request):
        requests.append(request.full_url)
        if request.full_url == UPSTOX_NSE_INSTRUMENTS_URL:
            redirect_body = b"x" * (
                DEFAULT_MAX_CATALOG_COMPRESSED_BYTES + 1
                if mode == "oversized-body"
                else 8
            )
            wire = (
                f"HTTP/1.1 302 Found\r\nLocation: {redirected_url}\r\n"
                f"Content-Length: {len(redirect_body)}\r\n\r\n"
            ).encode() + redirect_body
            stream = RedirectBody(wire)
        else:
            assert request.full_url == redirected_url
            wire = (
                "HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n"
                f"Content-Length: {len(body)}\r\n\r\n"
            ).encode() + body
            stream = BytesIO(wire)
        response = HTTPResponse(SimpleNamespace(makefile=lambda _mode: stream))
        response.begin()
        response.url = request.full_url
        response.msg = response.reason
        return response

    monkeypatch.setattr(HTTPSHandler, "https_open", https_open)
    result = research_current_stock_v1(
        "PNB", tmp_path, clock=clock, calendar_transport=sources, price_client=prices
    )
    assert consumed <= DEFAULT_MAX_CATALOG_COMPRESSED_BYTES
    if mode in ("valid", "oversized-body"):
        assert result.status == "OBSERVED"
        assert requests == [UPSTOX_NSE_INSTRUMENTS_URL, redirected_url]
        assert len(prices.calls) == 1
    else:
        assert result.status == "UNAVAILABLE"
        assert result.stage == ("deadline" if mode == "deadline" else "storage")
        assert requests == [UPSTOX_NSE_INSTRUMENTS_URL]
        assert prices.calls == []


@pytest.mark.parametrize("failure", ["body-limit", "invalid-headers"])
def test_default_mapping_response_failures_are_scoped_outcomes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: str
) -> None:
    clock, sources = _Clock(), _OfficialSources()
    prices = _Prices(clock)
    body = sources.get(UPSTOX_NSE_INSTRUMENTS_URL, {}).body
    requests: list[str] = []

    def https_open(self, request):
        requests.append(request.full_url)
        headers = Message()
        headers["Content-Type"] = (
            "application/json\nprivate-header-value"
            if failure == "invalid-headers"
            else "application/json"
        )
        payload = (
            b"x" * (DEFAULT_MAX_CATALOG_COMPRESSED_BYTES + 1)
            if failure == "body-limit"
            else body
        )
        response = addinfourl(BytesIO(payload), headers, request.full_url, 200)
        response.msg = "OK"
        return response

    monkeypatch.setattr(HTTPSHandler, "https_open", https_open)
    result = research_current_stock_v1(
        "PNB", tmp_path, clock=clock, calendar_transport=sources, price_client=prices
    )
    assert result.status == "UNAVAILABLE"
    assert result.stage == "mapping" and result.code == "MAPPING_UNAVAILABLE"
    assert requests == [UPSTOX_NSE_INSTRUMENTS_URL]
    assert prices.calls == []


def test_agent_research_run_projects_three_stocks_without_raw_data(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    clock, sources = _Clock(), _watchlist_sources()
    prices = _Prices(clock)
    prices.full_history = True

    def research(
        symbol: str, storage_root: Path, *, question: str, refresh: bool = False
    ) -> CurrentStockResearchResultV2:
        prices.close = Decimal(
            105 if symbol == "PNB" else 95 if symbol == "RELIANCE" else 100
        )
        return research_current_stock_v2(
            symbol,
            storage_root,
            question=cast(workflow_v2.QuestionV2, question),
            refresh=refresh,
            clock=clock,
            calendar_transport=sources,
            snapshot_transport=sources,
            price_client=cast(BharatStockClient, prices),
        )

    code = main(
        [
            "research-run-current",
            "--symbol",
            "PNB",
            "--symbol",
            "RELIANCE",
            "--symbol",
            "TCS",
            "--storage-root",
            str(tmp_path),
            "--output",
            "json",
        ],
        current_stock_research_v2=research,
    )
    output = capsys.readouterr()
    assert code == 0, output.err
    document = json.loads(output.out)
    assert document["contract_version"] == "agent-current-research-run@v1"
    assert [row["requested_symbol"] for row in document["members"]] == [
        "PNB",
        "RELIANCE",
        "TCS",
    ]
    assert document["jointly_comparable"] is True
    assert [
        row["features"]["PREVIOUS_CLOSE_COMPARISON"]["fact"]["close_vs_previous_close"]
        for row in document["members"]
    ] == ["UP", "DOWN", "UNCHANGED"]
    assert all(
        row["features"]["MARKET_STRUCTURE"]["fact"] is not None
        for row in document["members"]
    )
    assert all(len(row["context"]) == 3 for row in document["members"])
    assert all(row["research_result_identity_sha256"] for row in document["members"])
    assert "source_bars" not in output.out
    assert "adjusted_bars" not in output.out
    assert "private provider detail" not in output.out
    assert str(tmp_path) not in output.out


def test_agent_swing_run_uses_previous_complete_21_sessions_when_latest_bar_lags(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    clock, sources = _Clock(), _watchlist_sources()
    latest = clock.value.date() - timedelta(days=1)

    class LaggedPrices(_Prices):
        def history(self, instrument, start, end, *, effect_guard=None):
            if start == end == latest:
                raise BharatStockError("EMPTY_HISTORY", member_local=True)
            result = super().history(instrument, start, end, effect_guard=effect_guard)
            return (
                replace(
                    result,
                    rows=tuple(row for row in result.rows if row.session != latest),
                )
                if end == latest
                else result
            )

    prices = LaggedPrices(clock)
    prices.full_history = True

    def current(symbol, root, *, question, refresh=False):
        return research_current_stock_v2(
            symbol,
            root,
            question=question,
            refresh=refresh,
            terminal_missing_diagnostic=True,
            clock=clock,
            calendar_transport=sources,
            snapshot_transport=sources,
            price_client=cast(BharatStockClient, prices),
        )

    def previous(symbol, root, initial):
        return workflow_v2.research_previous_completed_stock_v2(
            symbol,
            root,
            initial,
            clock=clock,
            calendar_transport=sources,
            snapshot_transport=sources,
            price_client=cast(BharatStockClient, prices),
        )

    assert (
        main(
            [
                "research-run-current",
                "--contract-version",
                "v2",
                "--symbol",
                "PNB",
                "--storage-root",
                str(tmp_path),
                "--output",
                "json",
            ],
            current_stock_research_v2=current,
            current_stock_research_confirm_v2=partial(
                workflow_v2.confirm_latest_completed_stock_v2,
                clock=clock,
                calendar_transport=sources,
                snapshot_transport=sources,
                price_client=cast(BharatStockClient, prices),
            ),
            current_stock_research_previous_v2=previous,
        )
        == 0
    )
    captured = capsys.readouterr()
    assert captured.err == ""
    report = json.loads(captured.out)
    row = report["members"][0]
    assert report["contract_version"] == "agent-current-research-run@v2"
    assert row["latest_official_completed_session"] == latest.isoformat()
    assert (
        row["selected_evidence_end_session"] == (latest - timedelta(days=1)).isoformat()
    )
    assert row["lag_official_sessions"] == 1
    assert row["fallback_outcome"] == "APPLIED"
    assert all(
        feature["fact"]["session"] == row["selected_evidence_end_session"]
        for feature in row["features"].values()
    )
    assert "source_bars" not in captured.out and str(tmp_path) not in captured.out


@pytest.mark.parametrize(
    "wider_outcome",
    ("observed", "invalid", "wrong_instrument", "late", "other_missing"),
)
def test_agent_swing_run_does_not_hide_latest_bar_found_by_wider_capture(
    wider_outcome: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    clock, sources = _Clock(), _watchlist_sources()
    latest = clock.value.date() - timedelta(days=1)

    class InconsistentPrices(_Prices):
        def history(self, instrument, start, end, *, effect_guard=None):
            if start == end == latest:
                raise BharatStockError("EMPTY_HISTORY", member_local=True)
            if wider_outcome == "invalid" and end == latest:
                raise BharatStockError("PRICE_EVIDENCE_INVALID", member_local=True)
            result = super().history(instrument, start, end, effect_guard=effect_guard)
            if end != latest:
                return result
            if wider_outcome == "wrong_instrument":
                return replace(
                    result, instrument=replace(instrument, isin="INE000000000")
                )
            if wider_outcome == "late":
                return replace(result, retrieved_at=clock.value + timedelta(days=1))
            if wider_outcome == "other_missing":
                return replace(
                    result,
                    rows=tuple(row for row in result.rows if row.session != start),
                )
            return result

    prices = InconsistentPrices(clock)
    prices.full_history = True

    def current(symbol, root, *, question, refresh=False):
        return research_current_stock_v2(
            symbol,
            root,
            question=question,
            refresh=refresh,
            terminal_missing_diagnostic=True,
            clock=clock,
            calendar_transport=sources,
            snapshot_transport=sources,
            price_client=cast(BharatStockClient, prices),
        )

    def forbidden(_symbol, _root, _initial):
        raise AssertionError("conflicting latest-session evidence forbids fallback")

    assert (
        main(
            [
                "research-run-current",
                "--contract-version",
                "v2",
                "--symbol",
                "PNB",
                "--storage-root",
                str(tmp_path),
                "--output",
                "json",
            ],
            current_stock_research_v2=current,
            current_stock_research_confirm_v2=partial(
                workflow_v2.confirm_latest_completed_stock_v2,
                clock=clock,
                calendar_transport=sources,
                snapshot_transport=sources,
                price_client=cast(BharatStockClient, prices),
            ),
            current_stock_research_previous_v2=forbidden,
        )
        == 1
    )
    row = json.loads(capsys.readouterr().out)["members"][0]
    assert row["fallback_outcome"] == "NOT_ELIGIBLE"
    assert row["features"]["CANDLE_GEOMETRY"]["fact"] is None
    assert (row["features"]["PREVIOUS_CLOSE_COMPARISON"]["fact"] is None) is not (
        wider_outcome == "observed"
    )


def test_agent_swing_run_prior_window_survives_two_holidays_at_calendar_edge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    clock, sources = _Clock(), _watchlist_sources()
    closures = {date(2026, 8, 3), date(2026, 8, 7)}
    latest = clock.value.date() - timedelta(days=1)
    _declare_closures(sources, sorted(closures))

    class HolidayPrices(_Prices):
        def history(self, instrument, start, end, *, effect_guard=None):
            if start == end == latest:
                raise BharatStockError("EMPTY_HISTORY", member_local=True)
            result = super().history(instrument, start, end, effect_guard=effect_guard)
            rows = tuple(
                row
                for row in result.rows
                if row.session not in closures
                and not (end == latest and row.session == latest)
            )
            if not rows:
                raise BharatStockError("EMPTY_HISTORY", member_local=True)
            return replace(result, rows=rows)

    prices = HolidayPrices(clock)
    prices.full_history = True
    default = research_current_stock_v2(
        "PNB",
        tmp_path,
        question="INTEGRATED_CURRENT_RESEARCH",
        clock=clock,
        calendar_transport=sources,
        snapshot_transport=sources,
        price_client=cast(BharatStockClient, prices),
    )
    assert default.packet is not None
    assert len(default.packet.feature_slots[2].requested_sessions) == 21

    def current(symbol, root, *, question, refresh=False):
        return research_current_stock_v2(
            symbol,
            root,
            question=question,
            refresh=refresh,
            terminal_missing_diagnostic=True,
            clock=clock,
            calendar_transport=sources,
            snapshot_transport=sources,
            price_client=cast(BharatStockClient, prices),
        )

    def previous(symbol, root, initial):
        return workflow_v2.research_previous_completed_stock_v2(
            symbol,
            root,
            initial,
            clock=clock,
            calendar_transport=sources,
            snapshot_transport=sources,
            price_client=cast(BharatStockClient, prices),
        )

    assert (
        main(
            [
                "research-run-current",
                "--contract-version",
                "v2",
                "--symbol",
                "PNB",
                "--storage-root",
                str(tmp_path),
                "--output",
                "json",
            ],
            current_stock_research_v2=current,
            current_stock_research_confirm_v2=partial(
                workflow_v2.confirm_latest_completed_stock_v2,
                clock=clock,
                calendar_transport=sources,
                snapshot_transport=sources,
                price_client=cast(BharatStockClient, prices),
            ),
            current_stock_research_previous_v2=previous,
        )
        == 0
    )
    row = json.loads(capsys.readouterr().out)["members"][0]
    assert row["fallback_outcome"] == "APPLIED"
    assert row["selected_evidence_end_session"] == date(2026, 8, 24).isoformat()
    assert row["lag_official_sessions"] == 1


@pytest.mark.parametrize("change_phase", ("confirmation", "previous"))
def test_agent_swing_run_rejects_changed_calendar_during_fallback(
    change_phase: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    clock, sources = _Clock(), _watchlist_sources()
    latest = clock.value.date() - timedelta(days=1)

    class LaggedPrices(_Prices):
        def history(self, instrument, start, end, *, effect_guard=None):
            if start == end == latest:
                raise BharatStockError("EMPTY_HISTORY", member_local=True)
            result = super().history(instrument, start, end, effect_guard=effect_guard)
            return (
                replace(
                    result,
                    rows=tuple(row for row in result.rows if row.session != latest),
                )
                if end == latest
                else result
            )

    prices = LaggedPrices(clock)
    prices.full_history = True

    def current(symbol, root, *, question, refresh=False):
        return research_current_stock_v2(
            symbol,
            root,
            question=question,
            refresh=refresh,
            terminal_missing_diagnostic=True,
            clock=clock,
            calendar_transport=sources,
            snapshot_transport=sources,
            price_client=cast(BharatStockClient, prices),
        )

    def confirm(symbol, root, initial):
        if change_phase == "confirmation":
            _declare_closures(sources, [date(2026, 8, 3)])
        return workflow_v2.confirm_latest_completed_stock_v2(
            symbol,
            root,
            initial,
            clock=clock,
            calendar_transport=sources,
            snapshot_transport=sources,
            price_client=cast(BharatStockClient, prices),
        )

    def previous(symbol, root, initial):
        if change_phase != "previous":
            raise AssertionError("changed official schedule forbids P attempt")
        _declare_closures(sources, [date(2026, 7, 20)])
        return workflow_v2.research_previous_completed_stock_v2(
            symbol,
            root,
            initial,
            clock=clock,
            calendar_transport=sources,
            snapshot_transport=sources,
            price_client=cast(BharatStockClient, prices),
        )

    assert (
        main(
            [
                "research-run-current",
                "--contract-version",
                "v2",
                "--symbol",
                "PNB",
                "--storage-root",
                str(tmp_path),
                "--output",
                "json",
            ],
            current_stock_research_v2=current,
            current_stock_research_confirm_v2=confirm,
            current_stock_research_previous_v2=previous,
        )
        == 1
    )
    row = json.loads(capsys.readouterr().out)["members"][0]
    assert row["fallback_outcome"] == (
        "LATEST_NOT_CONFIRMED"
        if change_phase == "confirmation"
        else "PREVIOUS_WINDOW_UNAVAILABLE"
    )
    assert row["selected_evidence_end_session"] is None
    assert row["previous_window_attempt"] is None


def test_agent_swing_run_recovers_after_confirmation_interruption(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    clock, sources = _Clock(), _watchlist_sources()
    latest = clock.value.date() - timedelta(days=1)

    class LaggedPrices(_Prices):
        def history(self, instrument, start, end, *, effect_guard=None):
            if start == end == latest:
                raise BharatStockError("EMPTY_HISTORY", member_local=True)
            result = super().history(instrument, start, end, effect_guard=effect_guard)
            return (
                replace(
                    result,
                    rows=tuple(row for row in result.rows if row.session != latest),
                )
                if end == latest
                else result
            )

    prices = LaggedPrices(clock)
    prices.full_history = True

    def current(symbol, root, *, question, refresh=False):
        return research_current_stock_v2(
            symbol,
            root,
            question=question,
            refresh=refresh,
            terminal_missing_diagnostic=True,
            clock=clock,
            calendar_transport=sources,
            snapshot_transport=sources,
            price_client=cast(BharatStockClient, prices),
        )

    interrupted = False

    def confirm(symbol, root, initial):
        nonlocal interrupted
        if not interrupted:
            interrupted = True
            raise KeyboardInterrupt
        return workflow_v2.confirm_latest_completed_stock_v2(
            symbol,
            root,
            initial,
            clock=clock,
            calendar_transport=sources,
            snapshot_transport=sources,
            price_client=cast(BharatStockClient, prices),
        )

    def previous(symbol, root, initial):
        return workflow_v2.research_previous_completed_stock_v2(
            symbol,
            root,
            initial,
            clock=clock,
            calendar_transport=sources,
            snapshot_transport=sources,
            price_client=cast(BharatStockClient, prices),
        )

    args = [
        "research-run-current",
        "--contract-version",
        "v2",
        "--symbol",
        "PNB",
        "--storage-root",
        str(tmp_path),
        "--output",
        "json",
    ]
    with pytest.raises(KeyboardInterrupt):
        main(
            args,
            current_stock_research_v2=current,
            current_stock_research_confirm_v2=confirm,
            current_stock_research_previous_v2=previous,
        )
    assert capsys.readouterr().out == ""
    assert (
        main(
            args,
            current_stock_research_v2=current,
            current_stock_research_confirm_v2=confirm,
            current_stock_research_previous_v2=previous,
        )
        == 0
    )
    row = json.loads(capsys.readouterr().out)["members"][0]
    assert row["fallback_outcome"] == "APPLIED"
    assert row["lag_official_sessions"] == 1


@pytest.mark.parametrize(
    ("category", "member_local"),
    (("PRICE_EVIDENCE_INVALID", True), ("AUTHENTICATION", False)),
)
def test_agent_swing_run_does_not_fallback_after_nonmissing_price_failure(
    category: str,
    member_local: bool,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    clock, sources = _Clock(), _watchlist_sources()
    prices = _Prices(clock)
    prices.failure = BharatStockError(category, member_local=member_local)

    def current(symbol, root, *, question, refresh=False):
        return research_current_stock_v2(
            symbol,
            root,
            question=question,
            refresh=refresh,
            terminal_missing_diagnostic=True,
            clock=clock,
            calendar_transport=sources,
            snapshot_transport=sources,
            price_client=cast(BharatStockClient, prices),
        )

    def forbidden(_symbol, _root, _initial):
        raise AssertionError("fallback must not acquire")

    assert (
        main(
            [
                "research-run-current",
                "--contract-version",
                "v2",
                "--symbol",
                "PNB",
                "--storage-root",
                str(tmp_path),
                "--output",
                "json",
            ],
            current_stock_research_v2=current,
            current_stock_research_confirm_v2=partial(
                workflow_v2.confirm_latest_completed_stock_v2,
                clock=clock,
                calendar_transport=sources,
                snapshot_transport=sources,
                price_client=cast(BharatStockClient, prices),
            ),
            current_stock_research_previous_v2=forbidden,
        )
        == 1
    )
    row = json.loads(capsys.readouterr().out)["members"][0]
    assert row["fallback_outcome"] == "NOT_ELIGIBLE"
    assert row["features"]["CANDLE_GEOMETRY"]["fact"] is None


def test_agent_swing_run_keeps_missing_fact_when_previous_window_is_incomplete(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    clock, sources = _Clock(), _watchlist_sources()
    latest = clock.value.date() - timedelta(days=1)
    previous_day = latest - timedelta(days=1)

    class PartialPreviousPrices(_Prices):
        def history(self, instrument, start, end, *, effect_guard=None):
            if start == end == latest:
                raise BharatStockError("EMPTY_HISTORY", member_local=True)
            result = super().history(instrument, start, end, effect_guard=effect_guard)
            if end == latest:
                return replace(
                    result,
                    rows=tuple(row for row in result.rows if row.session != latest),
                )
            if end == previous_day and len(result.rows) == 21:
                return replace(result, rows=result.rows[1:])
            return result

    prices = PartialPreviousPrices(clock)
    prices.full_history = True

    def current(symbol, root, *, question, refresh=False):
        return research_current_stock_v2(
            symbol,
            root,
            question=question,
            refresh=refresh,
            terminal_missing_diagnostic=True,
            clock=clock,
            calendar_transport=sources,
            snapshot_transport=sources,
            price_client=cast(BharatStockClient, prices),
        )

    def previous(symbol, root, initial):
        return workflow_v2.research_previous_completed_stock_v2(
            symbol,
            root,
            initial,
            clock=clock,
            calendar_transport=sources,
            snapshot_transport=sources,
            price_client=cast(BharatStockClient, prices),
        )

    assert (
        main(
            [
                "research-run-current",
                "--contract-version",
                "v2",
                "--symbol",
                "PNB",
                "--storage-root",
                str(tmp_path),
                "--output",
                "json",
            ],
            current_stock_research_v2=current,
            current_stock_research_confirm_v2=partial(
                workflow_v2.confirm_latest_completed_stock_v2,
                clock=clock,
                calendar_transport=sources,
                snapshot_transport=sources,
                price_client=cast(BharatStockClient, prices),
            ),
            current_stock_research_previous_v2=previous,
        )
        == 1
    )
    row = json.loads(capsys.readouterr().out)["members"][0]
    assert row["fallback_outcome"] == "PREVIOUS_WINDOW_UNAVAILABLE"
    assert row["selected_evidence_end_session"] is None
    assert row["lag_official_sessions"] is None
    assert row["features"]["MARKET_STRUCTURE"]["fact"] is None
    attempted = row["previous_window_attempt"]
    assert attempted["anchor_session"] == previous_day.isoformat()
    assert (
        attempted["features"]["CANDLE_GEOMETRY"]["fact"]["session"]
        == previous_day.isoformat()
    )
    assert (
        attempted["features"]["PREVIOUS_CLOSE_COMPARISON"]["fact"]["session"]
        == previous_day.isoformat()
    )
    assert (
        attempted["features"]["MARKET_STRUCTURE"]["availability"]
        == "INSUFFICIENT_EVIDENCE"
    )
    assert attempted["features"]["MARKET_STRUCTURE"]["reason"] == "HISTORY_INCOMPLETE"
    assert attempted["features"]["MARKET_STRUCTURE"]["fact"] is None


@pytest.mark.parametrize(
    ("current_time", "expected_latest"),
    (
        (datetime(2026, 8, 26, 4, 15, tzinfo=UTC), date(2026, 8, 25)),
        (datetime(2026, 8, 29, 8, 0, tzinfo=UTC), date(2026, 8, 28)),
    ),
)
def test_agent_swing_run_does_not_call_fallback_when_latest_bar_is_available(
    current_time: datetime,
    expected_latest: date,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    clock, sources = _Clock(), _watchlist_sources()
    clock.value = current_time
    prices = _Prices(clock)
    prices.full_history = True

    def current(symbol, root, *, question, refresh=False):
        return research_current_stock_v2(
            symbol,
            root,
            question=question,
            refresh=refresh,
            terminal_missing_diagnostic=True,
            clock=clock,
            calendar_transport=sources,
            snapshot_transport=sources,
            price_client=cast(BharatStockClient, prices),
        )

    def forbidden(_symbol, _root, _initial):
        raise AssertionError("fallback must not acquire")

    assert (
        main(
            [
                "research-run-current",
                "--contract-version",
                "v2",
                "--symbol",
                "PNB",
                "--storage-root",
                str(tmp_path),
                "--output",
                "json",
            ],
            current_stock_research_v2=current,
            current_stock_research_confirm_v2=partial(
                workflow_v2.confirm_latest_completed_stock_v2,
                clock=clock,
                calendar_transport=sources,
                snapshot_transport=sources,
                price_client=cast(BharatStockClient, prices),
            ),
            current_stock_research_previous_v2=forbidden,
        )
        == 0
    )
    row = json.loads(capsys.readouterr().out)["members"][0]
    assert row["fallback_outcome"] == "NOT_NEEDED"
    assert row["latest_official_completed_session"] == expected_latest.isoformat()
    assert row["lag_official_sessions"] == 0
    assert (
        row["selected_evidence_end_session"] == row["latest_official_completed_session"]
    )


def test_agent_swing_run_prior_attempt_shares_the_original_deadline(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    clock, sources = _Clock(), _watchlist_sources()
    latest = clock.value.date() - timedelta(days=1)
    attempts_before_fallback: list[int] = []

    class LaggedPrices(_Prices):
        def history(self, instrument, start, end, *, effect_guard=None):
            if start == end == latest:
                raise BharatStockError("EMPTY_HISTORY", member_local=True)
            result = super().history(instrument, start, end, effect_guard=effect_guard)
            if end == latest:
                return replace(
                    result,
                    rows=tuple(row for row in result.rows if row.session != latest),
                )
            return result

    prices = LaggedPrices(clock)
    prices.full_history = True

    def current(symbol, root, *, question, refresh=False):
        result = research_current_stock_v2(
            symbol,
            root,
            question=question,
            refresh=refresh,
            terminal_missing_diagnostic=True,
            clock=clock,
            calendar_transport=sources,
            snapshot_transport=sources,
            price_client=cast(BharatStockClient, prices),
        )
        attempts_before_fallback.append(len(prices.calls))
        clock.value = result.acquisition_deadline + timedelta(seconds=1)
        return result

    def previous(symbol, root, initial):
        raise AssertionError("expired decision deadline forbids prior acquisition")

    assert (
        main(
            [
                "research-run-current",
                "--contract-version",
                "v2",
                "--symbol",
                "PNB",
                "--storage-root",
                str(tmp_path),
                "--output",
                "json",
            ],
            current_stock_research_v2=current,
            current_stock_research_confirm_v2=partial(
                workflow_v2.confirm_latest_completed_stock_v2,
                clock=clock,
                calendar_transport=sources,
                snapshot_transport=sources,
                price_client=cast(BharatStockClient, prices),
            ),
            current_stock_research_previous_v2=previous,
        )
        == 1
    )
    row = json.loads(capsys.readouterr().out)["members"][0]
    assert row["fallback_outcome"] == "LATEST_NOT_CONFIRMED"
    assert row["lag_official_sessions"] is None
    assert len(prices.calls) == attempts_before_fallback[0]


def test_agent_swing_run_labels_mixed_latest_and_previous_stock_dates(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    clock, sources = _Clock(), _watchlist_sources()
    latest = clock.value.date() - timedelta(days=1)

    class MixedPrices(_Prices):
        def history(self, instrument, start, end, *, effect_guard=None):
            if instrument.symbol == "RELIANCE" and start == end == latest:
                raise BharatStockError("EMPTY_HISTORY", member_local=True)
            result = super().history(instrument, start, end, effect_guard=effect_guard)
            if instrument.symbol == "RELIANCE" and end == latest:
                return replace(
                    result,
                    rows=tuple(row for row in result.rows if row.session != latest),
                )
            return result

    prices = MixedPrices(clock)
    prices.full_history = True

    def current(symbol, root, *, question, refresh=False):
        return research_current_stock_v2(
            symbol,
            root,
            question=question,
            refresh=refresh,
            terminal_missing_diagnostic=True,
            clock=clock,
            calendar_transport=sources,
            snapshot_transport=sources,
            price_client=cast(BharatStockClient, prices),
        )

    def previous(symbol, root, initial):
        assert symbol == "RELIANCE"
        return workflow_v2.research_previous_completed_stock_v2(
            symbol,
            root,
            initial,
            clock=clock,
            calendar_transport=sources,
            snapshot_transport=sources,
            price_client=cast(BharatStockClient, prices),
        )

    assert (
        main(
            [
                "research-run-current",
                "--contract-version",
                "v2",
                "--symbol",
                "PNB",
                "--symbol",
                "RELIANCE",
                "--storage-root",
                str(tmp_path),
                "--output",
                "json",
            ],
            current_stock_research_v2=current,
            current_stock_research_confirm_v2=partial(
                workflow_v2.confirm_latest_completed_stock_v2,
                clock=clock,
                calendar_transport=sources,
                snapshot_transport=sources,
                price_client=cast(BharatStockClient, prices),
            ),
            current_stock_research_previous_v2=previous,
        )
        == 0
    )
    report = json.loads(capsys.readouterr().out)
    first, second = report["members"]
    assert first["fallback_outcome"] == "NOT_NEEDED"
    assert first["selected_evidence_end_session"] == latest.isoformat()
    assert first["lag_official_sessions"] == 0
    assert second["fallback_outcome"] == "APPLIED"
    assert second["selected_evidence_end_session"] != latest.isoformat()
    assert second["lag_official_sessions"] == 1
    assert report["jointly_comparable"] is False


def test_agent_research_run_rejects_invalid_list_before_research(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    def forbidden(*_args: object, **_kwargs: object) -> CurrentStockResearchResultV2:
        raise AssertionError("research called")

    for symbols in (("PNB", "PNB"), tuple(f"S{i}" for i in range(11)), ("pnb",)):
        args = [
            "research-run-current",
            *[part for symbol in symbols for part in ("--symbol", symbol)],
            "--storage-root",
            str(tmp_path),
            "--output",
            "json",
        ]
        assert main(args, current_stock_research_v2=forbidden) == 2
        output = capsys.readouterr()
        assert output.out == ""


def test_agent_research_run_preserves_missing_feature_reason(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    clock, sources = _Clock(), _watchlist_sources()
    prices = _Prices(clock)

    def research(
        symbol: str, storage_root: Path, *, question: str, refresh: bool = False
    ) -> CurrentStockResearchResultV2:
        return research_current_stock_v2(
            symbol,
            storage_root,
            question=cast(workflow_v2.QuestionV2, question),
            refresh=refresh,
            terminal_missing_diagnostic=True,
            clock=clock,
            calendar_transport=sources,
            snapshot_transport=sources,
            price_client=cast(BharatStockClient, prices),
        )

    assert (
        main(
            [
                "research-run-current",
                "--symbol",
                "PNB",
                "--storage-root",
                str(tmp_path),
                "--output",
                "json",
            ],
            current_stock_research_v2=research,
        )
        == 1
    )
    row = json.loads(capsys.readouterr().out)["members"][0]
    assert row["features"]["MARKET_STRUCTURE"]["fact"] is None
    assert row["features"]["MARKET_STRUCTURE"]["reason"]
    assert row["features"]["CANDLE_GEOMETRY"]["fact"] is not None


def test_agent_research_run_mixed_provider_failure_preserves_other_stock(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    clock, sources = _Clock(), _watchlist_sources()
    prices = _Prices(clock)
    prices.full_history = True

    def research(
        symbol: str, storage_root: Path, *, question: str, refresh: bool = False
    ) -> CurrentStockResearchResultV2:
        prices.failure = (
            BharatStockError("EMPTY_HISTORY", member_local=True)
            if symbol == "RELIANCE"
            else None
        )
        return research_current_stock_v2(
            symbol,
            storage_root,
            question=cast(workflow_v2.QuestionV2, question),
            refresh=refresh,
            terminal_missing_diagnostic=True,
            clock=clock,
            calendar_transport=sources,
            snapshot_transport=sources,
            price_client=cast(BharatStockClient, prices),
        )

    assert (
        main(
            [
                "research-run-current",
                "--symbol",
                "PNB",
                "--symbol",
                "RELIANCE",
                "--storage-root",
                str(tmp_path),
                "--output",
                "json",
            ],
            current_stock_research_v2=research,
        )
        == 1
    )
    output = capsys.readouterr().out
    report = json.loads(output)
    assert report["members"][0]["features"]["CANDLE_GEOMETRY"]["fact"] is not None
    assert report["members"][1]["features"]["CANDLE_GEOMETRY"]["fact"] is None
    assert report["jointly_comparable"] is False
    assert "private provider detail" not in output


def test_agent_research_run_rejects_duplicate_canonical_mapping(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    clock, sources = _Clock(), _watchlist_sources()
    sources.rows[1]["isin"] = sources.rows[0]["isin"]
    sources.rows[1]["instrument_key"] = sources.rows[0]["instrument_key"]
    prices = _Prices(clock)

    def research(
        symbol: str, storage_root: Path, *, question: str, refresh: bool = False
    ) -> CurrentStockResearchResultV2:
        return research_current_stock_v2(
            symbol,
            storage_root,
            question=cast(workflow_v2.QuestionV2, question),
            refresh=refresh,
            terminal_missing_diagnostic=True,
            clock=clock,
            calendar_transport=sources,
            snapshot_transport=sources,
            price_client=cast(BharatStockClient, prices),
        )

    assert (
        main(
            [
                "research-run-current",
                "--symbol",
                "PNB",
                "--symbol",
                "RELIANCE",
                "--storage-root",
                str(tmp_path),
                "--output",
                "json",
            ],
            current_stock_research_v2=research,
        )
        == 2
    )
    output = capsys.readouterr()
    assert output.out == "" and output.err == "request_invalid\n"


def test_agent_research_run_source_drift_fails_before_provider_call(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def forbidden(*_args: object, **_kwargs: object) -> CurrentStockResearchResultV2:
        raise AssertionError("provider called")

    monkeypatch.setitem(
        agent_api.AGENT_RESEARCH_RUN_RUNTIME_SOURCE_SHA256_V1,
        "src/swing_trading_ai_assistant/market_data/agent_research_run.py",
        "0" * 64,
    )
    assert (
        main(
            [
                "research-run-current",
                "--symbol",
                "PNB",
                "--storage-root",
                str(tmp_path),
                "--output",
                "json",
            ],
            current_stock_research_v2=forbidden,
        )
        == 2
    )
    output = capsys.readouterr()
    assert output.out == "" and output.err == "internal_error\n"


def test_agent_research_run_does_not_compare_different_sessions(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    clock, sources = _Clock(), _watchlist_sources()
    prices = _Prices(clock)
    prices.full_history = True

    def research(
        symbol: str, storage_root: Path, *, question: str, refresh: bool = False
    ) -> CurrentStockResearchResultV2:
        if symbol == "RELIANCE":
            clock.value = _NOW + timedelta(days=1)
        return research_current_stock_v2(
            symbol,
            storage_root,
            question=cast(workflow_v2.QuestionV2, question),
            refresh=refresh,
            terminal_missing_diagnostic=True,
            clock=clock,
            calendar_transport=sources,
            snapshot_transport=sources,
            price_client=cast(BharatStockClient, prices),
        )

    assert (
        main(
            [
                "research-run-current",
                "--symbol",
                "PNB",
                "--symbol",
                "RELIANCE",
                "--storage-root",
                str(tmp_path),
                "--output",
                "json",
            ],
            current_stock_research_v2=research,
        )
        == 0
    )
    report = json.loads(capsys.readouterr().out)
    first, second = report["members"]
    assert (
        first["features"]["CANDLE_GEOMETRY"]["fact"]["session"]
        != second["features"]["CANDLE_GEOMETRY"]["fact"]["session"]
    )
    assert report["jointly_comparable"] is False
    assert (
        report["comparison_reason"]
        == "MISSING_FEATURE_OR_SESSION_BASIS_OR_PROVENANCE_MISMATCH"
    )


def test_agent_research_run_unexpected_failure_emits_no_partial_json(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    clock, sources = _Clock(), _watchlist_sources()
    prices = _Prices(clock)

    def research(
        symbol: str, storage_root: Path, *, question: str, refresh: bool = False
    ) -> CurrentStockResearchResultV2:
        if symbol == "RELIANCE":
            raise RuntimeError("private provider detail")
        return research_current_stock_v2(
            symbol,
            storage_root,
            question=cast(workflow_v2.QuestionV2, question),
            refresh=refresh,
            terminal_missing_diagnostic=True,
            clock=clock,
            calendar_transport=sources,
            snapshot_transport=sources,
            price_client=cast(BharatStockClient, prices),
        )

    assert (
        main(
            [
                "research-run-current",
                "--symbol",
                "PNB",
                "--symbol",
                "RELIANCE",
                "--storage-root",
                str(tmp_path),
                "--output",
                "json",
            ],
            current_stock_research_v2=research,
        )
        == 2
    )
    output = capsys.readouterr()
    assert output.out == "" and output.err == "internal_error\n"


def test_agent_research_run_terminal_mapping_failure_has_typed_missing_facts(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    clock, sources = _Clock(), _watchlist_sources()
    sources.failure_url = UPSTOX_NSE_INSTRUMENTS_URL
    prices = _Prices(clock)

    def research(
        symbol: str, storage_root: Path, *, question: str, refresh: bool = False
    ) -> CurrentStockResearchResultV2:
        return research_current_stock_v2(
            symbol,
            storage_root,
            question=cast(workflow_v2.QuestionV2, question),
            refresh=refresh,
            terminal_missing_diagnostic=True,
            clock=clock,
            calendar_transport=sources,
            snapshot_transport=sources,
            price_client=cast(BharatStockClient, prices),
        )

    assert (
        main(
            [
                "research-run-current",
                "--symbol",
                "PNB",
                "--storage-root",
                str(tmp_path),
                "--output",
                "json",
            ],
            current_stock_research_v2=research,
        )
        == 1
    )
    report = json.loads(capsys.readouterr().out)
    row = report["members"][0]
    assert row["research_status"] == "UNAVAILABLE"
    assert row["canonical_stock"] is None
    assert set(row["features"]) == {
        "CANDLE_GEOMETRY",
        "PREVIOUS_CLOSE_COMPARISON",
        "MARKET_STRUCTURE",
    }
    for feature in row["features"].values():
        assert feature["availability"] == "UNAVAILABLE"
        assert feature["support"] == "NOT_ESTABLISHED"
        assert feature["reason"] == row["research_code"]
        assert feature["fact"] is None
        assert feature["source_identity_sha256"] is None
    assert [item["availability"] for item in row["context"]] == ["NOT_ATTEMPTED"] * 3
    assert report["jointly_comparable"] is False
    assert prices.calls == []


def test_producer_identity_excludes_decision_projection(monkeypatch):
    paths = {
        **CURRENT_STOCK_RESEARCH_RUNTIME_SOURCE_SHA256_V1,
        **CURRENT_STOCK_RESEARCH_RUNTIME_SOURCE_SHA256_V2,
    }
    assert not any("setup_screen" in path for path in paths)

    seen = []
    original = current_stock_research_v2.runtime_source_sha256

    def spy(module_name, root, relative):
        seen.append(relative)
        return original(module_name, root, relative)

    monkeypatch.setattr(current_stock_research_v2, "runtime_source_sha256", spy)
    current_stock_research_v2._runtime_identity()

    assert seen
    assert not any("setup_screen" in path for path in seen)


def test_capture_window_builds_the_nse_client(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: dict[str, object] = {}

    class FakeNseClient:
        def __init__(self, **kwargs: object) -> None:
            seen.update(kwargs)

    monkeypatch.setattr(workflow_v2, "NseCaptureClient", FakeNseClient)

    def fake_prepare(request, root, lease, window, client, **kwargs):  # noqa: ANN001
        kwargs["request_attempt_observer"](request)
        return capture_api.CaptureResultV2("INSUFFICIENT_EVIDENCE", None, "TEST_STOP")

    monkeypatch.setattr(workflow_v2.legacy, "_prepare_capture", fake_prepare)
    request = SimpleNamespace(sessions=(date(2026, 10, 12),))

    result, submitted = workflow_v2._capture_window(  # pyright: ignore[reportPrivateUsage]
        cast(Any, request),
        tmp_path,
        cast(Any, None),
        cast(Any, None),
        None,
        provider="nse-bhavcopy",
        refresh=True,
    )

    assert seen["storage_root"] == tmp_path
    assert seen["sessions"] == request.sessions
    assert result.code == "INSUFFICIENT_EVIDENCE"
    assert submitted is request


def test_capture_window_builds_the_bharatstock_client(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: dict[str, object] = {}

    class FakeBharatStockClient:
        def __init__(self, **kwargs: object) -> None:
            seen.update(kwargs)

    monkeypatch.setattr(workflow_v2, "BharatStockClient", FakeBharatStockClient)

    def fake_prepare(request, root, lease, window, client, **kwargs):  # noqa: ANN001
        kwargs["request_attempt_observer"](request)
        return capture_api.CaptureResultV2("INSUFFICIENT_EVIDENCE", None, "TEST_STOP")

    monkeypatch.setattr(workflow_v2.legacy, "_prepare_capture", fake_prepare)
    request = SimpleNamespace(sessions=(date(2026, 10, 12),))

    workflow_v2._capture_window(  # pyright: ignore[reportPrivateUsage]
        cast(Any, request),
        tmp_path,
        cast(Any, None),
        cast(Any, None),
        None,
        provider="bharatstock",
        refresh=True,
    )

    assert seen["session_cache_root"] == tmp_path
    assert seen["refresh_terminal"] is True


def test_capture_window_rejects_an_unknown_provider(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        workflow_v2.legacy,
        "_prepare_capture",
        lambda *args, **kwargs: capture_api.CaptureResultV2(
            "INSUFFICIENT_EVIDENCE", None, "TEST_STOP"
        ),
    )
    request = SimpleNamespace(sessions=(date(2026, 10, 12),))

    with pytest.raises(ValueError, match="unsupported price provider"):
        workflow_v2._capture_window(  # pyright: ignore[reportPrivateUsage]
            cast(Any, request),
            tmp_path,
            cast(Any, None),
            cast(Any, None),
            None,
            provider="upstox",
            refresh=True,
        )


def _special_epoch_ms(day: date, hour: int, minute: int) -> int:
    local = datetime(
        day.year, day.month, day.day, hour, minute, tzinfo=ZoneInfo("Asia/Kolkata")
    )
    return int(local.timestamp()) * 1000


def _special_2027_calendar_sources(coverage_to: date) -> _OfficialSources:
    base_sources = _OfficialSources()

    class _SpecialSources(_OfficialSources):
        def get(self, url: str, headers: dict[str, str]) -> HttpResponse:
            body: bytes | None = None
            if url == UPSTOX_HOLIDAYS_URL:
                body = json.dumps(
                    {
                        "status": "success",
                        "data": [
                            {
                                "date": "2027-01-01",
                                "description": "Special session",
                                "holiday_type": "SPECIAL_TIMING",
                                "closed_exchanges": [],
                                "open_exchanges": [
                                    {
                                        "exchange": "NSE",
                                        "start_time": _special_epoch_ms(
                                            date(2027, 1, 1), 10, 0
                                        ),
                                        "end_time": _special_epoch_ms(
                                            date(2027, 1, 1), 14, 0
                                        ),
                                    }
                                ],
                            }
                        ],
                    }
                ).encode()
            elif url in (
                nse_holiday_master_url_v1(2026),
                nse_holiday_master_url_v1(2027),
            ):
                year = 2026 if url.endswith("2026") else 2027
                closed = date(2026, 8, 15) if year == 2026 else date(2027, 1, 26)
                payload: dict[str, list[object]] = {
                    segment: []
                    for segment in (
                        "CBM",
                        "CD",
                        "CM",
                        "CMOT",
                        "COM",
                        "EGR",
                        "FO",
                        "IRD",
                        "MF",
                        "NDM",
                        "NTRP",
                        "SLBS",
                    )
                }
                payload["CM"] = [
                    {
                        "tradingDate": closed.strftime("%d-%b-%Y"),
                        "weekDay": closed.strftime("%A"),
                        "description": "Official holiday",
                        "morning_session": None,
                        "evening_session": None,
                    }
                ]
                body = json.dumps(payload).encode()
            elif "/v2/market/timings/" in url:
                day = date.fromisoformat(url.rsplit("/", 1)[-1])
                rows = []
                if day.weekday() < 5:
                    rows.append(
                        {
                            "exchange": "NSE",
                            "start_time": _special_epoch_ms(day, 9, 15),
                            "end_time": _special_epoch_ms(day, 15, 30),
                        }
                    )
                body = json.dumps({"status": "success", "data": rows}).encode()
            if body is None:
                return base_sources.get(url, headers)
            self.requests.append(url)
            return HttpResponse(
                200,
                body,
                HttpResponseHeaders.from_items((("Content-Type", "application/json"),)),
                request_url=url,
                response_url=url,
            )

    del coverage_to
    return _SpecialSources()


def _write_special_jan1_bhavcopy(root: Path) -> None:
    session = date(2027, 1, 1)
    lines = [
        "TradDt,BizDt,Sgmt,Src,FinInstrmTp,FinInstrmId,ISIN,TckrSymb,SctySrs,"
        "OpnPric,HghPric,LwPric,ClsPric,LastPric,PrvsClsgPric,TtlTradgVol,"
        "TtlTrfVal,TtlNbOfTxsExctd",
        f"{session},{session},CM,NSE,STK,1,INE002A01018,RELIANCE,EQ,"
        "100,101,99,100.5,100.5,100,1000,1000000,10",
    ]
    buffer = BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(
            f"BhavCopy_NSE_CM_0_0_0_{session:%Y%m%d}_F_0000.csv",
            "\n".join(lines) + "\n",
        )
    body = buffer.getvalue()
    sha = hashlib.sha256(body).hexdigest()
    directory = (
        root
        / "bhavcopy-raw"
        / "source=nse-cm"
        / "format=udiff"
        / f"session={session.isoformat()}"
    )
    directory.mkdir(parents=True, exist_ok=True)
    (directory / f"{sha}.zip").write_bytes(body)
    (directory / f"{sha}.json").write_text(
        json.dumps(
            {
                "schema": "nse-bhavcopy-raw@v1",
                "session": session.isoformat(),
                "format": "udiff",
                "sha256": sha,
            }
        )
    )


@pytest.mark.parametrize(
    "clock_value",
    [
        datetime(
            2027, 1, 1, 11, 0, tzinfo=UTC
        ),  # Friday 1 Jan 16:30 IST after special close
        datetime(2027, 1, 2, 4, 0, tzinfo=UTC),  # Saturday 2 Jan 09:30 IST recovery run
    ],
)
def test_v2_live_calendar_corroborates_jan1_special_session_into_structure_window(
    tmp_path: Path, clock_value: datetime
) -> None:
    from swing_trading_ai_assistant.market_data.signal_decisions_scan_v3 import (  # noqa: PLC0415
        _structure_session,
    )

    root = tmp_path / "store"
    root.mkdir(mode=0o700)
    init_lease = StorageRootLease.try_acquire(root)
    assert init_lease.lease is not None
    init_lease.lease.close()
    _write_special_jan1_bhavcopy(root)
    clock = _Clock(value=clock_value)
    coverage_to = clock_value.astimezone(ZoneInfo("Asia/Kolkata")).date()
    coverage_from = coverage_to - timedelta(days=39)
    sources = _special_2027_calendar_sources(coverage_to)
    prices = _Prices(clock)
    prices.full_history = True
    prices.closed_days = {
        coverage_from + timedelta(days=offset)
        for offset in range((coverage_to - coverage_from).days + 1)
        if (coverage_from + timedelta(days=offset)).weekday() >= 5
    }

    result = research_current_stock_v2(
        "PNB",
        root,
        question="CURRENT_STRUCTURE",
        refresh=True,
        clock=clock,
        calendar_transport=sources,
        snapshot_transport=sources,
        price_client=cast(BharatStockClient, prices),
        reuse_captured_terminal=True,
    )

    assert result.status == "READY", (result.stage, result.code, result.limitations)
    assert result.code != "CALENDAR_UNRESOLVED"
    assert all(
        not item.startswith("calendar_unresolved:") for item in result.limitations
    )
    assert _structure_session(result.packet) == date(2027, 1, 1)


def test_v2_live_calendar_without_bhavcopy_still_blocks_jan1_as_unresolved(
    tmp_path: Path,
) -> None:
    root = tmp_path / "store-unc"
    root.mkdir(mode=0o700)
    init_lease = StorageRootLease.try_acquire(root)
    assert init_lease.lease is not None
    init_lease.lease.close()
    clock_value = datetime(2027, 1, 1, 11, 0, tzinfo=UTC)
    clock = _Clock(value=clock_value)
    sources = _special_2027_calendar_sources(date(2027, 1, 1))
    prices = _Prices(clock)
    prices.full_history = True

    result = research_current_stock_v2(
        "PNB",
        root,
        question="CURRENT_STRUCTURE",
        refresh=True,
        clock=clock,
        calendar_transport=sources,
        snapshot_transport=sources,
        price_client=cast(BharatStockClient, prices),
        reuse_captured_terminal=True,
    )

    assert result.status != "READY"
    assert result.stage == "calendar"
    assert result.code == "CALENDAR_UNRESOLVED"
    assert any(
        "calendar_unresolved:2027-01-01:UNRESOLVED_SPECIAL_SESSION" in item
        for item in result.limitations
    )


def test_v1_live_calendar_corroborates_jan1_special_session(tmp_path: Path) -> None:
    root = tmp_path / "store-v1"
    root.mkdir(mode=0o700)
    init_lease = StorageRootLease.try_acquire(root)
    assert init_lease.lease is not None
    init_lease.lease.close()
    _write_special_jan1_bhavcopy(root)
    clock_value = datetime(2027, 1, 1, 11, 0, tzinfo=UTC)
    clock = _Clock(value=clock_value)
    sources = _special_2027_calendar_sources(date(2027, 1, 1))
    prices = _Prices(clock)

    result = research_current_stock_v1(
        "PNB",
        root,
        refresh=True,
        clock=clock,
        calendar_transport=sources,
        snapshot_transport=sources,
        price_client=cast(BharatStockClient, prices),
    )

    assert result.stage != "calendar", (result.stage, result.code)
    assert date(2027, 1, 1) in result.selected_sessions
    assert date(2026, 12, 31) in result.selected_sessions
