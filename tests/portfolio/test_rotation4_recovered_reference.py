from __future__ import annotations

import contextlib
import copy
import json
import sys
import types
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "research" / "rotation_challenger"))

import rotation4_readiness as readiness  # noqa: E402

IST = ZoneInfo("Asia/Kolkata")
DAY = "2026-12-18"
RECOVERED_END = "2026-12-14"
RECOVERED_WARNING = f"REFERENCE_HISTORY_RECOVERED_ADMITTED:{RECOVERED_END}"
UNAVAILABLE_WARNING = "REFERENCE_HISTORY_RECOVERED_UNAVAILABLE"
DIGESTS = {"0": "a" * 64, "25": "b" * 64}
RETURN_SESSIONS = tuple(
    (date(2026, 12, 14) - timedelta(days=251 - index)).isoformat()
    for index in range(252)
)
RETURN_VALUES = (0.01,) * 252
_ORIGINAL_JSON_LOADS = json.loads


def _valid_isin(index: int) -> str:
    for check in "0123456789":
        code = f"INE{index:04X}A010{check}"
        if readiness.valid_isin(code):
            return code
    raise AssertionError("no valid test ISIN")


ISIN = _valid_isin(1)
SECURITY = readiness.Security(symbol="SYN1", isin=ISIN, industry="SyntheticIT")


def _root(tmp_path: Path) -> Path:
    root = tmp_path / "private-root"
    root.mkdir(mode=0o700)
    root.chmod(0o700)
    return root


def _recovery_document() -> dict[str, object]:
    return {
        "schema": "rotation4-reference-recovery@v1",
        "source_manifest_sha256": "c" * 64,
        "end_session": RECOVERED_END,
        "profiles": {
            "0": {
                "extra_bps": 0,
                "modeled_cost_bps": 25,
                "return_sessions": list(RETURN_SESSIONS),
                "returns": list(RETURN_VALUES),
                "recovered_digest": DIGESTS["0"],
            },
            "25": {
                "extra_bps": 25,
                "modeled_cost_bps": 50,
                "return_sessions": list(RETURN_SESSIONS),
                "returns": list(RETURN_VALUES),
                "recovered_digest": DIGESTS["25"],
            },
        },
        "research_only": True,
        "live_readiness_admitted": False,
    }


def _move_end(document: dict[str, object], new_end: str) -> None:
    document["end_session"] = new_end
    profiles = document["profiles"]
    assert isinstance(profiles, dict)
    for profile in profiles.values():
        assert isinstance(profile, dict)
        sessions = profile["return_sessions"]
        assert isinstance(sessions, list)
        sessions[-1] = new_end


def _malformed_document(case: str) -> object:  # noqa: C901
    document = _recovery_document()
    profiles = document["profiles"]
    assert isinstance(profiles, dict)
    if case == "non-dict":
        return ["not", "a", "dict"]
    if case == "wrong-schema":
        document["schema"] = "wrong-schema"
    elif case == "missing-profile":
        del profiles["25"]
    elif case == "extra-profile":
        profiles["50"] = copy.deepcopy(profiles["0"])
    elif case == "profile-not-mapping":
        profiles["0"] = ["not", "mapping"]
    elif case == "bad-extra-bps":
        profiles["0"]["extra_bps"] = 1
    elif case == "bool-extra-bps":
        profiles["0"]["extra_bps"] = False
    elif case == "float-extra-bps":
        profiles["0"]["extra_bps"] = 0.0
    elif case == "session-count":
        profiles["0"]["return_sessions"].pop(0)
    elif case == "session-noncanonical":
        sessions = profiles["0"]["return_sessions"]
        sessions[0] = sessions[0].replace("-", "")
    elif case == "session-non-increasing":
        sessions = profiles["0"]["return_sessions"]
        sessions[10] = sessions[9]
    elif case == "profile-end-mismatch":
        profiles["25"]["return_sessions"][-1] = "2026-12-15"
    elif case == "end-date-mismatch":
        document["end_session"] = "2026-12-15"
    elif case == "future-end":
        _move_end(document, "2026-12-19")
    elif case == "noncanonical-end":
        document["end_session"] = "20261214"
    elif case == "returns-count":
        profiles["0"]["returns"].pop(0)
    elif case == "returns-non-sequence":
        profiles["0"]["returns"] = None
    elif case == "returns-nan":
        profiles["0"]["returns"][5] = float("nan")
    elif case == "returns-inf":
        profiles["0"]["returns"][5] = float("inf")
    elif case == "returns-minus-inf":
        profiles["0"]["returns"][5] = float("-inf")
    elif case == "returns-eq-minus-one":
        profiles["0"]["returns"][5] = -1.0
    elif case == "returns-lt-minus-one":
        profiles["0"]["returns"][5] = -1.01
    elif case == "returns-bool":
        profiles["0"]["returns"][5] = True
    elif case == "returns-string":
        profiles["0"]["returns"][5] = "0.01"
    elif case == "digest-uppercase":
        profiles["0"]["recovered_digest"] = "A" * 64
    elif case == "digest-length":
        profiles["0"]["recovered_digest"] = "a" * 63
    elif case == "digest-nonhex":
        profiles["0"]["recovered_digest"] = "g" * 64
    elif case == "missing-digest":
        del profiles["0"]["recovered_digest"]
    elif case == "partial-second-invalid":
        profiles["25"]["extra_bps"] = 0
    elif case == "partial-first-missing":
        del profiles["0"]
    else:
        raise AssertionError(case)
    return document


def _patch_recovery(monkeypatch: pytest.MonkeyPatch, function: object) -> None:
    module = types.ModuleType("rotation4_reference_recovery")
    module.recover_reference_history = function  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "rotation4_reference_recovery", module)


def _recovered_history(
    *,
    extra_bps: int = 0,
    digest: str | None = None,
    account_receipt: str | None = None,
    provenance: str = "RECOVERED_HISTORICAL",
    sessions: tuple[str, ...] = RETURN_SESSIONS,
    returns: tuple[float, ...] = RETURN_VALUES,
) -> readiness.ReferenceHistory:
    return readiness.ReferenceHistory(
        extra_bps=extra_bps,
        sessions=sessions,
        returns=returns,
        account_receipt=account_receipt
        if account_receipt is not None
        else f"recovered:{DIGESTS['0'] if digest is None else digest}",
        provenance=provenance,
    )


def _recovered_histories() -> dict[str, readiness.ReferenceHistory]:
    return {
        "25": _recovered_history(extra_bps=0, digest=DIGESTS["0"]),
        "50": _recovered_history(extra_bps=25, digest=DIGESTS["25"]),
    }


def _live_histories() -> dict[str, readiness.ReferenceHistory]:
    sessions = readiness._reference_sessions(DAY, 252)
    returns = (0.01,) * 252
    return {
        "25": readiness.ReferenceHistory(
            extra_bps=0,
            sessions=sessions,
            returns=returns,
            account_receipt="synthetic-live-receipt-25",
        ),
        "50": readiness.ReferenceHistory(
            extra_bps=25,
            sessions=sessions,
            returns=returns,
            account_receipt="synthetic-live-receipt-50",
        ),
    }


def _scan(
    *,
    session: str = DAY,
    reference_history: dict[str, readiness.ReferenceHistory] | None = None,
) -> readiness.SessionScan:
    return readiness.SessionScan(
        session=session,
        receipt="synthetic-scan-receipt-1234567890",
        ranking=("SYN1",),
        shortlist=("SYN1",),
        securities={"SYN1": SECURITY},
        closes_paise={"SYN1": 10_000},
        breadth_pct=60.0,
        median_pct=0.0,
        reference_history=reference_history or _live_histories(),
        liquidity_reference_paise={"SYN1": 10**12},
        action_checks={
            "SYN1": readiness.ActionCheck(
                symbol="SYN1",
                isin=ISIN,
                coverage="VERIFIED",
                checked_through=DAY,
            )
        },
        calendar_verified=True,
    )


def _demo_recovered():
    ledger, snapshot, evidence = readiness.synthetic_demo_fixture()
    scan = evidence.scans[evidence.latest_completed_session]
    recovered_scan = replace(scan, reference_history=_recovered_histories())
    recovered_evidence = replace(
        evidence,
        scans={evidence.latest_completed_session: recovered_scan},
        evidence_warnings=(RECOVERED_WARNING,),
    )
    return ledger, snapshot, recovered_scan, recovered_evidence


class _FakeProvider:
    def __init__(self, storage_root: Path | None = None) -> None:
        self.storage_root = storage_root

    def _read_cached_session(self, _day: date) -> object:
        return object()


def _write_live_simulation_files(
    root: Path, sessions: tuple[str, ...], values: list[float]
) -> None:
    directory = root / "rank-first-delivery-simulation-v1"
    directory.mkdir(mode=0o700)
    for session, value in zip(sessions, values, strict=True):
        payload = {
            "decision": {
                "session": session,
                "cash_profile": 0,
                "profile": readiness.research.PAPER_DAILY_PROFILE,
                "value": value,
            }
        }
        path = directory / f"simulation-{session}.json"
        path.write_text(json.dumps(payload), encoding="utf-8")


def _setup_live(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    history_factory,
):
    root = _root(tmp_path)
    sessions = readiness._reference_sessions(DAY, 253)
    values = [100.0 + index * 0.5 for index in range(253)]
    returns = tuple(values[index] / values[index - 1] - 1.0 for index in range(1, 253))
    volatility = readiness.reference_volatility_state(returns)
    _write_live_simulation_files(root, sessions, values)
    monkeypatch.setattr(readiness.research, "NseBhavcopyProvider", _FakeProvider)
    current = {"extra": 0}

    def default_history(_root, day, _now, extra):
        current["extra"] = extra
        return {
            "session": day.isoformat(),
            "cash_profile": extra,
            "returns": 252,
            "account_receipt": f"live-reference-receipt-{extra}-synthetic",
            "volatility": volatility,
        }

    history = history_factory(current, volatility, default_history)

    def fake_loads(raw):
        parsed = _ORIGINAL_JSON_LOADS(raw)
        parsed["decision"]["cash_profile"] = current["extra"]
        return parsed

    module = types.ModuleType("delivery_selective_reference")
    module.history = history  # type: ignore[attr-defined]
    module.value = lambda decision, _archive: decision["value"]  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "delivery_selective_reference", module)
    monkeypatch.setattr(readiness, "json", SimpleNamespace(loads=fake_loads))
    return root, sessions


# ---------------------------------------------------------------------------
# ReferenceHistory / SessionScan provenance contract
# ---------------------------------------------------------------------------


def test_reference_history_provenance_defaults_live_and_changes_digest():
    live = readiness.ReferenceHistory(
        extra_bps=0,
        sessions=("2026-12-18",),
        returns=(0.01,),
        account_receipt="synthetic-receipt-live-1",
    )
    recovered = replace(live, provenance="RECOVERED_HISTORICAL")
    assert live.provenance == "LIVE"
    assert live.digest() != recovered.digest()
    assert live.digest() == readiness.canonical_digest(
        {
            "extra_bps": 0,
            "sessions": ("2026-12-18",),
            "returns": (0.01,),
            "account_receipt": "synthetic-receipt-live-1",
            "provenance": "LIVE",
        }
    )


def test_session_scan_digest_includes_reference_history_provenance():
    live_history = _recovered_history(
        provenance="LIVE", account_receipt="live-receipt-1234567890"
    )
    recovered_history = _recovered_history()
    live_scan = _scan(reference_history={"25": live_history})
    recovered_scan = _scan(reference_history={"25": recovered_history})
    assert live_scan.digest() != recovered_scan.digest()
    expected = readiness.canonical_digest(
        {
            "session": recovered_scan.session,
            "receipt": recovered_scan.receipt,
            "ranking": recovered_scan.ranking,
            "shortlist": recovered_scan.shortlist,
            "securities": {
                key: value.__dict__ for key, value in recovered_scan.securities.items()
            },
            "closes_paise": recovered_scan.closes_paise,
            "breadth_pct": recovered_scan.breadth_pct,
            "median_pct": recovered_scan.median_pct,
            "reference_history": {
                "25": {
                    "extra_bps": 0,
                    "sessions": RETURN_SESSIONS,
                    "returns": RETURN_VALUES,
                    "account_receipt": f"recovered:{DIGESTS['0']}",
                    "provenance": "RECOVERED_HISTORICAL",
                }
            },
            "liquidity_reference_paise": recovered_scan.liquidity_reference_paise,
            "action_checks": {
                key: value.__dict__
                for key, value in recovered_scan.action_checks.items()
            },
            "calendar_verified": recovered_scan.calendar_verified,
        }
    )
    assert recovered_scan.digest() == expected


# ---------------------------------------------------------------------------
# Recovery admission helper
# ---------------------------------------------------------------------------


def test_recovered_reference_histories_builds_exact_two_profiles(tmp_path, monkeypatch):
    root = _root(tmp_path)
    calls: list[tuple[object, dict[str, object]]] = []

    def fake_recovery(root_arg, **kwargs):
        calls.append((root_arg, kwargs))
        return _recovery_document()

    _patch_recovery(monkeypatch, fake_recovery)
    histories, warnings = readiness._recovered_reference_histories(root, DAY)
    assert len(calls) == 1
    assert calls[0][0] == root
    assert calls[0][1] == {}
    assert set(histories) == {"25", "50"}
    assert histories["25"] == readiness.ReferenceHistory(
        extra_bps=0,
        sessions=RETURN_SESSIONS,
        returns=RETURN_VALUES,
        account_receipt=f"recovered:{DIGESTS['0']}",
        provenance="RECOVERED_HISTORICAL",
    )
    assert histories["50"] == readiness.ReferenceHistory(
        extra_bps=25,
        sessions=RETURN_SESSIONS,
        returns=RETURN_VALUES,
        account_receipt=f"recovered:{DIGESTS['25']}",
        provenance="RECOVERED_HISTORICAL",
    )
    assert warnings == [RECOVERED_WARNING]


def test_recovered_reference_histories_converts_integer_returns_to_floats(
    tmp_path, monkeypatch
):
    root = _root(tmp_path)
    document = _recovery_document()
    profiles = document["profiles"]
    assert isinstance(profiles, dict)
    profiles["0"]["returns"] = [0] * 252
    profiles["25"]["returns"] = [1] * 252
    _patch_recovery(monkeypatch, lambda _root, **_kwargs: document)
    histories, warnings = readiness._recovered_reference_histories(root, DAY)
    assert warnings == [RECOVERED_WARNING]
    assert histories["25"].returns == (0.0,) * 252
    assert histories["50"].returns == (1.0,) * 252
    assert all(type(value) is float for value in histories["25"].returns)
    assert all(type(value) is float for value in histories["50"].returns)


@pytest.mark.parametrize(
    "case",
    [
        "non-dict",
        "wrong-schema",
        "missing-profile",
        "extra-profile",
        "profile-not-mapping",
        "bad-extra-bps",
        "bool-extra-bps",
        "float-extra-bps",
        "session-count",
        "session-noncanonical",
        "session-non-increasing",
        "profile-end-mismatch",
        "end-date-mismatch",
        "future-end",
        "noncanonical-end",
        "returns-count",
        "returns-non-sequence",
        "returns-nan",
        "returns-inf",
        "returns-minus-inf",
        "returns-eq-minus-one",
        "returns-lt-minus-one",
        "returns-bool",
        "returns-string",
        "digest-uppercase",
        "digest-length",
        "digest-nonhex",
        "missing-digest",
        "partial-second-invalid",
        "partial-first-missing",
    ],
)
def test_recovered_reference_histories_fail_closed_on_malformed_result(
    tmp_path, monkeypatch, case
):
    root = _root(tmp_path)
    malformed = _malformed_document(case)
    _patch_recovery(monkeypatch, lambda _root, **_kwargs: malformed)
    histories, warnings = readiness._recovered_reference_histories(root, DAY)
    assert histories == {}
    assert warnings == [UNAVAILABLE_WARNING]


def test_recovered_reference_histories_import_failure_is_fixed_warning(
    tmp_path, monkeypatch
):
    root = _root(tmp_path)
    monkeypatch.setitem(sys.modules, "rotation4_reference_recovery", None)
    assert readiness._recovered_reference_histories(root, DAY) == (
        {},
        [UNAVAILABLE_WARNING],
    )


def test_recovered_reference_histories_runtime_error_hides_details(
    tmp_path, monkeypatch
):
    root = _root(tmp_path) / "secret-private-root-name"
    root.mkdir(mode=0o700)
    root.chmod(0o700)

    def fail(_root, **_kwargs):
        raise RuntimeError(f"secret-424242 {root}")

    _patch_recovery(monkeypatch, fail)
    histories, warnings = readiness._recovered_reference_histories(root, DAY)
    assert histories == {}
    assert warnings == [UNAVAILABLE_WARNING]
    rendered = repr((histories, warnings))
    assert "secret" not in rendered
    assert "424242" not in rendered
    assert str(root) not in rendered


def test_recovered_reference_histories_invalid_root_fails_closed_without_call(
    tmp_path, monkeypatch
):
    root = tmp_path / "secret-private-root"
    root.mkdir(mode=0o755)
    root.chmod(0o755)
    calls: list[object] = []
    _patch_recovery(
        monkeypatch, lambda *_args, **_kwargs: calls.append(1) or _recovery_document()
    )
    histories, warnings = readiness._recovered_reference_histories(root, DAY)
    assert histories == {}
    assert warnings == [UNAVAILABLE_WARNING]
    assert calls == []
    assert str(root) not in repr(warnings)


# ---------------------------------------------------------------------------
# Retained reference histories admission policy
# ---------------------------------------------------------------------------


def test_retained_short_prefix_default_preserves_live_warning_without_recovery(
    tmp_path, monkeypatch
):
    root = _root(tmp_path)
    calls: list[int] = []
    _patch_recovery(
        monkeypatch, lambda *_args, **_kwargs: calls.append(1) or _recovery_document()
    )
    now = datetime(2026, 12, 18, 16, 0, tzinfo=UTC)
    histories, warnings = readiness._retained_reference_histories(
        root, DAY, ("2026-12-17", DAY), now
    )
    assert histories == {}
    assert warnings == ["REFERENCE_HISTORY_EXCHANGE_SESSIONS:2:NEEDS_253"]
    assert calls == []


def test_retained_short_prefix_opt_in_admits_recovered_history(tmp_path, monkeypatch):
    root = _root(tmp_path)
    calls: list[int] = []
    _patch_recovery(
        monkeypatch, lambda *_args, **_kwargs: calls.append(1) or _recovery_document()
    )
    now = datetime(2026, 12, 18, 16, 0, tzinfo=UTC)
    histories, warnings = readiness._retained_reference_histories(
        root,
        DAY,
        ("2026-12-17", DAY),
        now,
        admit_recovered_reference=True,
    )
    assert calls == [1]
    assert histories == _recovered_histories()
    assert warnings == sorted(
        {"REFERENCE_HISTORY_EXCHANGE_SESSIONS:2:NEEDS_253", RECOVERED_WARNING}
    )


def test_retained_short_prefix_opt_in_recovery_failure_keeps_live_warning(
    tmp_path, monkeypatch
):
    root = _root(tmp_path)

    def fail(_root, **_kwargs):
        raise RuntimeError("secret-recovery-error")

    _patch_recovery(monkeypatch, fail)
    now = datetime(2026, 12, 18, 16, 0, tzinfo=UTC)
    histories, warnings = readiness._retained_reference_histories(
        root,
        DAY,
        ("2026-12-17", DAY),
        now,
        admit_recovered_reference=True,
    )
    assert histories == {}
    assert warnings == sorted(
        {
            "REFERENCE_HISTORY_EXCHANGE_SESSIONS:2:NEEDS_253",
            UNAVAILABLE_WARNING,
        }
    )
    assert "secret" not in repr((histories, warnings))


def test_retained_complete_live_histories_win_without_recovery_call(
    tmp_path, monkeypatch
):
    root, sessions = _setup_live(
        tmp_path,
        monkeypatch,
        history_factory=lambda _current, _volatility, default: default,
    )
    recovery_calls: list[int] = []
    _patch_recovery(
        monkeypatch,
        lambda *_args, **_kwargs: recovery_calls.append(1) or _recovery_document(),
    )
    now = datetime(2026, 12, 18, 16, 0, tzinfo=UTC)
    histories, warnings = readiness._retained_reference_histories(
        root, DAY, sessions, now, admit_recovered_reference=True
    )
    assert recovery_calls == []
    assert warnings == []
    assert set(histories) == {"25", "50"}
    assert histories["25"].provenance == "LIVE"
    assert histories["50"].provenance == "LIVE"
    assert histories["25"].account_receipt == "live-reference-receipt-0-synthetic"
    assert histories["50"].account_receipt == "live-reference-receipt-25-synthetic"
    assert histories["25"].sessions == tuple(sessions[1:])
    assert histories["50"].sessions == tuple(sessions[1:])
    assert histories["25"].extra_bps == 0
    assert histories["50"].extra_bps == 25
    assert len(histories["25"].returns) == 252


def test_retained_incomplete_live_histories_fall_back_to_recovered(
    tmp_path, monkeypatch
):
    root, sessions = _setup_live(
        tmp_path,
        monkeypatch,
        history_factory=lambda _current, _volatility, default: (
            lambda root_arg, day, now, extra: (
                default(root_arg, day, now, extra)
                if extra == 0
                else {
                    "session": day.isoformat(),
                    "cash_profile": extra,
                    "returns": 251,
                    "account_receipt": "live-reference-receipt-25-synthetic",
                    "volatility": "calm",
                }
            )
        ),
    )
    recovery_calls: list[int] = []
    _patch_recovery(
        monkeypatch,
        lambda *_args, **_kwargs: recovery_calls.append(1) or _recovery_document(),
    )
    now = datetime(2026, 12, 18, 16, 0, tzinfo=UTC)
    histories, warnings = readiness._retained_reference_histories(
        root, DAY, sessions, now, admit_recovered_reference=True
    )
    assert recovery_calls == [1]
    assert histories == _recovered_histories()
    assert warnings == sorted({"REFERENCE_HISTORY_INVALID:25", RECOVERED_WARNING})


def test_retained_live_failure_falls_back_to_recovered(tmp_path, monkeypatch):
    root = _root(tmp_path)
    monkeypatch.setattr(readiness.research, "NseBhavcopyProvider", _FakeProvider)
    module = types.ModuleType("delivery_selective_reference")

    def fail_history(*_args, **_kwargs):
        raise ValueError("secret-live-error")

    module.history = fail_history  # type: ignore[attr-defined]
    module.value = lambda *_args, **_kwargs: 1.0  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "delivery_selective_reference", module)
    recovery_calls: list[int] = []
    _patch_recovery(
        monkeypatch,
        lambda *_args, **_kwargs: recovery_calls.append(1) or _recovery_document(),
    )
    now = datetime(2026, 12, 18, 16, 0, tzinfo=UTC)
    histories, warnings = readiness._retained_reference_histories(
        root,
        DAY,
        readiness._reference_sessions(DAY, 253),
        now,
        admit_recovered_reference=True,
    )
    assert recovery_calls == [1]
    assert histories == _recovered_histories()
    assert warnings == sorted(
        {
            RECOVERED_WARNING,
            "REFERENCE_HISTORY_UNAVAILABLE:0",
            "REFERENCE_HISTORY_UNAVAILABLE:25",
        }
    )


def test_retained_live_failure_default_does_not_recover(tmp_path, monkeypatch):
    root = _root(tmp_path)
    monkeypatch.setattr(readiness.research, "NseBhavcopyProvider", _FakeProvider)
    module = types.ModuleType("delivery_selective_reference")

    def fail_history(*_args, **_kwargs):
        raise ValueError("secret-live-error")

    module.history = fail_history  # type: ignore[attr-defined]
    module.value = lambda *_args, **_kwargs: 1.0  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "delivery_selective_reference", module)
    recovery_calls: list[int] = []
    _patch_recovery(
        monkeypatch,
        lambda *_args, **_kwargs: recovery_calls.append(1) or _recovery_document(),
    )
    now = datetime(2026, 12, 18, 16, 0, tzinfo=UTC)
    histories, warnings = readiness._retained_reference_histories(
        root, DAY, readiness._reference_sessions(DAY, 253), now
    )
    assert recovery_calls == []
    assert histories == {}
    assert warnings == sorted(
        {
            "REFERENCE_HISTORY_UNAVAILABLE:0",
            "REFERENCE_HISTORY_UNAVAILABLE:25",
        }
    )


def test_retained_incomplete_live_with_failed_recovery_keeps_partial_live(
    tmp_path, monkeypatch
):
    root, sessions = _setup_live(
        tmp_path,
        monkeypatch,
        history_factory=lambda _current, _volatility, default: (
            lambda root_arg, day, now, extra: (
                default(root_arg, day, now, extra)
                if extra == 0
                else {
                    "session": day.isoformat(),
                    "cash_profile": extra,
                    "returns": 251,
                    "account_receipt": "live-reference-receipt-25-synthetic",
                    "volatility": "calm",
                }
            )
        ),
    )
    _patch_recovery(
        monkeypatch, lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("x"))
    )
    now = datetime(2026, 12, 18, 16, 0, tzinfo=UTC)
    histories, warnings = readiness._retained_reference_histories(
        root, DAY, sessions, now, admit_recovered_reference=True
    )
    assert set(histories) == {"25"}
    assert histories["25"].provenance == "LIVE"
    assert histories["25"].account_receipt == "live-reference-receipt-0-synthetic"
    assert warnings == sorted({"REFERENCE_HISTORY_INVALID:25", UNAVAILABLE_WARNING})


# ---------------------------------------------------------------------------
# _reference_history_state validation
# ---------------------------------------------------------------------------


def test_recovered_history_requires_admission_then_allows_older_special_sessions():
    history = _recovered_history()
    scan = _scan(reference_history={"25": history})
    with pytest.raises(readiness.ReadinessError) as exc_info:
        readiness._reference_history_state(scan, 25)
    assert exc_info.value.code == "REFERENCE_HISTORY_RECOVERED_NOT_ADMITTED"
    with pytest.raises(readiness.ReadinessError) as exc_info:
        readiness._reference_history_state(scan, 25, admit_recovered_reference=1)
    assert exc_info.value.code == "REFERENCE_HISTORY_RECOVERED_NOT_ADMITTED"
    # Consecutive calendar dates include weekends and end before scan.session.
    assert any(date.fromisoformat(day).weekday() >= 5 for day in RETURN_SESSIONS)
    state, returned = readiness._reference_history_state(
        scan, 25, admit_recovered_reference=True
    )
    assert state == "calm"
    assert returned is history
    state, returned = readiness._reference_history_state(
        scan,
        25,
        exchange_sessions=("2026-12-17", "2026-12-18"),
        strict_calendar=True,
        admit_recovered_reference=True,
    )
    assert state == "calm"
    assert returned is history
    state, returned = readiness._reference_history_state(
        scan,
        25,
        exchange_sessions=None,
        strict_calendar=True,
        admit_recovered_reference=True,
    )
    assert state == "calm"
    assert returned is history


@pytest.mark.parametrize(
    ("overrides", "expected_code"),
    [
        ({"provenance": "UNKNOWN"}, "REFERENCE_HISTORY_INVALID"),
        ({"provenance": ""}, "REFERENCE_HISTORY_INVALID"),
        (
            {"sessions": (*RETURN_SESSIONS[:-1], "2026-12-19")},
            "REFERENCE_HISTORY_INVALID",
        ),
        (
            {"sessions": ("2026-12-18",) * 252},
            "REFERENCE_HISTORY_INVALID",
        ),
        (
            {"sessions": (*RETURN_SESSIONS[:-1], "20261214")},
            "REFERENCE_HISTORY_INVALID",
        ),
        ({"sessions": RETURN_SESSIONS[:-1]}, "REFERENCE_HISTORY_INVALID"),
        ({"returns": RETURN_VALUES[:-1]}, "REFERENCE_HISTORY_INVALID"),
        (
            {"returns": (float("nan"), *RETURN_VALUES[1:])},
            "REFERENCE_RETURNS_INVALID",
        ),
        (
            {"returns": (float("inf"), *RETURN_VALUES[1:])},
            "REFERENCE_RETURNS_INVALID",
        ),
        (
            {"returns": (-1.0, *RETURN_VALUES[1:])},
            "REFERENCE_RETURNS_INVALID",
        ),
        ({"account_receipt": ""}, "REFERENCE_RECEIPT_MISSING"),
        ({"account_receipt": "short"}, "REFERENCE_RECEIPT_MISSING"),
        ({"extra_bps": 25}, "REFERENCE_PROFILE_MISMATCH"),
    ],
)
def test_recovered_history_rejects_invalid_fields_even_when_admitted(
    overrides, expected_code
):
    history = _recovered_history(**overrides)
    scan = _scan(reference_history={"25": history})
    with pytest.raises(readiness.ReadinessError) as exc_info:
        readiness._reference_history_state(scan, 25, admit_recovered_reference=True)
    assert exc_info.value.code == expected_code


def test_recovered_history_rejects_non_numeric_return_values():
    for bad_value in ("0.01", None, True, object(), 10**1000):
        history = _recovered_history(
            returns=(bad_value, *RETURN_VALUES[1:])  # type: ignore[arg-type]
        )
        scan = _scan(reference_history={"25": history})
        with pytest.raises(readiness.ReadinessError) as exc_info:
            readiness._reference_history_state(scan, 25, admit_recovered_reference=True)
        assert exc_info.value.code == "REFERENCE_RETURNS_INVALID"


def test_recovered_history_rejects_non_iterable_returns_as_invalid():
    history = _recovered_history(returns=None)  # type: ignore[arg-type]
    scan = _scan(reference_history={"25": history})
    with pytest.raises(readiness.ReadinessError) as exc_info:
        readiness._reference_history_state(scan, 25, admit_recovered_reference=True)
    assert exc_info.value.code == "REFERENCE_HISTORY_INVALID"


def test_recovered_history_rejects_string_or_bytes_returns():
    for bad_returns in ("0.01" * 252, b"\x00" * 252):
        history = _recovered_history(returns=bad_returns)  # type: ignore[arg-type]
        scan = _scan(reference_history={"25": history})
        with pytest.raises(readiness.ReadinessError) as exc_info:
            readiness._reference_history_state(scan, 25, admit_recovered_reference=True)
        assert exc_info.value.code == "REFERENCE_RETURNS_INVALID"


def test_live_history_behavior_unchanged_for_both_admission_flags():
    live = _live_histories()
    scan = _scan(reference_history=live)
    for flag in (False, True):
        state, returned = readiness._reference_history_state(
            scan, 25, admit_recovered_reference=flag
        )
        assert state == "calm"
        assert returned is live["25"]
        state, returned = readiness._reference_history_state(
            scan,
            25,
            exchange_sessions=live["25"].sessions,
            strict_calendar=True,
            admit_recovered_reference=flag,
        )
        assert state == "calm"
        assert returned is live["25"]
        with pytest.raises(readiness.ReadinessError) as exc_info:
            readiness._reference_history_state(
                scan,
                25,
                exchange_sessions=None,
                strict_calendar=True,
                admit_recovered_reference=flag,
            )
        assert exc_info.value.code == "REFERENCE_CALENDAR_UNVERIFIED"
        old_end = readiness._reference_sessions("2026-12-17", 252)
        old_scan = _scan(
            reference_history={
                "25": replace(live["25"], sessions=old_end),
            }
        )
        with pytest.raises(readiness.ReadinessError) as exc_info:
            readiness._reference_history_state(
                old_scan, 25, admit_recovered_reference=flag
            )
        assert exc_info.value.code == "REFERENCE_HISTORY_INVALID"
        weekend_sessions = tuple(
            (date(2026, 12, 18) - timedelta(days=251 - index)).isoformat()
            for index in range(252)
        )
        weekend_scan = _scan(
            reference_history={
                "25": replace(live["25"], sessions=weekend_sessions),
            }
        )
        with pytest.raises(readiness.ReadinessError) as exc_info:
            readiness._reference_history_state(
                weekend_scan, 25, admit_recovered_reference=flag
            )
        assert exc_info.value.code == "REFERENCE_HISTORY_INVALID"
        short_sessions = readiness._reference_sessions(DAY, 251)
        short_scan = _scan(
            reference_history={
                "25": replace(
                    live["25"],
                    sessions=short_sessions,
                    returns=live["25"].returns[:251],
                ),
            }
        )
        state, returned = readiness._reference_history_state(
            short_scan, 25, admit_recovered_reference=flag
        )
        assert state is None
        assert returned is short_scan.reference_history["25"]


# ---------------------------------------------------------------------------
# verify_market_evidence / selective_targets admission propagation
# ---------------------------------------------------------------------------


def test_verify_market_evidence_and_selective_targets_honor_admission_flag():
    _ledger_obj, _snapshot_obj, scan, evidence = _demo_recovered()
    blocked = readiness.verify_market_evidence(evidence)
    assert "REFERENCE_HISTORY_RECOVERED_NOT_ADMITTED" in blocked["blockers"]
    admitted = readiness.verify_market_evidence(
        evidence, admit_recovered_reference=True
    )
    assert "REFERENCE_HISTORY_RECOVERED_NOT_ADMITTED" not in admitted["blockers"]
    assert admitted["status"] == "VERIFIED", admitted["blockers"]
    with pytest.raises(readiness.ReadinessError) as exc_info:
        readiness.selective_targets(
            scan=scan,
            holdings_by_symbol={},
            veto=set(),
        )
    assert exc_info.value.code == "REFERENCE_HISTORY_RECOVERED_NOT_ADMITTED"
    result = readiness.selective_targets(
        scan=scan,
        holdings_by_symbol={},
        veto=set(),
        admit_recovered_reference=True,
    )
    assert result["reference_extra_bps"] == 0
    assert result["reference_history_digest"] == _recovered_histories()["25"].digest()


def test_verify_market_evidence_and_selective_targets_keep_other_blockers():
    _ledger_obj, _snapshot_obj, scan, evidence = _demo_recovered()
    bad_receipt = replace(
        scan,
        reference_history={
            **scan.reference_history,
            "25": replace(scan.reference_history["25"], account_receipt=""),
        },
    )
    bad_evidence = replace(
        evidence,
        scans={evidence.latest_completed_session: bad_receipt},
    )
    blocked = readiness.verify_market_evidence(
        bad_evidence, admit_recovered_reference=True
    )
    assert "REFERENCE_RECEIPT_MISSING" in blocked["blockers"]
    with pytest.raises(readiness.ReadinessError) as exc_info:
        readiness.selective_targets(
            scan=bad_receipt,
            holdings_by_symbol={},
            veto=set(),
            admit_recovered_reference=True,
        )
    assert exc_info.value.code == "REFERENCE_RECEIPT_MISSING"
    bad_profile = replace(
        scan,
        reference_history={
            **scan.reference_history,
            "50": replace(scan.reference_history["50"], extra_bps=0),
        },
    )
    with pytest.raises(readiness.ReadinessError) as exc_info:
        readiness.selective_targets(
            scan=bad_profile,
            holdings_by_symbol={},
            veto=set(),
            cost_bps=50,
            admit_recovered_reference=True,
        )
    assert exc_info.value.code == "REFERENCE_PROFILE_MISMATCH"
    short_live_scan = _scan(
        reference_history={
            "25": _live_histories()["25"].__class__(
                extra_bps=0,
                sessions=readiness._reference_sessions(DAY, 251),
                returns=(0.01,) * 251,
                account_receipt="synthetic-live-receipt-25",
            ),
            "50": _live_histories()["50"],
        }
    )
    short_evidence = replace(
        evidence,
        scans={evidence.latest_completed_session: short_live_scan},
    )
    short_result = readiness.verify_market_evidence(
        short_evidence, admit_recovered_reference=True
    )
    assert "REFERENCE_HISTORY_INSUFFICIENT" in short_result["blockers"]
    with pytest.raises(readiness.ReadinessError) as exc_info:
        readiness.selective_targets(
            scan=short_live_scan,
            holdings_by_symbol={},
            veto=set(),
            admit_recovered_reference=True,
        )
    assert exc_info.value.code == "REFERENCE_HISTORY_INSUFFICIENT"


# ---------------------------------------------------------------------------
# run_review / recheck propagation
# ---------------------------------------------------------------------------


def test_run_review_and_recheck_propagate_recovery_admission():
    ledger, snapshot, scan, evidence = _demo_recovered()
    review = readiness.run_review(
        ledger,
        snapshot,
        evidence,
        request_time=evidence.request_time,
        recheck=lambda: (snapshot, evidence),
        admit_recovered_reference=True,
    )
    assert review["assessment_status"] == "VERIFIED_REVIEW", review["blockers"]
    assert "REFERENCE_HISTORY_RECOVERED_NOT_ADMITTED" not in review["blockers"]
    assert RECOVERED_WARNING in review["warnings"]
    assert review["selective_sizing"] is not None
    assert (
        review["selective_sizing"]["reference_history_digest"]
        == _recovered_histories()["25"].digest()
    )
    blocked = readiness.run_review(
        ledger,
        snapshot,
        evidence,
        request_time=evidence.request_time,
        recheck=lambda: (snapshot, evidence),
    )
    assert blocked["assessment_status"] == "BLOCKED"
    assert "REFERENCE_HISTORY_RECOVERED_NOT_ADMITTED" in blocked["blockers"]


def test_recheck_blockers_uses_admission_policy_for_second_read():
    _ledger_obj, snapshot, scan, evidence = _demo_recovered()
    required = set(scan.shortlist)
    admitted = readiness._recheck_blockers(
        snapshot,
        evidence,
        snapshot,
        evidence,
        required_symbols=required,
        admit_recovered_reference=True,
    )
    assert "REFERENCE_HISTORY_RECOVERED_NOT_ADMITTED" not in admitted
    blocked = readiness._recheck_blockers(
        snapshot,
        evidence,
        snapshot,
        evidence,
        required_symbols=required,
    )
    assert "REFERENCE_HISTORY_RECOVERED_NOT_ADMITTED" in blocked


# ---------------------------------------------------------------------------
# run_private_review propagation
# ---------------------------------------------------------------------------


def test_run_private_review_ledger_path_propagates_admission(tmp_path):
    root = _root(tmp_path)
    ledger, snapshot, _scan_obj, evidence = _demo_recovered()
    ledger_path = root / "ledger.json"
    readiness.save_ledger(ledger_path, ledger)
    builder_calls: list[dict[str, object]] = []

    def builder(**kwargs):
        builder_calls.append(dict(kwargs))
        return evidence

    result = readiness.run_private_review(
        root,
        ledger_path=ledger_path,
        now=evidence.request_time,
        snapshot_reader=lambda _root, _obs, _expected: snapshot,
        market_builder=builder,
        admit_recovered_reference=True,
    )
    report = result["report"]
    assert result["ledger_loaded"] is True
    assert report["assessment_status"] == "VERIFIED_REVIEW", report["blockers"]
    assert "REFERENCE_HISTORY_RECOVERED_NOT_ADMITTED" not in report["blockers"]
    assert RECOVERED_WARNING in report["warnings"]
    assert len(builder_calls) >= 2
    assert all(call.get("admit_recovered_reference") is True for call in builder_calls)
    blocked_builder_calls: list[dict[str, object]] = []

    def blocked_builder(**kwargs):
        blocked_builder_calls.append(dict(kwargs))
        return evidence

    blocked = readiness.run_private_review(
        root,
        ledger_path=ledger_path,
        now=evidence.request_time,
        snapshot_reader=lambda _root, _obs, _expected: snapshot,
        market_builder=blocked_builder,
    )
    assert blocked["report"]["assessment_status"] == "BLOCKED"
    assert "REFERENCE_HISTORY_RECOVERED_NOT_ADMITTED" in blocked["report"]["blockers"]
    assert blocked_builder_calls
    assert all(
        call.get("admit_recovered_reference") is False for call in blocked_builder_calls
    )


def test_run_private_review_no_ledger_path_propagates_admission(tmp_path):
    root = _root(tmp_path)
    _ledger_obj, snapshot, _scan_obj, evidence = _demo_recovered()
    builder_calls: list[dict[str, object]] = []

    def builder(**kwargs):
        builder_calls.append(dict(kwargs))
        return evidence

    result = readiness.run_private_review(
        root,
        ledger_path=root / "missing-ledger.json",
        now=evidence.request_time,
        snapshot_reader=lambda _root, _obs, _expected: snapshot,
        market_builder=builder,
        admit_recovered_reference=True,
    )
    report = result["report"]
    assert result["ledger_loaded"] is False
    assert "REFERENCE_HISTORY_RECOVERED_NOT_ADMITTED" not in report["blockers"]
    assert RECOVERED_WARNING in report["warnings"]
    assert len(builder_calls) >= 2
    assert all(call.get("admit_recovered_reference") is True for call in builder_calls)
    blocked_calls: list[dict[str, object]] = []

    def blocked_builder(**kwargs):
        blocked_calls.append(dict(kwargs))
        return evidence

    blocked = readiness.run_private_review(
        root,
        ledger_path=root / "missing-ledger.json",
        now=evidence.request_time,
        snapshot_reader=lambda _root, _obs, _expected: snapshot,
        market_builder=blocked_builder,
    )
    assert "REFERENCE_HISTORY_RECOVERED_NOT_ADMITTED" in blocked["report"]["blockers"]
    assert blocked_calls
    assert all(call.get("admit_recovered_reference") is False for call in blocked_calls)


# ---------------------------------------------------------------------------
# build_real_market_evidence propagation and warning flow
# ---------------------------------------------------------------------------


def test_build_real_market_evidence_threads_admission_and_preserves_warning(
    tmp_path, monkeypatch
):
    root = _root(tmp_path)
    members = {ISIN: ("SYN1", "SyntheticIT")}
    schedules = (
        (
            datetime(2026, 12, 23, 2, 45, tzinfo=UTC),
            "schedule-digest",
            date(2026, 12, 22),
            date(2026, 12, 23),
            frozenset({date(2026, 12, 23)}),
        ),
    )
    info = {
        "market_state": "AFTER_CLOSE",
        "calendar_verified": True,
        "latest_completed_session": "2026-12-23",
        "current_session_open": None,
        "current_session_close": None,
        "exchange_sessions": ("2026-12-22", "2026-12-23"),
        "blockers": [],
        "warnings": [],
    }
    watch = {
        "session": "2026-12-23",
        "status": "WATCHLIST_ONLY",
        "ranked_pool": [
            {
                "rank": 1,
                "symbol": "SYN1",
                "isin": ISIN,
                "industry": "SyntheticIT",
                "score": 1000.0,
            }
        ],
        "shortlist": ["SYN1"],
        "sources": {"breadth_pct": 60.0, "bhavcopy_sha256": "b" * 64},
    }
    header = {"receipt_digest": "r" * 32}
    archive = SimpleNamespace(sha256="b" * 64)

    @contextlib.contextmanager
    def fake_inputs(_root, _day):
        yield (members, {}, {}, {}, archive)

    monkeypatch.setattr(
        readiness.research, "verified_paper_schedules", lambda _root: schedules
    )
    monkeypatch.setattr(
        readiness, "_resolve_market_session", lambda *_args, **_kwargs: dict(info)
    )
    monkeypatch.setattr(
        readiness.research,
        "paper_daily_source",
        lambda *_args, **_kwargs: (
            root,
            watch,
            header,
            datetime(2026, 12, 23, 17, 45, tzinfo=IST),
            {"state": "TRADING"},
        ),
    )
    monkeypatch.setattr(
        readiness.research,
        "paper_member_evidence",
        lambda _root, _day: (members, "roster-receipt", "identity-receipt"),
    )
    monkeypatch.setattr(
        readiness.research, "verify_paper_ranked_pool", lambda *_args, **_kwargs: None
    )
    monkeypatch.setattr(readiness.research, "replay_closing_inputs", fake_inputs)
    monkeypatch.setattr(
        readiness.shadow,
        "_rebuild",
        lambda _root, _day, _saved: (
            {"regime": ("sideways", 1, 1, 0.0)},
            members,
            {},
        ),
    )
    monkeypatch.setattr(
        readiness.research,
        "paper_followup_quote",
        lambda _evidence, _symbol, _isin: (
            "PRICE_VERIFIED",
            SimpleNamespace(close=Decimal("100.00")),
        ),
    )
    monkeypatch.setattr(
        readiness.session_plan,
        "closing_values",
        lambda _inputs, _day, ids: dict.fromkeys(ids, 2_000_000.0),
    )
    monkeypatch.setattr(
        readiness, "_build_real_action_checks", lambda *_args, **_kwargs: {}
    )
    retained_calls: list[tuple[object, ...]] = []
    recovered_histories = _recovered_histories()

    def fake_retained(
        root_arg,
        day_arg,
        exchange_arg,
        now_arg,
        *,
        admit_recovered_reference=False,
    ):
        retained_calls.append(
            (
                root_arg,
                day_arg,
                tuple(exchange_arg or ()),
                now_arg,
                admit_recovered_reference,
            )
        )
        if admit_recovered_reference:
            return recovered_histories, [RECOVERED_WARNING]
        return {}, ["REFERENCE_HISTORY_EXCHANGE_SESSIONS:2:NEEDS_253"]

    monkeypatch.setattr(readiness, "_retained_reference_histories", fake_retained)
    now = datetime(2026, 12, 23, 16, 0, tzinfo=IST)
    evidence = readiness.build_real_market_evidence(
        root, now=now, admit_recovered_reference=True
    )
    assert retained_calls
    assert retained_calls[-1][4] is True
    assert evidence.evidence_warnings == (RECOVERED_WARNING,)
    scan = evidence.scans["2026-12-23"]
    assert scan.reference_history == recovered_histories
    off_evidence = readiness.build_real_market_evidence(root, now=now)
    assert retained_calls[-1][4] is False
    assert off_evidence.scans["2026-12-23"].reference_history == {}
    assert (
        "REFERENCE_HISTORY_EXCHANGE_SESSIONS:2:NEEDS_253"
        in off_evidence.evidence_warnings
    )


# ---------------------------------------------------------------------------
# CLI parser admission flag
# ---------------------------------------------------------------------------


def test_review_cli_accepts_admission_flag_and_defaults_false(
    tmp_path, capsys, monkeypatch
):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    ledger, snapshot, evidence = readiness.synthetic_demo_fixture()
    report = readiness.run_review(
        ledger,
        snapshot,
        evidence,
        request_time=evidence.request_time,
        recheck=lambda: (snapshot, evidence),
    )
    captured: list[dict[str, object]] = []

    def fake_review(*_args, **kwargs):
        captured.append(dict(kwargs))
        return {
            "report": report,
            "ledger_loaded": True,
            "record_status": "REVIEW_RECORDED",
            "warnings": [],
        }

    monkeypatch.setattr(readiness, "run_private_review", fake_review)
    output = tmp_path / "cache" / "swing-trading-ai-assistant" / "tmp" / "p16b-cli"
    assert (
        readiness.main(
            [
                "review",
                "--data-root",
                str(tmp_path),
                "--output",
                str(output),
            ]
        )
        == 0
    )
    assert captured[-1].get("admit_recovered_reference") is False
    capsys.readouterr()
    assert (
        readiness.main(
            [
                "review",
                "--data-root",
                str(tmp_path),
                "--admit-recovered-reference",
                "--output",
                str(output / "admitted"),
            ]
        )
        == 0
    )
    assert captured[-1].get("admit_recovered_reference") is True
    capsys.readouterr()
    with pytest.raises(SystemExit) as exc_info:
        readiness.main(["demo", "--admit-recovered-reference"])
    assert exc_info.value.code == 2
