"""Automated, source-bound G03 safety eligibility for one retained observation."""

from __future__ import annotations

import hashlib
import json
import re
import time
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, localcontext
from functools import lru_cache
from pathlib import Path
from typing import Final, Protocol, cast
from zoneinfo import ZoneInfo

from swing_trading_ai_assistant.research_packet.bharatstock_v2 import (
    BharatStockResearchPacketV2,
    validate_bharatstock_research_packet_v2,
)

from .bharatstock import (
    BharatStockClient,
    BharatStockError,
    BharatStockHistory,
    BharatStockInstrument,
)
from .bharatstock_capture import NSE_VOLUME_BASIS, schedule_identity_v2
from .corporate_actions import (
    CorporateActionSnapshotV1,
    UpstoxCorporateActionsClientV1,
)
from .credentials import AccessToken, EnvironmentAccessTokenProvider
from .current_stock_research_v2 import CurrentStockResearchResultV2
from .http import UrllibHttpTransport
from .nse_bhavcopy import NseBhavcopyProvider
from .nse_capture import NseCaptureClient
from .runtime_source_verifier import runtime_source_sha256
from .schedule_evidence import (
    MAX_SCHEDULE_BYTES,
    ExpectedSessionSchedule,
    ScheduleEvidenceStore,
    ScheduleOutcome,
    ScheduleSession,
    schedule_covers_full_calendar_range,
    schedule_digest,
)
from .stock_eligibility_v3_runtime_identity_manifest import (
    STOCK_ELIGIBILITY_RUNTIME_SOURCE_SHA256_V3,
)
from .stock_observations import read_stock_observation_v1
from .storage_root_lease import StorageRootLease, StorageRootLeaseError
from .upstox_full_quote_v3 import (
    UpstoxFullQuoteAuthenticationError,
    UpstoxFullQuoteAuthorizationError,
    UpstoxFullQuoteCorruptError,
    UpstoxFullQuoteProviderResponseError,
    UpstoxFullQuoteRateLimitedError,
    UpstoxFullQuoteV3,
    UpstoxFullQuoteV3Client,
)

SCHEMA: Final = "stock-eligibility@v3"
SAFETY_POLICY_IDENTIFIER: Final = "supported-signal-safety-policy@v1"
_DIGEST: Final = re.compile(r"[0-9a-f]{64}\Z")
_IST: Final = ZoneInfo("Asia/Kolkata")
_QUOTE_MAX_AGE: Final = timedelta(minutes=15)
# A provider timestamp a fraction of a second ahead of the local retrieval clock
# is ordinary skew, not staleness; only a materially future stamp is rejected.
_QUOTE_MAX_FUTURE_SKEW: Final = timedelta(minutes=2)
_AFTER_CLOSE_MAX_RETRIEVAL: Final = timedelta(hours=6)
_HISTORY_CALENDAR_DAYS: Final = 420
_MIN_HISTORY_SESSIONS: Final = 252
_TURNOVER_WINDOW: Final = 20
_NSE_RECENT_EXACT_CALENDAR_DAYS: Final = 39
_MIN_MEDIAN_TURNOVER: Final = Decimal("10000000")
_MIN_PRICE: Final = Decimal("20")
_MIN_CIRCUIT_DISTANCE: Final = Decimal("0.02")
_MAX_RELATIVE_SPREAD: Final = Decimal("0.02")
_ACTION_BLACKOUT_DAYS: Final = 7
_MAX_RESULT_BYTES: Final = 128 * 1024
_SOURCES: Final = (
    "src/swing_trading_ai_assistant/market_data/stock_eligibility_v3.py",
    "src/swing_trading_ai_assistant/market_data/bharatstock.py",
    "src/swing_trading_ai_assistant/market_data/bharatstock_capture.py",
    "src/swing_trading_ai_assistant/market_data/corporate_actions.py",
    "src/swing_trading_ai_assistant/market_data/credentials.py",
    "src/swing_trading_ai_assistant/market_data/http.py",
    "src/swing_trading_ai_assistant/market_data/runtime_source_verifier.py",
    "src/swing_trading_ai_assistant/market_data/schedule_evidence.py",
    "src/swing_trading_ai_assistant/market_data/stock_observations.py",
    "src/swing_trading_ai_assistant/market_data/storage_root_lease.py",
    "src/swing_trading_ai_assistant/market_data/upstox_full_quote_v3.py",
    "src/swing_trading_ai_assistant/market_data/nse_capture.py",
    "src/swing_trading_ai_assistant/market_data/nse_bhavcopy.py",
    "src/swing_trading_ai_assistant/market_data/daily_candle_provider.py",
)
_LIMITATIONS: Final = (
    "This is a bounded research-safety screen, not an order, target, position size, profitability claim or suitability assessment.",
    "Passing the current book screen does not establish fill probability, market impact or execution capacity.",
    "The corporate-action screen covers only provider-supported dividends, bonus issues, splits and rights events; it does not clear broader event, disclosure, surveillance or news risk.",
    "Provider-observable history supports only the stated rolling measurements; it does not prove listing age or future availability.",
)
_POLICY: Final = {
    "identifier": SAFETY_POLICY_IDENTIFIER,
    "history_calendar_days": _HISTORY_CALENDAR_DAYS,
    "minimum_history_sessions": _MIN_HISTORY_SESSIONS,
    "turnover_window_sessions": _TURNOVER_WINDOW,
    "minimum_median_turnover_inr": "10000000",
    "minimum_price_inr": "20",
    "minimum_circuit_distance": "0.02",
    "maximum_relative_spread": "0.02",
    "corporate_action_blackout_days": _ACTION_BLACKOUT_DAYS,
    "quote_maximum_age_seconds": int(_QUOTE_MAX_AGE.total_seconds()),
    "quote_maximum_future_skew_seconds": int(_QUOTE_MAX_FUTURE_SKEW.total_seconds()),
    "after_close_quote_close_alignment_seconds": int(_QUOTE_MAX_AGE.total_seconds()),
    "after_close_quote_maximum_retrieval_seconds": int(
        _AFTER_CLOSE_MAX_RETRIEVAL.total_seconds()
    ),
}


class _V3Providers(Protocol):
    def get_quote(self, isin: str, symbol: str) -> UpstoxFullQuoteV3: ...

    def get_history(
        self, instrument: BharatStockInstrument, end: date
    ) -> BharatStockHistory: ...

    def get_corporate_actions(self, isin: str) -> CorporateActionSnapshotV1: ...


@dataclass(frozen=True, slots=True)
class _AdmittedObservation:
    symbol: str
    isin: str
    instrument: BharatStockInstrument
    latest_completed_session: date
    mapping_identity_sha256: str
    structure_source_identity_sha256: str
    capture_revision_identity_sha256: str
    schedule_evidence_sha256: str
    schedule_source: str
    schedule_source_release: str
    schedule_identity_sha256: str
    provider: str


_UNRESOLVED_REASON_PREFIX: Final = "UNRESOLVED_"
_STRICT_DATE: Final = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}\Z")


class SessionDates(frozenset[date]):
    """Session date frozenset carrying uncorroborated unresolved dates.

    Behaves identically to a plain ``frozenset`` for membership, length,
    equality, hashing, and tuple unpacking while exposing ``unresolved`` for
    date-local fail-closed consumers.
    """

    unresolved: frozenset[date]

    def __new__(
        cls,
        items: Iterable[date] = (),
        *,
        unresolved: Iterable[date] = (),
    ) -> SessionDates:
        # frozenset.__new__ typeshed overload declares Iterable[Unknown] and
        # rejects positional items; runtime CPython frozenset new requires them.
        obj = cast(SessionDates, frozenset.__new__(cls, items))  # pyright: ignore[reportCallIssue, reportUnknownMemberType]
        obj.unresolved = frozenset(unresolved)
        return obj

    def __init__(
        self,
        items: Iterable[date] = (),
        *,
        unresolved: Iterable[date] = (),
    ) -> None:
        # Contents are created once in __new__; do not re-run frozenset init.
        return


def _schedule_boundary_date(value: object) -> date | None:
    if type(value) is not str or _STRICT_DATE.fullmatch(value) is None:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def _classified_window_day(
    item: object, covered_from: date, covered_to: date
) -> date | None:
    if type(item) is not dict:
        return None
    day = _schedule_boundary_date(cast(dict[str, object], item).get("trade_date"))
    if day is None or not covered_from <= day <= covered_to:
        return None
    return day


def _partition_schedule_window(  # noqa: C901 - explicit disjoint partition gate
    raw_sessions: list[object],
    raw_closures: list[object],
    covered_from: date,
    covered_to: date,
) -> tuple[set[date], dict[date, str]] | None:
    """Return ``(trade_dates, unresolved_reasons)`` for an exhaustive partition.

    ``trade_dates``, non-unresolved closures, and ``unresolved_reasons`` must be
    pairwise disjoint and classify every calendar day in
    ``[covered_from, covered_to]``; otherwise the whole schedule is malformed.
    """
    trade_dates: set[date] = set()
    closed_dates: set[date] = set()
    unresolved: dict[date, str] = {}
    for item in raw_sessions:
        day = _classified_window_day(item, covered_from, covered_to)
        if day is None:
            return None
        trade_dates.add(day)
    for item in raw_closures:
        day = _classified_window_day(item, covered_from, covered_to)
        if day is None:
            return None
        reason = cast(dict[str, object], item).get("reason")
        if type(reason) is not str or not reason:
            return None
        if reason.startswith(_UNRESOLVED_REASON_PREFIX):
            unresolved[day] = reason
        else:
            closed_dates.add(day)
    if (
        trade_dates & closed_dates
        or trade_dates & unresolved.keys()
        or closed_dates & unresolved.keys()
    ):
        return None
    classified_count = len(trade_dates) + len(closed_dates) + len(unresolved)
    if classified_count != (covered_to - covered_from).days + 1:
        return None
    return trade_dates, unresolved


def _corroborate_special_session_dates(
    storage_root: Path, unresolved_map: Mapping[date, str]
) -> frozenset[date]:
    """Corroborate exact UNRESOLVED_SPECIAL_SESSION dates via official bhavcopy."""
    return frozenset(
        day
        for day, reason in unresolved_map.items()
        if reason == "UNRESOLVED_SPECIAL_SESSION"
        and nse_raw_session_published(storage_root, day)
    )


def _retained_schedules(  # noqa: C901 - explicit retained-schedule validation boundary
    storage_root: Path,
) -> tuple[tuple[datetime, str, date, date, SessionDates], ...]:
    """Read digest-verified NSE schedules as 5-tuples with date-local unresolved.

    Returns ``(as_of, digest, covered_from, covered_to, sessions)`` sorted by
    ``(as_of, digest)``. ``sessions`` is a ``SessionDates`` frozenset subclass
    whose ``unresolved`` attribute holds remaining uncorroborated dates.
    """
    schedules: list[tuple[datetime, str, date, date, SessionDates]] = []
    for path in sorted((storage_root / "calendar-schedules" / "sha256").glob("*.json")):
        digest = path.stem
        if re.fullmatch(r"[0-9a-f]{64}", digest) is None:
            continue
        try:
            if path.stat().st_size > MAX_SCHEDULE_BYTES:
                continue
            raw = path.read_bytes()
            if hashlib.sha256(raw).hexdigest() != digest:
                continue
            payload = json.loads(raw)
        except (OSError, ValueError):
            continue
        if type(payload) is not dict:
            continue
        value = cast(dict[str, object], payload)
        release = value.get("source_release")
        if (
            type(value.get("schema_version")) is not int
            or value["schema_version"] not in {1, 2, 3}
            or value.get("source") != "nse-upstox-composed-calendar"
            or type(release) is not str
            or re.fullmatch(r"composed-calendar@v1=[0-9a-f]{64}", release) is None
            or value.get("timezone") != "Asia/Kolkata"
        ):
            continue
        covered_from = _schedule_boundary_date(value.get("covered_from"))
        covered_to = _schedule_boundary_date(value.get("covered_to"))
        as_of_text = value.get("as_of")
        if (
            covered_from is None
            or covered_to is None
            or type(as_of_text) is not str
            or covered_from > covered_to
        ):
            continue
        try:
            as_of = datetime.fromisoformat(as_of_text.replace("Z", "+00:00"))
        except ValueError:
            continue
        if as_of.tzinfo is None or as_of.utcoffset() != timedelta(0):
            continue
        sessions = value.get("sessions")
        closures = value.get("closures")
        if type(sessions) is not list or type(closures) is not list:
            continue
        partition = _partition_schedule_window(
            cast(list[object], sessions),
            cast(list[object], closures),
            covered_from,
            covered_to,
        )
        if partition is None:
            continue
        trade_dates, unresolved_map = partition
        corroborated = _corroborate_special_session_dates(storage_root, unresolved_map)
        schedules.append(
            (
                as_of,
                digest,
                covered_from,
                covered_to,
                SessionDates(
                    trade_dates | corroborated,
                    unresolved=set(unresolved_map) - corroborated,
                ),
            )
        )
    schedules.sort(key=lambda item: (item[0], item[1]))
    return tuple(schedules)


@lru_cache(maxsize=32)
def _compose_expected_sessions(
    storage_root_text: str,
    start: date,
    end: date,
    require_end: bool,
) -> tuple[date, ...]:
    schedules = _retained_schedules(Path(storage_root_text))
    if not schedules:
        raise ValueError("retained NSE schedule does not cover the requested range")
    covered: dict[date, bool] = {}
    is_unresolved: dict[date, bool] = {}
    for _as_of, _digest, covered_from, covered_to, sessions in schedules:
        lower = max(start, covered_from)
        upper = min(end, covered_to)
        if lower > upper:
            continue
        for ordinal in range(lower.toordinal(), upper.toordinal() + 1):
            current = date.fromordinal(ordinal)
            covered[current] = current in sessions
            is_unresolved[current] = current in sessions.unresolved
    ordinals = range(start.toordinal(), end.toordinal() + 1)
    absent = [
        date.fromordinal(ordinal)
        for ordinal in ordinals
        if date.fromordinal(ordinal) not in covered
    ]
    if absent:
        raise ValueError("retained NSE schedule does not cover the requested range")
    unresolved_in_range = sorted(
        date.fromordinal(ordinal)
        for ordinal in range(start.toordinal(), end.toordinal() + 1)
        if is_unresolved.get(date.fromordinal(ordinal), False)
    )
    if unresolved_in_range:
        first = unresolved_in_range[0].isoformat()
        raise ValueError(f"retained NSE schedule has unresolved date {first}")
    ordered = tuple(sorted(session for session, open_ in covered.items() if open_))
    if require_end and (not ordered or ordered[-1] != end):
        raise ValueError("retained NSE schedule does not include the end session")
    return ordered


def nse_expected_sessions(
    storage_root: Path,
    start: date,
    end: date,
    *,
    require_end: bool = True,
) -> tuple[date, ...]:
    """Compose the newest digest-verified NSE schedule revision per date."""
    if start > end:
        raise ValueError("invalid NSE session range")
    return _compose_expected_sessions(str(storage_root), start, end, require_end)


def nse_raw_session_published(storage_root: Path, session: date) -> bool:
    """True only for a complete retained official NSE bhavcopy session."""
    try:
        provider = NseBhavcopyProvider(storage_root=storage_root, as_of=session)
        return provider.cached_session_published(session)
    except Exception:  # noqa: BLE001 - corrupt raw cache fails closed as unpublished
        return False


def _validate_recent_nse_history(
    storage_root: Path,
    history: BharatStockHistory,
    end: date,
) -> None:
    """Require every calendar-backed recent session in the NSE history.

    The retained composed calendar is deliberately bounded to a short rolling
    window. Older sessions are provider-published and only feed the 252-session
    listing-age count; a missing older session can only fail that count closed.
    """
    recent_start = end - timedelta(days=_NSE_RECENT_EXACT_CALENDAR_DAYS - 1)
    try:
        expected = nse_expected_sessions(
            storage_root, recent_start, end, require_end=False
        )
    except ValueError:
        raise BharatStockError("HISTORY_INCOMPLETE", member_local=False) from None
    expected_set = set(expected)
    observed = {
        row.session for row in history.rows if recent_start <= row.session <= end
    }
    if expected_set - observed:
        raise BharatStockError("HISTORY_INCOMPLETE", member_local=False)
    if any(
        not nse_raw_session_published(storage_root, session)
        for session in observed - expected_set
    ):
        raise BharatStockError("HISTORY_INCOMPLETE", member_local=False)


class _LiveProviders:
    """Lazily construct the existing configured provider clients for one run."""

    def __init__(
        self,
        *,
        clock: Callable[[], datetime],
        storage_root: Path | None = None,
        provider: str = "bharatstock",
    ) -> None:
        if provider not in {"bharatstock", "nse-bhavcopy"}:
            raise ValueError("unsupported provider")
        if provider == "nse-bhavcopy":
            if storage_root is None:
                raise ValueError("storage root required for nse-bhavcopy history")
            if StorageRootLease.admit_existing_private_identity(storage_root) is None:
                raise ValueError(
                    "owner-private storage root required for nse-bhavcopy history"
                )
        self._clock = clock
        self._storage_root = storage_root
        self._provider = provider
        self._token_provider: EnvironmentAccessTokenProvider | None = None
        self._quote_client: UpstoxFullQuoteV3Client | None = None
        self._actions_client: UpstoxCorporateActionsClientV1 | None = None
        self._history_client: BharatStockClient | NseCaptureClient | None = None

    def _access_token(self) -> AccessToken:
        if self._token_provider is None:
            self._token_provider = EnvironmentAccessTokenProvider()
        return self._token_provider.get_access_token()

    def get_quote(self, isin: str, symbol: str) -> UpstoxFullQuoteV3:
        if self._quote_client is None:
            self._quote_client = UpstoxFullQuoteV3Client(
                UrllibHttpTransport(max_body_bytes=1024 * 1024), clock=self._clock
            )
        return self._quote_client.fetch(isin, symbol, self._access_token())

    def get_history(
        self, instrument: BharatStockInstrument, end: date
    ) -> BharatStockHistory:
        start = end - timedelta(days=_HISTORY_CALENDAR_DAYS - 1)
        if self._history_client is None:
            if self._provider == "nse-bhavcopy":
                if self._storage_root is None:
                    raise ValueError("storage root required for nse-bhavcopy history")
                self._history_client = NseCaptureClient(
                    storage_root=self._storage_root,
                    request_gate=lambda: time.sleep(0.1),
                )
            else:
                self._history_client = BharatStockClient()
        history = self._history_client.history(instrument, start, end)
        if self._provider == "nse-bhavcopy" and self._storage_root is not None:
            _validate_recent_nse_history(self._storage_root, history, end)
        return history

    def get_corporate_actions(self, isin: str) -> CorporateActionSnapshotV1:
        if self._actions_client is None:
            self._actions_client = UpstoxCorporateActionsClientV1(
                UrllibHttpTransport(max_body_bytes=1024 * 1024), clock=self._clock
            )
        return self._actions_client.fetch_strict_with_access_token(
            isin, self._access_token()
        )


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _canonical_bytes(value: object) -> bytes:
    return (
        json.dumps(
            value,
            ensure_ascii=True,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode("utf-8")
        + b"\n"
    )


def _digest(value: object) -> str:
    return hashlib.sha256(_canonical_bytes(value)).hexdigest()


def _decimal_text(value: Decimal) -> str:
    text = format(value, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return "0" if text == "-0" else text


def _instant(value: datetime) -> str:
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _runtime_identity() -> str:
    if tuple(STOCK_ELIGIBILITY_RUNTIME_SOURCE_SHA256_V3) != _SOURCES:
        raise ValueError("stock eligibility V3 runtime inventory invalid")
    root = Path(__file__).parent.parent
    observed: dict[str, str] = {}
    for relative, expected in STOCK_ELIGIBILITY_RUNTIME_SOURCE_SHA256_V3.items():
        module = ".".join(Path(relative).with_suffix("").parts[1:])
        actual = runtime_source_sha256(module, root, relative)
        if actual != expected:
            raise ValueError("stock eligibility V3 runtime identity invalid")
        observed[relative] = actual
    return _digest(observed)


def _valid_request(storage_root: object, observation: object) -> tuple[Path, str]:
    if (
        not isinstance(storage_root, Path)
        or not storage_root.is_absolute()
        or type(observation) is not str
        or _DIGEST.fullmatch(observation) is None
    ):
        raise ValueError("invalid observation request")
    return storage_root, observation


def _admit_observation(
    observation: object,
) -> _AdmittedObservation | None:
    if type(observation) is not CurrentStockResearchResultV2:
        raise ValueError("invalid admitted observation")
    observation.canonical_json_bytes()
    if observation.question != "CURRENT_STRUCTURE":
        raise ValueError("current structure observation required")
    if observation.status != "READY" or observation.packet is None:
        return None
    if type(observation.packet) is not BharatStockResearchPacketV2:
        raise ValueError("unsupported current structure packet")
    packet = validate_bharatstock_research_packet_v2(observation.packet)
    if len(packet.members) != 1 or len(packet.mapping_projection.members) != 1:
        raise ValueError("invalid current structure cohort")
    mapping = packet.mapping_projection.members[0]
    member = packet.members[0]
    feature = member.feature("MARKET_STRUCTURE")
    source = packet.source("MARKET_STRUCTURE")
    if not (
        feature is not None
        and source is not None
        and feature.availability == "OBSERVED"
        and feature.support == "SUPPORTED"
        and feature.comparability == "SUPPORTED"
    ):
        return None
    bars = feature.source_bars
    sessions = source.admitted_sessions
    if (
        len(bars) != 21
        or len(sessions) != 21
        or tuple(item.session for item in bars) != sessions
        or tuple(sorted(set(sessions))) != sessions
        or observation.evidence_known_at != source.known_at
        or source.decision_cutoff != observation.acquisition_deadline
        or source.price_basis != packet.price_basis
        or source.volume_basis not in {"SOURCE_REPORTED", NSE_VOLUME_BASIS}
        or (mapping.isin, mapping.exchange, mapping.effective_symbol)
        != (member.member.isin, member.member.exchange, member.member.symbol)
        or mapping.exchange != "NSE"
        or mapping.instrument_type != "EQUITY"
        or mapping.segment != "EQ"
        or observation.symbol != mapping.effective_symbol
        or any(
            not (
                item.low <= item.open <= item.high
                and item.low <= item.close <= item.high
                and item.open > 0
                and item.high > 0
                and item.low > 0
                and item.close > 0
                and type(item.volume) is int
                and item.volume > 0
            )
            for item in bars
        )
    ):
        raise ValueError("current structure evidence invalid")
    if type(mapping.instrument) is not BharatStockInstrument:
        raise ValueError("invalid current structure instrument")
    provider = (
        "nse-bhavcopy" if source.volume_basis == NSE_VOLUME_BASIS else "bharatstock"
    )
    return _AdmittedObservation(
        mapping.effective_symbol,
        mapping.isin,
        mapping.instrument,
        sessions[-1],
        mapping.mapping_identity_sha256,
        source.source_identity_sha256,
        source.capture_revision_identity_sha256,
        source.schedule_evidence_sha256,
        source.schedule_source,
        source.schedule_source_release,
        source.schedule_identity_sha256,
        provider,
    )


def _observation_provider(observation: object) -> str | None:
    context = _admit_observation(observation)
    return None if context is None else context.provider


def _entry(
    rule_id: str,
    outcome: str,
    reason_code: str,
    explanation: str,
    evidence_references: Mapping[str, object] | None = None,
    derived_measurements: Mapping[str, object] | None = None,
) -> dict[str, object]:
    return {
        "rule_id": rule_id,
        "outcome": outcome,
        "reason_code": reason_code,
        "explanation": explanation,
        "evidence_references": {}
        if evidence_references is None
        else dict(evidence_references),
        "derived_measurements": (
            {} if derived_measurements is None else dict(derived_measurements)
        ),
    }


def _not_evaluated(rule_id: str, prior_rule_id: str) -> dict[str, object]:
    return _entry(
        rule_id,
        "NOT_EVALUATED",
        "EARLIER_REQUIRED_RULE_STOPPED_EVALUATION",
        f"This rule was not evaluated because {prior_rule_id} stopped the bounded safety run.",
        {"stopping_rule_id": prior_rule_id},
    )


def _append_not_evaluated(
    ledger: list[dict[str, object]],
    rule_ids: tuple[str, ...],
    stopping_rule_id: str,
) -> None:
    ledger.extend(_not_evaluated(rule_id, stopping_rule_id) for rule_id in rule_ids)


def _base_evidence(context: _AdmittedObservation) -> dict[str, object]:
    return {
        "mapping_identity_sha256": context.mapping_identity_sha256,
        "market_structure_source_identity_sha256": context.structure_source_identity_sha256,
        "capture_revision_identity_sha256": context.capture_revision_identity_sha256,
        "schedule_evidence_sha256": context.schedule_evidence_sha256,
        "schedule_identity_sha256": context.schedule_identity_sha256,
        "latest_completed_session": context.latest_completed_session.isoformat(),
    }


def _finalize(
    *,
    status: str,
    symbol: str | None,
    observation_identity_sha256: str,
    runtime: str,
    ledger: list[dict[str, object]],
    verified_evidence: dict[str, object] | None,
) -> dict[str, object]:
    result: dict[str, object] = {
        "schema": SCHEMA,
        "status": status,
        "safety_policy": {
            "identifier": SAFETY_POLICY_IDENTIFIER,
            "identity_sha256": _digest(_POLICY),
        },
        "symbol": symbol,
        "observation_identity_sha256": observation_identity_sha256,
        "verified_evidence": verified_evidence,
        "explanation_ledger": ledger,
        "limitations": list(_LIMITATIONS),
        "runtime_code_identity_sha256": runtime,
    }
    result["result_identity_sha256"] = _digest(result)
    if len(_canonical_bytes(result)) > _MAX_RESULT_BYTES:
        raise ValueError("stock eligibility V3 result exceeds output limit")
    return result


def _unknown(
    *,
    symbol: str | None,
    observation_identity_sha256: str,
    runtime: str,
    ledger: list[dict[str, object]],
    verified_evidence: dict[str, object] | None,
    remaining: tuple[str, ...],
    stopping_rule_id: str,
) -> dict[str, object]:
    _append_not_evaluated(ledger, remaining, stopping_rule_id)
    return _finalize(
        status="UNKNOWN",
        symbol=symbol,
        observation_identity_sha256=observation_identity_sha256,
        runtime=runtime,
        ledger=ledger,
        verified_evidence=verified_evidence,
    )


def _ineligible(
    *,
    symbol: str,
    observation_identity_sha256: str,
    runtime: str,
    ledger: list[dict[str, object]],
    verified_evidence: dict[str, object],
    remaining: tuple[str, ...],
    stopping_rule_id: str,
) -> dict[str, object]:
    _append_not_evaluated(ledger, remaining, stopping_rule_id)
    return _finalize(
        status="INELIGIBLE",
        symbol=symbol,
        observation_identity_sha256=observation_identity_sha256,
        runtime=runtime,
        ledger=ledger,
        verified_evidence=verified_evidence,
    )


def _quote_binding(
    quote: object, context: _AdmittedObservation
) -> UpstoxFullQuoteV3 | None:
    if type(quote) is not UpstoxFullQuoteV3:
        return None
    try:
        quote.__post_init__()
    except (TypeError, ValueError):
        return None
    if (
        quote.instrument_key != f"NSE_EQ|{context.isin}"
        or quote.symbol != context.symbol
    ):
        return None
    return quote


def _quote_failure_reason(error: BaseException) -> tuple[str, str]:
    """Keep provider failures distinct without exposing exception details."""
    if isinstance(error, UpstoxFullQuoteCorruptError):
        return (
            "UPSTOX_QUOTE_IDENTITY_OR_SCHEMA_INVALID",
            "Upstox returned a quote, but its identity or response structure did not satisfy the supported quote contract.",
        )
    if isinstance(error, UpstoxFullQuoteAuthenticationError):
        return (
            "UPSTOX_QUOTE_AUTHENTICATION_FAILED",
            "Upstox rejected the configured quote credential, so the safety screen cannot continue.",
        )
    if isinstance(error, UpstoxFullQuoteAuthorizationError):
        return (
            "UPSTOX_QUOTE_AUTHORIZATION_FAILED",
            "The configured Upstox credential is not authorized for the quote request, so the safety screen cannot continue.",
        )
    if isinstance(error, UpstoxFullQuoteRateLimitedError):
        return (
            "UPSTOX_QUOTE_RATE_LIMITED",
            "Upstox rate limited the bounded quote request, so the safety screen cannot continue.",
        )
    if isinstance(error, UpstoxFullQuoteProviderResponseError):
        return (
            "UPSTOX_QUOTE_PROVIDER_RESPONSE_INVALID",
            "Upstox did not return a successful quote response, so the safety screen cannot continue.",
        )
    return (
        "UPSTOX_QUOTE_UNAVAILABLE",
        "A current exact-identity Upstox quote could not be obtained, so the safety screen cannot substitute another source or security.",
    )


def _scheduled_session(
    schedule: ExpectedSessionSchedule, trade_date: date
) -> ScheduleSession | None:
    return next(
        (session for session in schedule.sessions if session.trade_date == trade_date),
        None,
    )


def _resolve_retained_schedule(
    storage_root: Path, context: _AdmittedObservation
) -> ExpectedSessionSchedule | None:
    """Resolve only the exact schedule bound into the retained structure record."""
    root_identity = StorageRootLease.admit_existing_private_identity(storage_root)
    if root_identity is None:
        return None
    admission = StorageRootLease.try_admit_read_existing(storage_root, root_identity)
    lease = admission.lease
    if lease is None:
        return None
    try:
        with lease:
            resolved = ScheduleEvidenceStore(storage_root, lease).resolve(
                context.schedule_evidence_sha256
            )
    except (OSError, StorageRootLeaseError):
        return None
    if (
        resolved.outcome is ScheduleOutcome.FAILED
        or resolved.schedule is None
        or resolved.digest != context.schedule_evidence_sha256
    ):
        return None
    schedule = resolved.schedule
    try:
        matches = (
            schedule_digest(schedule) == context.schedule_evidence_sha256
            and schedule.source == context.schedule_source
            and schedule.source_release == context.schedule_source_release
            and schedule_identity_v2(schedule) == context.schedule_identity_sha256
            and _scheduled_session(schedule, context.latest_completed_session)
            is not None
            and schedule_covers_full_calendar_range(
                schedule, context.latest_completed_session, schedule.covered_to
            )
        )
    except ValueError:
        return None
    return schedule if matches else None


def _is_market_session_open(
    schedule: ExpectedSessionSchedule, instant: datetime
) -> tuple[bool, ScheduleSession | None]:
    for session in schedule.sessions:
        if session.open_at <= instant < session.close_at:
            return True, session
    return False, None


def _quote_session_alignment(
    quote: UpstoxFullQuoteV3,
    latest_session: date,
    retained_session: ScheduleSession,
    is_open: bool,
    open_session: ScheduleSession | None,
    details: dict[str, object],
) -> tuple[bool, str]:
    quote_session = quote.quote_timestamp.astimezone(_IST).date()
    if is_open and open_session is not None:
        details["market_state"] = "OPEN"
        if quote_session != open_session.trade_date:
            return False, "QUOTE_SESSION_DOES_NOT_MATCH_CURRENT_OPEN_SESSION"
        details["quote_session_alignment"] = "NEXT_SCHEDULED_OPEN_SESSION"
        return True, ""
    details["market_state"] = "CLOSED"
    if quote_session == latest_session:
        if (
            quote_session == latest_session
            and quote.retrieved_at < retained_session.close_at
            and not is_open
        ):
            return False, "QUOTE_RETRIEVED_BEFORE_RETAINED_SESSION_CLOSED"
        details["quote_session_alignment"] = "RETAINED_COMPLETED_SESSION"
    else:
        details["quote_session_alignment"] = "CLOSED_MARKET_SNAPSHOT"
    return True, ""


def _quote_integrity(
    quote: UpstoxFullQuoteV3,
    latest_session: date,
    schedule: ExpectedSessionSchedule,
) -> tuple[bool, str, dict[str, object]]:
    age = quote.retrieved_at - quote.quote_timestamp
    quote_session = quote.quote_timestamp.astimezone(_IST).date()
    is_open, open_session = _is_market_session_open(schedule, quote.retrieved_at)
    retained_session = _scheduled_session(schedule, latest_session)
    retrieval_fresh = -_QUOTE_MAX_FUTURE_SKEW <= age <= _QUOTE_MAX_AGE
    close_aligned = False
    close_age: timedelta | None = None
    if (
        retained_session is not None
        and not is_open
        and quote_session == latest_session
        and quote.retrieved_at >= retained_session.close_at
    ):
        close_age = quote.quote_timestamp - retained_session.close_at
        close_aligned = (
            -_QUOTE_MAX_AGE <= close_age <= _QUOTE_MAX_AGE
            and quote.quote_timestamp <= quote.retrieved_at + _QUOTE_MAX_FUTURE_SKEW
            and quote.retrieved_at - retained_session.close_at
            <= _AFTER_CLOSE_MAX_RETRIEVAL
        )
    details: dict[str, object] = {
        "quote_timestamp": _instant(quote.quote_timestamp),
        "quote_retrieved_at": _instant(quote.retrieved_at),
        "quote_session": quote_session.isoformat(),
        "required_completed_session": latest_session.isoformat(),
        "quote_age_seconds": int(age.total_seconds()),
        "market_state": "OPEN" if is_open else "CLOSED",
        "quote_freshness_policy": (
            "RETRIEVAL_FRESH" if retrieval_fresh else "OFFICIAL_CLOSE_ALIGNED"
        ),
    }
    if close_age is not None:
        details["quote_close_age_seconds"] = int(close_age.total_seconds())
    if not retrieval_fresh and not close_aligned:
        return False, "QUOTE_TIMESTAMP_OUTSIDE_FRESHNESS_WINDOW", details
    if retained_session is None:
        return False, "RETAINED_SCHEDULE_MISSING_COMPLETED_SESSION", details
    if quote_session < latest_session:
        return False, "QUOTE_SESSION_PRECEDES_RETAINED_SESSION", details
    if not schedule_covers_full_calendar_range(schedule, latest_session, quote_session):
        return False, "RETAINED_SCHEDULE_DOES_NOT_COVER_QUOTE_SESSION", details
    aligned, alignment_code = _quote_session_alignment(
        quote, latest_session, retained_session, is_open, open_session, details
    )
    if not aligned:
        return False, alignment_code, details
    if not quote.lower_circuit_limit < quote.last_price < quote.upper_circuit_limit:
        return False, "QUOTE_PRICE_OUTSIDE_CIRCUIT_BOUNDS", details
    return True, "CURRENT_QUOTE_IS_FRESH_AND_INTERNALLY_COHERENT", details


def _decimal_exponent(value: Decimal) -> int:
    exponent = value.as_tuple().exponent
    if type(exponent) is not int:
        raise ValueError("invalid finite decimal")
    return exponent


def _decimal_precision(*values: Decimal, extra_digits: int = 0) -> int:
    """Return enough significant digits for exact bounded Decimal arithmetic."""
    return max(
        28,
        sum(len(value.as_tuple().digits) for value in values) + extra_digits,
        max(value.adjusted() for value in values)
        - min(_decimal_exponent(value) for value in values)
        + 1
        + extra_digits,
    )


def _decimal_product(left: Decimal, right: Decimal) -> Decimal:
    with localcontext() as context:
        context.prec = _decimal_precision(left, right)
        return left * right


def _decimal_sum(left: Decimal, right: Decimal) -> Decimal:
    with localcontext() as context:
        context.prec = _decimal_precision(left, right)
        return left + right


def _decimal_difference(left: Decimal, right: Decimal) -> Decimal:
    with localcontext() as context:
        context.prec = _decimal_precision(left, right)
        return left - right


def _decimal_ratio(numerator: Decimal, denominator: Decimal) -> Decimal:
    with localcontext() as context:
        context.prec = _decimal_precision(numerator, denominator, extra_digits=16)
        return numerator / denominator


def _scaled_decimal_at_most(
    left: Decimal, left_factor: int, right: Decimal, right_factor: int
) -> bool:
    """Compare exact decimal products without using a rounded quotient."""
    return _decimal_product(left, Decimal(left_factor)) <= _decimal_product(
        right, Decimal(right_factor)
    )


def _price_and_circuit_measurements(
    quote: UpstoxFullQuoteV3,
) -> dict[str, object]:
    lower_distance = _decimal_ratio(
        _decimal_difference(quote.last_price, quote.lower_circuit_limit),
        quote.last_price,
    )
    upper_distance = _decimal_ratio(
        _decimal_difference(quote.upper_circuit_limit, quote.last_price),
        quote.last_price,
    )
    return {
        "last_price_inr": _decimal_text(quote.last_price),
        "minimum_price_inr": _decimal_text(_MIN_PRICE),
        "lower_circuit_distance": _decimal_text(lower_distance),
        "upper_circuit_distance": _decimal_text(upper_distance),
        "minimum_circuit_distance": _decimal_text(_MIN_CIRCUIT_DISTANCE),
        "lower_circuit_distance_meets_minimum": _scaled_decimal_at_most(
            quote.lower_circuit_limit, 100, quote.last_price, 98
        ),
        "upper_circuit_distance_meets_minimum": _scaled_decimal_at_most(
            quote.last_price, 102, quote.upper_circuit_limit, 100
        ),
    }


def _price_and_circuit_passes(quote: UpstoxFullQuoteV3) -> bool:
    return (
        quote.last_price >= _MIN_PRICE
        and _scaled_decimal_at_most(
            quote.lower_circuit_limit, 100, quote.last_price, 98
        )
        and _scaled_decimal_at_most(
            quote.last_price, 102, quote.upper_circuit_limit, 100
        )
    )


def _price_and_circuit_failure(quote: UpstoxFullQuoteV3) -> tuple[str, str]:
    if quote.last_price < _MIN_PRICE:
        return (
            "LAST_PRICE_BELOW_MINIMUM_SAFETY_FLOOR",
            "The observed last price is below the fixed INR 20 research-safety floor.",
        )
    if not _scaled_decimal_at_most(
        quote.lower_circuit_limit, 100, quote.last_price, 98
    ):
        return (
            "LOWER_CIRCUIT_DISTANCE_BELOW_SAFETY_POLICY",
            "The observed lower circuit is closer than the fixed 2% research-safety distance.",
        )
    return (
        "UPPER_CIRCUIT_DISTANCE_BELOW_SAFETY_POLICY",
        "The observed upper circuit is closer than the fixed 2% research-safety distance.",
    )


def _book_measurements(quote: UpstoxFullQuoteV3) -> dict[str, object] | None:
    if quote.best_bid <= 0 or quote.best_ask <= 0 or quote.best_bid >= quote.best_ask:
        return None
    midpoint = _decimal_ratio(_decimal_sum(quote.best_bid, quote.best_ask), Decimal(2))
    if midpoint <= 0:
        return None
    relative_spread = _decimal_ratio(
        _decimal_difference(quote.best_ask, quote.best_bid), midpoint
    )
    return {
        "best_bid_inr": _decimal_text(quote.best_bid),
        "best_ask_inr": _decimal_text(quote.best_ask),
        "relative_spread": _decimal_text(relative_spread),
        "maximum_relative_spread": _decimal_text(_MAX_RELATIVE_SPREAD),
        "relative_spread_meets_maximum": _scaled_decimal_at_most(
            quote.best_ask, 99, quote.best_bid, 101
        ),
        "total_buy_quantity": quote.total_buy_quantity,
        "total_sell_quantity": quote.total_sell_quantity,
    }


def _book_passes(quote: UpstoxFullQuoteV3, measurements: dict[str, object]) -> bool:
    del measurements
    return (
        quote.total_buy_quantity > 0
        and quote.total_sell_quantity > 0
        and _scaled_decimal_at_most(quote.best_ask, 99, quote.best_bid, 101)
    )


def _book_failure(quote: UpstoxFullQuoteV3) -> tuple[str, str]:
    if quote.total_buy_quantity <= 0:
        return (
            "CURRENT_BOOK_BUY_QUANTITY_NOT_POSITIVE",
            "The observed current book has no positive aggregate buy quantity.",
        )
    if quote.total_sell_quantity <= 0:
        return (
            "CURRENT_BOOK_SELL_QUANTITY_NOT_POSITIVE",
            "The observed current book has no positive aggregate sell quantity.",
        )
    return (
        "CURRENT_BOOK_RELATIVE_SPREAD_EXCEEDS_SAFETY_POLICY",
        "The observed best-bid/best-ask relative spread exceeds the fixed 2% research-safety limit.",
    )


def _history_label(provider: str) -> str:
    return "official NSE bhavcopy" if provider == "nse-bhavcopy" else "BharatStock"


def _history_code(provider: str, suffix: str) -> str:
    prefix = "NSE_BHAVCOPY" if provider == "nse-bhavcopy" else "BHARATSTOCK"
    return f"{prefix}_HISTORY_{suffix}"


def _history_valid(
    value: object, context: _AdmittedObservation
) -> BharatStockHistory | None:
    if type(value) is not BharatStockHistory:
        return None
    try:
        value.__post_init__()
        for row in value.rows:
            row.__post_init__()
    except (TypeError, ValueError):
        return None
    if (
        value.instrument != context.instrument
        or not 2 <= value.request_count <= 512
        or len(value.response_sha256s) != value.request_count
        or value.rows[-1].session != context.latest_completed_session
        or any(row.session > context.latest_completed_session for row in value.rows)
    ):
        return None
    return value


def _turnover_values(history: BharatStockHistory) -> tuple[Decimal, ...]:
    values = tuple(
        _decimal_product(row.close, Decimal(row.volume))
        for row in history.rows[-_TURNOVER_WINDOW:]
    )
    if len(values) != _TURNOVER_WINDOW:
        raise ValueError("insufficient turnover rows")
    return values


def _history_measurements(
    history: BharatStockHistory,
) -> tuple[dict[str, object], bool]:
    ordered = tuple(sorted(_turnover_values(history)))
    median_numerator = _decimal_sum(ordered[9], ordered[10])
    median = _decimal_ratio(median_numerator, Decimal(2))
    meets_minimum = median_numerator >= _decimal_product(
        _MIN_MEDIAN_TURNOVER, Decimal(2)
    )
    return (
        {
            "history_session_count": len(history.rows),
            "turnover_window_sessions": _TURNOVER_WINDOW,
            "median_turnover_inr": _decimal_text(median),
            "minimum_median_turnover_inr": _decimal_text(_MIN_MEDIAN_TURNOVER),
            "median_turnover_meets_minimum": meets_minimum,
        },
        meets_minimum,
    )


def _actions_valid(
    value: object, context: _AdmittedObservation
) -> CorporateActionSnapshotV1 | None:
    if type(value) is not CorporateActionSnapshotV1:
        return None
    try:
        value.__post_init__()
    except (TypeError, ValueError):
        return None
    if value.isin != context.isin:
        return None
    return value


def _blackout_event(
    actions: CorporateActionSnapshotV1, latest_session: date
) -> dict[str, object] | None:
    earliest = latest_session - timedelta(days=_ACTION_BLACKOUT_DAYS)
    latest = latest_session + timedelta(days=_ACTION_BLACKOUT_DAYS)
    candidates = tuple(
        event for event in actions.events if earliest <= event.effective_date <= latest
    )
    if not candidates:
        return None
    event = candidates[0]
    return {
        "event_identity_sha256": event.event_digest_sha256,
        "kind": event.kind.value,
        "effective_date": event.effective_date.isoformat(),
    }


def _evaluate_stock_eligibility_from_admitted_record_v3(  # noqa: C901 - explicit bounded provider safety precedence
    observation: object,
    observation_identity_sha256: str,
    *,
    storage_root: object,
    providers: _V3Providers,
    clock: Callable[[], datetime],
) -> dict[str, object]:
    """Evaluate one typed observation using the frozen V3 provider policy.

    This private seam exists solely for deterministic adapter tests.  Public callers
    can supply only an absolute storage root and an immutable observation handle.
    """
    if (
        type(observation_identity_sha256) is not str
        or _DIGEST.fullmatch(observation_identity_sha256) is None
        or not isinstance(storage_root, Path)
        or not storage_root.is_absolute()
        or not callable(clock)
    ):
        raise ValueError("invalid admitted observation")
    runtime = _runtime_identity()
    context = _admit_observation(observation)
    symbol = getattr(observation, "symbol", None)
    if type(symbol) is not str:
        raise ValueError("invalid admitted observation")
    rule_ids = (
        "CURRENT_UPSTOX_QUOTE_BINDING",
        "CURRENT_QUOTE_FRESHNESS_AND_INTEGRITY",
        "LOW_PRICE_AND_CIRCUIT_DISTANCE",
        "CURRENT_BOOK_LIQUIDITY",
        "PROVIDER_OBSERVABLE_HISTORY",
        "ROLLING_CASH_TURNOVER",
        "SUPPORTED_CORPORATE_ACTION_BLACKOUT",
    )
    ledger: list[dict[str, object]] = []
    if context is None:
        ledger.append(
            _entry(
                "CANONICAL_NSE_EQUITY_IDENTITY",
                "UNKNOWN",
                "CURRENT_STRUCTURE_EVIDENCE_UNAVAILABLE",
                "The retained observation did not provide an admitted one-member NSE equity current-structure record.",
            )
        )
        return _unknown(
            symbol=symbol,
            observation_identity_sha256=observation_identity_sha256,
            runtime=runtime,
            ledger=ledger,
            verified_evidence=None,
            remaining=rule_ids,
            stopping_rule_id="CANONICAL_NSE_EQUITY_IDENTITY",
        )
    schedule = _resolve_retained_schedule(storage_root, context)
    if schedule is None:
        ledger.append(
            _entry(
                "CANONICAL_NSE_EQUITY_IDENTITY",
                "UNKNOWN",
                "CURRENT_STRUCTURE_SCHEDULE_EVIDENCE_UNAVAILABLE",
                "The retained current-structure record no longer has the exact official schedule needed to align a live quote safely.",
            )
        )
        return _unknown(
            symbol=context.symbol,
            observation_identity_sha256=observation_identity_sha256,
            runtime=runtime,
            ledger=ledger,
            verified_evidence=None,
            remaining=rule_ids,
            stopping_rule_id="CANONICAL_NSE_EQUITY_IDENTITY",
        )
    evidence = _base_evidence(context)
    ledger.append(
        _entry(
            "CANONICAL_NSE_EQUITY_IDENTITY",
            "PASS",
            "RETAINED_NSE_EQUITY_IDENTITY_BOUND",
            "The retained current-structure observation binds one NSE equity symbol and ISIN through its admitted mapping and structure source.",
            {
                "mapping_identity_sha256": context.mapping_identity_sha256,
                "market_structure_source_identity_sha256": (
                    context.structure_source_identity_sha256
                ),
            },
            {"latest_completed_session": context.latest_completed_session.isoformat()},
        )
    )
    try:
        quote_value = providers.get_quote(context.isin, context.symbol)
    except BaseException as error:  # noqa: BLE001 - closed provider/interruption boundary
        reason_code, explanation = _quote_failure_reason(error)
        ledger.append(
            _entry(
                "CURRENT_UPSTOX_QUOTE_BINDING",
                "UNKNOWN",
                reason_code,
                explanation,
            )
        )
        return _unknown(
            symbol=context.symbol,
            observation_identity_sha256=observation_identity_sha256,
            runtime=runtime,
            ledger=ledger,
            verified_evidence=evidence,
            remaining=rule_ids[1:],
            stopping_rule_id="CURRENT_UPSTOX_QUOTE_BINDING",
        )
    quote = _quote_binding(quote_value, context)
    if quote is None:
        ledger.append(
            _entry(
                "CURRENT_UPSTOX_QUOTE_BINDING",
                "UNKNOWN",
                "UPSTOX_QUOTE_IDENTITY_OR_SCHEMA_INVALID",
                "The quote response did not bind exactly to the retained NSE equity identity, so it cannot be used for this observation.",
            )
        )
        return _unknown(
            symbol=context.symbol,
            observation_identity_sha256=observation_identity_sha256,
            runtime=runtime,
            ledger=ledger,
            verified_evidence=evidence,
            remaining=rule_ids[1:],
            stopping_rule_id="CURRENT_UPSTOX_QUOTE_BINDING",
        )
    evidence.update(
        quote_identity_sha256=quote.quote_identity_sha256,
        quote_response_sha256=quote.response_sha256,
        quote_timestamp=_instant(quote.quote_timestamp),
        quote_retrieved_at=_instant(quote.retrieved_at),
        current_quote_price_inr=_decimal_text(quote.last_price),
    )
    ledger.append(
        _entry(
            "CURRENT_UPSTOX_QUOTE_BINDING",
            "PASS",
            "UPSTOX_QUOTE_EXACTLY_BINDS_RETAINED_IDENTITY",
            "The Upstox quote instrument key and symbol exactly match the retained NSE equity ISIN and effective symbol.",
            {"quote_identity_sha256": quote.quote_identity_sha256},
        )
    )
    integrity_ok, integrity_code, integrity_measurements = _quote_integrity(
        quote, context.latest_completed_session, schedule
    )
    if not integrity_ok:
        ledger.append(
            _entry(
                "CURRENT_QUOTE_FRESHNESS_AND_INTEGRITY",
                "UNKNOWN",
                integrity_code,
                "The current quote was not sufficiently fresh, session-aligned and internally coherent for a source-bound safety decision.",
                {"quote_identity_sha256": quote.quote_identity_sha256},
                integrity_measurements,
            )
        )
        return _unknown(
            symbol=context.symbol,
            observation_identity_sha256=observation_identity_sha256,
            runtime=runtime,
            ledger=ledger,
            verified_evidence=evidence,
            remaining=rule_ids[2:],
            stopping_rule_id="CURRENT_QUOTE_FRESHNESS_AND_INTEGRITY",
        )
    ledger.append(
        _entry(
            "CURRENT_QUOTE_FRESHNESS_AND_INTEGRITY",
            "PASS",
            integrity_code,
            "The quote timestamp is fresh relative to provider retrieval, aligns to the retained completed session or its immediate open scheduled successor, and has coherent circuit bounds.",
            {"quote_identity_sha256": quote.quote_identity_sha256},
            integrity_measurements,
        )
    )
    price_measurements = _price_and_circuit_measurements(quote)
    if not _price_and_circuit_passes(quote):
        price_reason, price_explanation = _price_and_circuit_failure(quote)
        ledger.append(
            _entry(
                "LOW_PRICE_AND_CIRCUIT_DISTANCE",
                "FAIL",
                price_reason,
                price_explanation,
                {"quote_identity_sha256": quote.quote_identity_sha256},
                price_measurements,
            )
        )
        return _ineligible(
            symbol=context.symbol,
            observation_identity_sha256=observation_identity_sha256,
            runtime=runtime,
            ledger=ledger,
            verified_evidence=evidence,
            remaining=rule_ids[3:],
            stopping_rule_id="LOW_PRICE_AND_CIRCUIT_DISTANCE",
        )
    ledger.append(
        _entry(
            "LOW_PRICE_AND_CIRCUIT_DISTANCE",
            "PASS",
            "PRICE_AND_CIRCUIT_DISTANCE_MEET_SAFETY_POLICY",
            "The observed quote meets the fixed price floor and remains at least the required distance from both circuit limits.",
            {"quote_identity_sha256": quote.quote_identity_sha256},
            price_measurements,
        )
    )
    is_open, _ = _is_market_session_open(schedule, quote.retrieved_at)
    book_measurements = _book_measurements(quote)
    has_valid_book = (
        book_measurements is not None
        and quote.total_buy_quantity > 0
        and quote.total_sell_quantity > 0
    )
    if not is_open and not has_valid_book:
        closed_book = {
            "market_state": "CLOSED",
            "best_bid_inr": _decimal_text(quote.best_bid),
            "best_ask_inr": _decimal_text(quote.best_ask),
            "total_buy_quantity": quote.total_buy_quantity,
            "total_sell_quantity": quote.total_sell_quantity,
            "last_price_inr": _decimal_text(quote.last_price),
        }
        ledger.append(
            _entry(
                "CURRENT_BOOK_LIQUIDITY",
                "PASS",
                "CURRENT_BOOK_CLOSED_MARKET_ALIGNED",
                "The market is currently closed; order book liquidity is evaluated from the closing snapshot.",
                {"quote_identity_sha256": quote.quote_identity_sha256},
                closed_book,
            )
        )
    else:
        if book_measurements is None:
            ledger.append(
                _entry(
                    "CURRENT_BOOK_LIQUIDITY",
                    "UNKNOWN",
                    "CURRENT_BOOK_IS_INTERNALLY_INCOHERENT",
                    "The quote did not contain a coherent positive best bid and ask pair, so a liquidity screen cannot be calculated safely.",
                    {"quote_identity_sha256": quote.quote_identity_sha256},
                )
            )
            return _unknown(
                symbol=context.symbol,
                observation_identity_sha256=observation_identity_sha256,
                runtime=runtime,
                ledger=ledger,
                verified_evidence=evidence,
                remaining=rule_ids[4:],
                stopping_rule_id="CURRENT_BOOK_LIQUIDITY",
            )
        if not _book_passes(quote, book_measurements):
            book_reason, book_explanation = _book_failure(quote)
            ledger.append(
                _entry(
                    "CURRENT_BOOK_LIQUIDITY",
                    "FAIL",
                    book_reason,
                    book_explanation,
                    {"quote_identity_sha256": quote.quote_identity_sha256},
                    book_measurements,
                )
            )
            return _ineligible(
                symbol=context.symbol,
                observation_identity_sha256=observation_identity_sha256,
                runtime=runtime,
                ledger=ledger,
                verified_evidence=evidence,
                remaining=rule_ids[4:],
                stopping_rule_id="CURRENT_BOOK_LIQUIDITY",
            )
        ledger.append(
            _entry(
                "CURRENT_BOOK_LIQUIDITY",
                "PASS",
                "CURRENT_BOOK_MEETS_SAFETY_POLICY",
                "The observed best bid and ask are ordered, both book sides have positive total quantity and the relative spread meets the fixed limit.",
                {"quote_identity_sha256": quote.quote_identity_sha256},
                book_measurements,
            )
        )
    try:
        history_value = providers.get_history(
            context.instrument, context.latest_completed_session
        )
    except BaseException:  # noqa: BLE001 - closed provider and interruption boundary
        ledger.append(
            _entry(
                "PROVIDER_OBSERVABLE_HISTORY",
                "UNKNOWN",
                _history_code(context.provider, "UNAVAILABLE"),
                f"The bounded {_history_label(context.provider)} completed-history request was unavailable, so no substitute history is used.",
            )
        )
        return _unknown(
            symbol=context.symbol,
            observation_identity_sha256=observation_identity_sha256,
            runtime=runtime,
            ledger=ledger,
            verified_evidence=evidence,
            remaining=rule_ids[5:],
            stopping_rule_id="PROVIDER_OBSERVABLE_HISTORY",
        )
    history = _history_valid(history_value, context)
    if history is None or len(history.rows) < _MIN_HISTORY_SESSIONS:
        ledger.append(
            _entry(
                "PROVIDER_OBSERVABLE_HISTORY",
                "UNKNOWN",
                _history_code(context.provider, "INSUFFICIENT_OR_MISALIGNED"),
                f"The {_history_label(context.provider)} history did not supply at least 252 valid completed sessions ending at the retained decision session.",
                None,
                {
                    "minimum_history_sessions": _MIN_HISTORY_SESSIONS,
                    "observed_history_sessions": (
                        None if history is None else len(history.rows)
                    ),
                },
            )
        )
        return _unknown(
            symbol=context.symbol,
            observation_identity_sha256=observation_identity_sha256,
            runtime=runtime,
            ledger=ledger,
            verified_evidence=evidence,
            remaining=rule_ids[5:],
            stopping_rule_id="PROVIDER_OBSERVABLE_HISTORY",
        )
    history_references = {
        "history_response_sha256s": list(history.response_sha256s),
        "history_retrieved_at": _instant(history.retrieved_at),
    }
    evidence.update(history_references)
    evidence["history_session_count"] = len(history.rows)
    ledger.append(
        _entry(
            "PROVIDER_OBSERVABLE_HISTORY",
            "PASS",
            _history_code(context.provider, "COVERS_RETAINED_SESSION"),
            f"The bounded {_history_label(context.provider)} history is identity-bound, ordered and ends at the retained completed decision session with the required number of rows.",
            history_references,
            {
                "history_session_count": len(history.rows),
                "minimum_history_sessions": _MIN_HISTORY_SESSIONS,
            },
        )
    )
    turnover_measurements, turnover_meets_minimum = _history_measurements(history)
    evidence["median_turnover_inr"] = turnover_measurements["median_turnover_inr"]
    if not turnover_meets_minimum:
        ledger.append(
            _entry(
                "ROLLING_CASH_TURNOVER",
                "FAIL",
                "ROLLING_CASH_TURNOVER_BELOW_SAFETY_POLICY",
                "The median source-reported close-times-volume value across the newest 20 completed sessions is below the fixed research-liquidity threshold.",
                history_references,
                turnover_measurements,
            )
        )
        return _ineligible(
            symbol=context.symbol,
            observation_identity_sha256=observation_identity_sha256,
            runtime=runtime,
            ledger=ledger,
            verified_evidence=evidence,
            remaining=rule_ids[6:],
            stopping_rule_id="ROLLING_CASH_TURNOVER",
        )
    ledger.append(
        _entry(
            "ROLLING_CASH_TURNOVER",
            "PASS",
            "ROLLING_CASH_TURNOVER_MEETS_SAFETY_POLICY",
            "The median source-reported close-times-volume value across the newest 20 completed sessions meets the fixed research-liquidity threshold.",
            history_references,
            turnover_measurements,
        )
    )
    try:
        actions_value = providers.get_corporate_actions(context.isin)
    except BaseException:  # noqa: BLE001 - closed provider and interruption boundary
        ledger.append(
            _entry(
                "SUPPORTED_CORPORATE_ACTION_BLACKOUT",
                "UNKNOWN",
                "UPSTOX_CORPORATE_ACTIONS_UNAVAILABLE",
                "The strict Upstox corporate-action request was unavailable, so the supported event-risk screen cannot be cleared.",
            )
        )
        return _unknown(
            symbol=context.symbol,
            observation_identity_sha256=observation_identity_sha256,
            runtime=runtime,
            ledger=ledger,
            verified_evidence=evidence,
            remaining=(),
            stopping_rule_id="SUPPORTED_CORPORATE_ACTION_BLACKOUT",
        )
    actions = _actions_valid(actions_value, context)
    if actions is None:
        ledger.append(
            _entry(
                "SUPPORTED_CORPORATE_ACTION_BLACKOUT",
                "UNKNOWN",
                "UPSTOX_CORPORATE_ACTIONS_INVALID_OR_STALE",
                "The corporate-action response was not an exact, current snapshot for the retained ISIN, so the supported blackout screen cannot be cleared.",
            )
        )
        return _unknown(
            symbol=context.symbol,
            observation_identity_sha256=observation_identity_sha256,
            runtime=runtime,
            ledger=ledger,
            verified_evidence=evidence,
            remaining=(),
            stopping_rule_id="SUPPORTED_CORPORATE_ACTION_BLACKOUT",
        )
    actions_identity = hashlib.sha256(actions.canonical_json_bytes()).hexdigest()
    actions_references = {
        "corporate_actions_snapshot_identity_sha256": actions_identity,
        "corporate_actions_retrieved_at": _instant(actions.retrieved_at),
    }
    evidence.update(actions_references)
    blackout = _blackout_event(actions, context.latest_completed_session)
    if blackout is not None:
        ledger.append(
            _entry(
                "SUPPORTED_CORPORATE_ACTION_BLACKOUT",
                "FAIL",
                "SUPPORTED_CORPORATE_ACTION_IN_BLACKOUT_WINDOW",
                "A provider-supported corporate action has an effective date within the fixed seven-calendar-day blackout window around the retained session.",
                actions_references,
                {
                    "blackout_window_days": _ACTION_BLACKOUT_DAYS,
                    "retained_completed_session": context.latest_completed_session.isoformat(),
                    "blackout_event": blackout,
                },
            )
        )
        return _ineligible(
            symbol=context.symbol,
            observation_identity_sha256=observation_identity_sha256,
            runtime=runtime,
            ledger=ledger,
            verified_evidence=evidence,
            remaining=(),
            stopping_rule_id="SUPPORTED_CORPORATE_ACTION_BLACKOUT",
        )
    ledger.append(
        _entry(
            "SUPPORTED_CORPORATE_ACTION_BLACKOUT",
            "PASS",
            "NO_SUPPORTED_CORPORATE_ACTION_IN_BLACKOUT_WINDOW",
            "No provider-supported dividend, bonus, split or rights event was observed within the fixed blackout window around the retained session.",
            actions_references,
            {
                "blackout_window_days": _ACTION_BLACKOUT_DAYS,
                "retained_completed_session": context.latest_completed_session.isoformat(),
            },
        )
    )
    return _finalize(
        status="ELIGIBLE",
        symbol=context.symbol,
        observation_identity_sha256=observation_identity_sha256,
        runtime=runtime,
        ledger=ledger,
        verified_evidence=evidence,
    )


def _live_providers(
    *, clock: Callable[[], datetime], storage_root: Path, provider: str
) -> _V3Providers:
    """Build the live provider stack without changing the BharatStock test seam."""
    if provider == "bharatstock":
        return _LiveProviders(clock=clock)
    if provider == "nse-bhavcopy":
        return _LiveProviders(clock=clock, storage_root=storage_root, provider=provider)
    raise ValueError("unsupported provider")


def evaluate_stock_eligibility_from_record_v3(
    storage_root: Path,
    observation: str,
    *,
    provider: str = "bharatstock",
    providers: _V3Providers | None = None,
) -> dict[str, object]:
    """Read one retained record and run the bounded automatic V3 safety screen."""
    root, handle = _valid_request(storage_root, observation)
    retained = read_stock_observation_v1(root, handle)
    actual_provider = _observation_provider(retained)
    if actual_provider is not None and actual_provider != provider:
        raise ValueError("observation provider does not match the requested provider")
    return _evaluate_stock_eligibility_from_admitted_record_v3(
        retained,
        handle,
        storage_root=root,
        providers=(
            _live_providers(clock=_utc_now, storage_root=root, provider=provider)
            if providers is None
            else providers
        ),
        clock=_utc_now,
    )


__all__ = [
    "SAFETY_POLICY_IDENTIFIER",
    "SCHEMA",
    "evaluate_stock_eligibility_from_record_v3",
]
