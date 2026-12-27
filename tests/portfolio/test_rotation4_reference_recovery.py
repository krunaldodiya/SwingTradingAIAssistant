from __future__ import annotations

import ast
import copy
import hashlib
import inspect
import json
import os
import stat
import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "research" / "rotation_challenger"))

import delivery_selective_preview as preview  # noqa: E402
import delivery_selective_reference as reference  # noqa: E402
import rotation4_readiness as readiness  # noqa: E402
import rotation4_reference_recovery as recovery  # noqa: E402

CAPITAL = 1_000_000
ROW_COUNT = 300
BOUNDARY_INDEX = 252
CAPTURE_REL = Path("reports") / "selective-notice-cases-v1"
START_DATE = date(2025, 1, 1)
FIRST_DATE = START_DATE.isoformat()
NAN = float("nan")
INF = float("inf")

TOP_KEYS = {
    "schema",
    "source_manifest_sha256",
    "end_session",
    "profiles",
    "research_only",
    "live_readiness_admitted",
}
PROFILE_KEYS = {
    "extra_bps",
    "modeled_cost_bps",
    "source_account_sha256",
    "historical_nav_sha256",
    "sessions",
    "closes",
    "return_sessions",
    "returns",
    "volatility",
    "decisions_verified",
    "decision_counts",
    "recovered_digest",
}
CLI_SUMMARY_KEYS = {
    "status",
    "schema",
    "end_session",
    "profiles",
}
CLI_PROFILE_KEYS = {
    "extra_bps",
    "modeled_cost_bps",
    "close_count",
    "return_count",
    "volatility",
    "decisions_verified",
    "decision_counts",
    "recovered_digest",
    "source_account_sha256",
    "historical_nav_sha256",
}


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _json_bytes(payload: object) -> bytes:
    return json.dumps(payload, separators=(",", ":"), allow_nan=False).encode()


def _lenient_json_bytes(payload: object) -> bytes:
    return json.dumps(payload, separators=(",", ":")).encode()


def _dates(count: int = ROW_COUNT) -> list[str]:
    return [(START_DATE + timedelta(days=i)).isoformat() for i in range(count)]


def _nav_series(extra: int, count: int = ROW_COUNT) -> list[float]:
    nav = float(CAPITAL)
    drag = 0.00001 * (extra // 25)
    values: list[float] = []
    for step in range(1, count + 1):
        if step <= 230:
            amplitude = 0.002
        elif step <= 252:
            amplitude = 0.0005
        elif step <= 268:
            amplitude = 0.02
        else:
            amplitude = 0.0005
        change = (amplitude if step % 2 else -amplitude) - drag
        nav *= 1.0 + change
        values.append(nav)
    return values


def _edit(target: object, path: tuple[object, ...], action: str, value: object) -> None:
    cursor = target
    for key in path[:-1]:
        cursor = cursor[key]
    last = path[-1]
    if action == "set":
        cursor[last] = value
    elif action == "del":
        del cursor[last]
    elif action == "reorder":
        assert isinstance(cursor, dict)
        items = list(cursor[last].items())
        cursor[last].clear()
        cursor[last].update(reversed(items))
    else:
        raise AssertionError(action)


def _assert_error(code: str, root: Path, **kwargs: object) -> None:
    with pytest.raises(recovery.ReferenceRecoveryError) as exc_info:
        recovery.recover_reference_history(root, **kwargs)
    error = exc_info.value
    assert error.code == code
    assert str(error) == code
    assert code in recovery.ERROR_CODES


def _expected_digest(
    extra: int,
    sessions: list[str],
    closes: list[float],
    return_sessions: list[str],
    returns: list[float],
) -> str:
    payload = {
        "extra_bps": extra,
        "sessions": sessions,
        "closes": closes,
        "return_sessions": return_sessions,
        "returns": returns,
    }
    raw = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()
    return _sha(raw)


def _causal_states(capital: float, navs: list[float]) -> list[str | None]:
    values = [float(capital), *(float(value) for value in navs)]
    states: list[str | None] = []
    for index in range(len(navs)):
        position = index + 1
        start = max(0, position - 252)
        states.append(
            reference.volatility(values[start], values[start + 1 : position + 1])
        )
    return states


def _expected_decisions(
    capital: float, rows: list[list[object]]
) -> tuple[list[str | None], dict[str, int]]:
    batch = preview.model.vol.classifications(rows, float(capital))
    causal = _causal_states(capital, [float(row[1]) for row in rows])
    assert causal == batch
    counts = {
        "warmup": sum(state is None for state in batch),
        "calm": batch.count("calm"),
        "elevated": batch.count("elevated"),
    }
    return batch, counts


def _expected_window(
    extra: int, synthetic: SyntheticFixture, end_session: str
) -> dict[str, object]:
    index = synthetic.dates.index(end_session)
    rows = synthetic.docs[extra]["records"]["daily"][: index + 1]
    sessions = [row[0] for row in rows[-253:]]
    closes = [float(row[1]) for row in rows[-253:]]
    return_sessions = sessions[1:]
    returns = [closes[i] / closes[i - 1] - 1.0 for i in range(1, len(closes))]
    _, counts = _expected_decisions(float(CAPITAL), rows)
    full_rows = synthetic.docs[extra]["records"]["daily"]
    nav_sha = preview.digest([float(CAPITAL), *(float(row[1]) for row in full_rows)])
    return {
        "extra_bps": extra,
        "modeled_cost_bps": recovery.EXTRA_TO_MODELED_COST_BPS[extra],
        "source_account_sha256": _sha(synthetic.account_path(extra).read_bytes()),
        "historical_nav_sha256": nav_sha,
        "sessions": sessions,
        "closes": closes,
        "return_sessions": return_sessions,
        "returns": returns,
        "volatility": reference.volatility(closes[0], closes[1:]),
        "decisions_verified": len(rows),
        "decision_counts": counts,
        "recovered_digest": _expected_digest(
            extra, sessions, closes, return_sessions, returns
        ),
    }


def _window_snapshot(result: dict[str, object]) -> dict[str, object]:
    profiles: dict[str, dict[str, object]] = {}
    for key in ("0", "25"):
        profile = result["profiles"][key]
        profiles[key] = {
            name: profile[name]
            for name in (
                "sessions",
                "closes",
                "return_sessions",
                "returns",
                "volatility",
                "decisions_verified",
                "decision_counts",
                "recovered_digest",
            )
        }
    return {"end_session": result["end_session"], "profiles": profiles}


def _invoke_main(argv: list[str], monkeypatch: pytest.MonkeyPatch) -> int:
    monkeypatch.setattr(sys, "argv", ["rotation4_reference_recovery", *argv])
    parameters = list(inspect.signature(recovery.main).parameters.values())
    if not parameters:
        return recovery.main()
    first = parameters[0]
    if first.kind in (
        inspect.Parameter.POSITIONAL_ONLY,
        inspect.Parameter.POSITIONAL_OR_KEYWORD,
    ):
        return recovery.main(argv)
    return recovery.main(argv=argv)


def _snapshot_tree(base: Path) -> dict[str, tuple[object, ...]]:
    snapshot: dict[str, tuple[object, ...]] = {}
    for path in sorted(base.rglob("*")):
        info = path.lstat()
        relative = str(path.relative_to(base))
        if path.is_symlink():
            kind = "link"
            digest = None
        elif path.is_dir():
            kind = "dir"
            digest = None
        elif path.is_file():
            kind = "file"
            digest = _sha(path.read_bytes())
        else:
            kind = "other"
            digest = None
        snapshot[relative] = (
            kind,
            stat.S_IMODE(info.st_mode),
            info.st_size,
            info.st_mtime_ns,
            digest,
        )
    return snapshot


class SyntheticFixture:
    def __init__(
        self,
        base: Path,
        monkeypatch: pytest.MonkeyPatch,
        *,
        dates: list[str] | None = None,
        navs_by_extra: dict[int, list[float]] | None = None,
    ) -> None:
        self.base = base
        self.monkeypatch = monkeypatch
        self.base.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.root = self.base / "data"
        self.manifest_dir = self.base / "manifests"
        for path in (
            self.root,
            self.root / "reports",
            self.root / CAPTURE_REL,
            self.root / CAPTURE_REL / "0",
            self.root / CAPTURE_REL / "25",
            self.manifest_dir,
        ):
            path.mkdir(mode=0o700)
            path.chmod(0o700)
        self.dates = list(dates) if dates is not None else _dates()
        navs = (
            dict(navs_by_extra)
            if navs_by_extra is not None
            else {0: _nav_series(0), 25: _nav_series(25)}
        )
        self.runner = "a" * 64
        self.handoff = "b" * 64
        self.marked = {0: 0, 25: 0}
        self.trial_path = self.manifest_dir / "delivery_notice_trial_synthetic.json"
        self.capture_path = (
            self.manifest_dir / "delivery_selective_cases_synthetic.json"
        )
        self.trial_nav_override: dict[int, str] = {}
        self.manifest_cases: dict[int, int] = {}
        self.docs: dict[int, dict] = {}
        self.account_sha: dict[int, str] = {}
        self.nav_digests: dict[int, str] = {}
        for extra in (0, 25):
            values = [float(value) for value in navs[extra]]
            daily = [
                [day, value, 0, 0, "sideways"]
                for day, value in zip(self.dates, values, strict=True)
            ]
            self.nav_digests[extra] = preview.digest([float(CAPITAL), *values])
            self.docs[extra] = {
                "records": {
                    "extra": extra,
                    "capital": CAPITAL,
                    "daily": daily,
                    "cases": [{"session": day} for day in self.dates[:-1]],
                    "flags": dict.fromkeys(self.dates, False),
                },
                "runner": self.runner,
                "source": "",
            }
            self.manifest_cases[extra] = len(self.dates) - 1
        trial_doc = {
            "results": [
                {
                    "extra": extra,
                    "daily": {
                        "extra_round_trip_bps": extra,
                        "status": "VERIFIED",
                        "nav_sha256": self.nav_digests[extra],
                    },
                }
                for extra in (0, 25)
            ]
        }
        trial_bytes = _json_bytes(trial_doc)
        self.trial_path.write_bytes(trial_bytes)
        self.trial_sha = _sha(trial_bytes)
        for extra in (0, 25):
            self.docs[extra]["source"] = self.trial_sha
            self.write_account(extra, self.docs[extra])
        capture_doc = {
            "runner": self.runner,
            "handoff": self.handoff,
            "source": self.trial_sha,
            "results": [
                {
                    "extra": extra,
                    "private": self.account_sha[extra],
                    "cases": self.manifest_cases[extra],
                    "marked": self.marked[extra],
                }
                for extra in (0, 25)
            ],
        }
        capture_bytes = _json_bytes(capture_doc)
        self.capture_path.write_bytes(capture_bytes)
        self.capture_sha = _sha(capture_bytes)
        self.trial_doc = trial_doc
        self.capture_doc = capture_doc
        self._patch_constants()

    def _patch_constants(self) -> None:
        self.monkeypatch.setattr(recovery, "CAPTURE_MANIFEST", self.capture_path)
        self.monkeypatch.setattr(recovery, "CAPTURE_MANIFEST_SHA256", self.capture_sha)
        self.monkeypatch.setattr(recovery, "NOTICE_TRIAL_MANIFEST", self.trial_path)
        self.monkeypatch.setattr(recovery, "NOTICE_TRIAL_SHA256", self.trial_sha)

    def account_path(self, extra: int) -> Path:
        return self.root / CAPTURE_REL / str(extra) / "accounts.json"

    def write_account(self, extra: int, doc: dict) -> None:
        self.docs[extra] = doc
        self.write_account_raw(extra, _json_bytes(doc))

    def write_account_raw(self, extra: int, raw: bytes) -> None:
        path = self.account_path(extra)
        path.write_bytes(raw)
        path.chmod(0o600)
        self.account_sha[extra] = _sha(raw)

    def _doc_nav_digest(self, extra: int) -> str:
        doc = self.docs[extra]
        try:
            daily = doc["records"]["daily"]
            payload = [float(CAPITAL), *(float(row[1]) for row in daily)]
            return preview.digest(payload)
        except (KeyError, IndexError, OverflowError, TypeError, ValueError):
            return self.nav_digests[extra]

    def sync_manifests(self) -> None:
        old_trial_sha = self.trial_sha
        trial_results = []
        for extra in (0, 25):
            nav_sha = self.trial_nav_override.get(extra)
            if nav_sha is None:
                nav_sha = self._doc_nav_digest(extra)
                self.nav_digests[extra] = nav_sha
            trial_results.append(
                {
                    "extra": extra,
                    "daily": {
                        "extra_round_trip_bps": extra,
                        "status": "VERIFIED",
                        "nav_sha256": nav_sha,
                    },
                }
            )
        trial_doc = {"results": trial_results}
        trial_bytes = _json_bytes(trial_doc)
        self.trial_path.write_bytes(trial_bytes)
        self.trial_sha = _sha(trial_bytes)
        if self.trial_sha != old_trial_sha:
            for extra in (0, 25):
                doc = self.docs[extra]
                doc["source"] = self.trial_sha
                self.write_account(extra, doc)
        capture_results = []
        for extra in (0, 25):
            raw = self.account_path(extra).read_bytes()
            self.account_sha[extra] = _sha(raw)
            capture_results.append(
                {
                    "extra": extra,
                    "private": self.account_sha[extra],
                    "cases": self.manifest_cases[extra],
                    "marked": self.marked[extra],
                }
            )
        capture_doc = {
            "runner": self.runner,
            "handoff": self.handoff,
            "source": self.trial_sha,
            "results": capture_results,
        }
        capture_bytes = _json_bytes(capture_doc)
        self.capture_path.write_bytes(capture_bytes)
        self.capture_sha = _sha(capture_bytes)
        self.trial_doc = trial_doc
        self.capture_doc = capture_doc
        self._patch_constants()

    def write_capture_raw(self, raw: bytes) -> None:
        self.capture_path.write_bytes(raw)
        self.capture_sha = _sha(raw)
        self.monkeypatch.setattr(recovery, "CAPTURE_MANIFEST_SHA256", self.capture_sha)

    def write_trial_raw(self, raw: bytes) -> None:
        self.trial_path.write_bytes(raw)
        self.trial_sha = _sha(raw)
        capture_doc = {**self.capture_doc, "source": self.trial_sha}
        capture_bytes = _json_bytes(capture_doc)
        self.capture_path.write_bytes(capture_bytes)
        self.capture_doc = capture_doc
        self.capture_sha = _sha(capture_bytes)
        self._patch_constants()


@pytest.fixture
def synthetic(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> SyntheticFixture:
    return SyntheticFixture(tmp_path, monkeypatch)


def test_frozen_constants_and_error_type() -> None:
    assert recovery.SCHEMA == "rotation4-reference-recovery@v1"
    assert recovery.WINDOW_CLOSES == 253
    assert recovery.WINDOW_RETURNS == 252
    assert recovery.EXTRA_TO_MODELED_COST_BPS == {0: 25, 25: 50}
    assert (
        recovery.CAPTURE_MANIFEST_SHA256
        == "78de898ef8ca8c7fdde08589b8764001d9e651bf908c3eaa06f152324867e2d0"
    )
    assert (
        recovery.NOTICE_TRIAL_SHA256
        == "24febea89b582f9cff1a375268e3d4de72b7c9552556320814452e7d3750a824"
    )
    assert Path("reports") / "selective-notice-cases-v1" == recovery.CAPTURE_DIRECTORY
    assert recovery.MAX_CAPTURE_BYTES == 64 * 1024 * 1024
    assert {
        "REFERENCE_RECOVERY_ROOT_INVALID",
        "REFERENCE_RECOVERY_MANIFEST_INVALID",
        "REFERENCE_RECOVERY_CAPTURE_MISSING",
        "REFERENCE_RECOVERY_CAPTURE_UNSAFE",
        "REFERENCE_RECOVERY_CAPTURE_TOO_LARGE",
        "REFERENCE_RECOVERY_CAPTURE_DIGEST_MISMATCH",
        "REFERENCE_RECOVERY_CAPTURE_INVALID",
        "REFERENCE_RECOVERY_WINDOW_INVALID",
        "REFERENCE_RECOVERY_DECISION_MISMATCH",
        "REFERENCE_RECOVERY_FAILED",
    } == recovery.ERROR_CODES
    module_dir = Path(recovery.__file__).resolve().parent
    assert Path(recovery.CAPTURE_MANIFEST).resolve() == (
        module_dir / "delivery_selective_cases_v1.json"
    )
    assert Path(recovery.NOTICE_TRIAL_MANIFEST).resolve() == (
        module_dir / "delivery_notice_trial_v1.json"
    )
    assert issubclass(recovery.ReferenceRecoveryError, ValueError)


@pytest.mark.parametrize(
    "scenario",
    [
        "capture-missing",
        "trial-missing",
        "capture-directory",
        "trial-directory",
        "capture-sha",
        "trial-sha",
    ],
)
def test_manifest_file_and_pinned_hash_failures(
    synthetic: SyntheticFixture,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    scenario: str,
) -> None:
    if scenario == "capture-missing":
        monkeypatch.setattr(
            recovery, "CAPTURE_MANIFEST", tmp_path / "missing-capture.json"
        )
    elif scenario == "trial-missing":
        monkeypatch.setattr(
            recovery, "NOTICE_TRIAL_MANIFEST", tmp_path / "missing-trial.json"
        )
    elif scenario == "capture-directory":
        monkeypatch.setattr(recovery, "CAPTURE_MANIFEST", tmp_path)
    elif scenario == "trial-directory":
        monkeypatch.setattr(recovery, "NOTICE_TRIAL_MANIFEST", tmp_path)
    elif scenario == "capture-sha":
        monkeypatch.setattr(recovery, "CAPTURE_MANIFEST_SHA256", "0" * 64)
    else:
        monkeypatch.setattr(recovery, "NOTICE_TRIAL_SHA256", "0" * 64)
    _assert_error("REFERENCE_RECOVERY_MANIFEST_INVALID", synthetic.root)


@pytest.mark.parametrize("target", ["capture", "trial"])
@pytest.mark.parametrize("kind", ["malformed", "invalid-utf8", "duplicate"])
def test_manifest_strict_json_rejected(
    synthetic: SyntheticFixture, target: str, kind: str
) -> None:
    if target == "capture":
        base = _json_bytes(synthetic.capture_doc)
    else:
        base = _json_bytes(synthetic.trial_doc)
    if kind == "malformed":
        raw = b"{"
    elif kind == "invalid-utf8":
        raw = b"\xff\xfe"
    elif target == "capture":
        raw = base[:-1] + b',"source":"' + synthetic.trial_sha.encode() + b'"}'
    else:
        raw = (
            base[:-1]
            + b',"results":'
            + _json_bytes(synthetic.trial_doc["results"])
            + b"}"
        )
    if target == "capture":
        synthetic.write_capture_raw(raw)
    else:
        synthetic.write_trial_raw(raw)
    _assert_error("REFERENCE_RECOVERY_MANIFEST_INVALID", synthetic.root)


CAPTURE_MANIFEST_EDITS = [
    pytest.param(("handoff",), "del", None, id="missing-handoff"),
    pytest.param(("unexpected",), "set", True, id="extra-top-key"),
    pytest.param(("source",), "set", "0" * 64, id="source-mismatch"),
    pytest.param(("runner",), "set", "A" * 64, id="runner-uppercase"),
    pytest.param(("runner",), "set", "a" * 63, id="runner-short"),
    pytest.param(("runner",), "set", "g" * 64, id="runner-nonhex"),
    pytest.param(("runner",), "set", None, id="runner-null"),
    pytest.param(("handoff",), "set", "A" * 64, id="handoff-uppercase"),
    pytest.param(("results",), "set", {}, id="results-not-list"),
    pytest.param(("results",), "set", [], id="results-empty"),
    pytest.param(("results", 0), "del", None, id="results-one"),
    pytest.param(("results", 0), "set", "x", id="result-not-dict"),
    pytest.param(("results", 0, "extra"), "del", None, id="missing-extra"),
    pytest.param(("results", 0, "unexpected"), "set", 1, id="extra-result-key"),
    pytest.param(("results", 0, "extra"), "set", 25, id="duplicate-extra"),
    pytest.param(("results", 0, "extra"), "set", 50, id="wrong-extra"),
    pytest.param(("results", 0, "extra"), "set", True, id="extra-bool"),
    pytest.param(("results", 0, "extra"), "set", 0.0, id="extra-float"),
    pytest.param(("results", 0, "extra"), "set", "0", id="extra-string"),
    pytest.param(("results", 0, "cases"), "set", -1, id="cases-negative"),
    pytest.param(("results", 0, "cases"), "set", True, id="cases-bool"),
    pytest.param(("results", 0, "cases"), "set", 1.5, id="cases-float"),
    pytest.param(("results", 0, "marked"), "set", -1, id="marked-negative"),
    pytest.param(("results", 0, "marked"), "set", False, id="marked-bool"),
    pytest.param(("results", 0, "private"), "set", "A" * 64, id="private-upper"),
    pytest.param(("results", 0, "private"), "set", "a" * 63, id="private-short"),
    pytest.param(("results", 0, "private"), "set", 5, id="private-int"),
    pytest.param(("results", 0, "marked"), "set", NAN, id="nan-marked"),
    pytest.param(("results", 0, "marked"), "set", INF, id="infinity-marked"),
]


@pytest.mark.parametrize(("path", "action", "value"), CAPTURE_MANIFEST_EDITS)
def test_capture_manifest_schema_rejected(
    synthetic: SyntheticFixture,
    path: tuple[object, ...],
    action: str,
    value: object,
) -> None:
    doc = copy.deepcopy(synthetic.capture_doc)
    _edit(doc, path, action, value)
    synthetic.write_capture_raw(_lenient_json_bytes(doc))
    _assert_error("REFERENCE_RECOVERY_MANIFEST_INVALID", synthetic.root)


TRIAL_MANIFEST_EDITS = [
    pytest.param(("results",), "del", None, id="missing-results"),
    pytest.param(("results",), "set", {}, id="results-not-list"),
    pytest.param(("results",), "set", [], id="results-empty"),
    pytest.param(("results", 0), "del", None, id="results-one"),
    pytest.param(("results", 0), "set", [], id="result-not-dict"),
    pytest.param(("results", 0, "extra"), "del", None, id="missing-extra"),
    pytest.param(("results", 0, "extra"), "set", 25, id="duplicate-extra"),
    pytest.param(("results", 0, "extra"), "set", 50, id="wrong-extra"),
    pytest.param(("results", 0, "extra"), "set", False, id="extra-bool"),
    pytest.param(("results", 0, "extra"), "set", 0.0, id="extra-float"),
    pytest.param(("results", 0, "daily"), "del", None, id="missing-daily"),
    pytest.param(("results", 0, "daily"), "set", [], id="daily-not-dict"),
    pytest.param(
        ("results", 0, "daily", "extra_round_trip_bps"),
        "del",
        None,
        id="missing-daily-extra",
    ),
    pytest.param(
        ("results", 0, "daily", "extra_round_trip_bps"),
        "set",
        25,
        id="daily-extra-mismatch",
    ),
    pytest.param(("results", 0, "daily", "status"), "del", None, id="missing-status"),
    pytest.param(
        ("results", 0, "daily", "status"),
        "set",
        "FAILED",
        id="status-not-verified",
    ),
    pytest.param(
        ("results", 0, "daily", "status"),
        "set",
        "verified",
        id="status-case",
    ),
    pytest.param(("results", 0, "daily", "nav_sha256"), "del", None, id="missing-nav"),
    pytest.param(
        ("results", 0, "daily", "nav_sha256"),
        "set",
        "A" * 64,
        id="nav-uppercase",
    ),
    pytest.param(
        ("results", 0, "daily", "nav_sha256"),
        "set",
        "a" * 63,
        id="nav-short",
    ),
    pytest.param(("results", 0, "daily", "nav_sha256"), "set", None, id="nav-null"),
    pytest.param(
        ("results", 0, "daily", "extra_round_trip_bps"),
        "set",
        NAN,
        id="nan-daily-extra",
    ),
    pytest.param(
        ("results", 0, "daily", "extra_round_trip_bps"),
        "set",
        False,
        id="daily-extra-bool",
    ),
    pytest.param(
        ("results", 0, "daily", "extra_round_trip_bps"),
        "set",
        0.0,
        id="daily-extra-float",
    ),
    pytest.param(
        ("results", 1, "daily", "extra_round_trip_bps"),
        "set",
        25.0,
        id="daily-extra-25-float",
    ),
]


@pytest.mark.parametrize(("path", "action", "value"), TRIAL_MANIFEST_EDITS)
def test_trial_manifest_schema_rejected(
    synthetic: SyntheticFixture,
    path: tuple[object, ...],
    action: str,
    value: object,
) -> None:
    doc = copy.deepcopy(synthetic.trial_doc)
    _edit(doc, path, action, value)
    synthetic.write_trial_raw(_lenient_json_bytes(doc))
    _assert_error("REFERENCE_RECOVERY_MANIFEST_INVALID", synthetic.root)


def test_root_missing_symlink_nondir_and_permission_bits_rejected(
    synthetic: SyntheticFixture, tmp_path: Path
) -> None:
    missing = tmp_path / "absent-root"
    _assert_error("REFERENCE_RECOVERY_ROOT_INVALID", missing)
    file_root = tmp_path / "file-root"
    file_root.write_bytes(b"not a directory")
    file_root.chmod(0o700)
    _assert_error("REFERENCE_RECOVERY_ROOT_INVALID", file_root)
    real_root = tmp_path / "real-root"
    synthetic.root.rename(real_root)
    synthetic.root.symlink_to(real_root, target_is_directory=True)
    _assert_error("REFERENCE_RECOVERY_ROOT_INVALID", synthetic.root)
    synthetic.root.unlink()
    real_root.rename(synthetic.root)
    for mode in (0o750, 0o705, 0o755):
        synthetic.root.chmod(mode)
        _assert_error("REFERENCE_RECOVERY_ROOT_INVALID", synthetic.root)
    synthetic.root.chmod(0o700)


@pytest.mark.parametrize(
    "relative",
    [
        pytest.param(Path("reports"), id="reports"),
        pytest.param(CAPTURE_REL, id="capture-directory"),
        pytest.param(CAPTURE_REL / "0", id="profile-0-directory"),
        pytest.param(CAPTURE_REL / "25", id="profile-25-directory"),
        pytest.param(CAPTURE_REL / "0" / "accounts.json", id="profile-0-file"),
        pytest.param(CAPTURE_REL / "25" / "accounts.json", id="profile-25-file"),
    ],
)
def test_missing_capture_component_rejected(
    synthetic: SyntheticFixture, relative: Path
) -> None:
    path = synthetic.root / relative
    if path.is_dir():
        path.rename(synthetic.base / "removed-component")
    else:
        path.unlink()
    _assert_error("REFERENCE_RECOVERY_CAPTURE_MISSING", synthetic.root)


def _symlink_dir_case(synthetic: SyntheticFixture, tmp_path: Path) -> None:
    source = synthetic.account_path(0).parent
    target = tmp_path / "real-extra-0"
    source.rename(target)
    source.symlink_to(target, target_is_directory=True)


def _symlink_file_case(synthetic: SyntheticFixture, tmp_path: Path) -> None:
    path = synthetic.account_path(0)
    target = tmp_path / "real-accounts.json"
    target.write_bytes(path.read_bytes())
    target.chmod(0o600)
    path.unlink()
    path.symlink_to(target)


def _fifo_case(synthetic: SyntheticFixture, _tmp_path: Path) -> None:
    path = synthetic.account_path(0)
    path.unlink()
    os.mkfifo(path, 0o600)
    path.chmod(0o600)


def _directory_at_file_case(synthetic: SyntheticFixture, _tmp_path: Path) -> None:
    path = synthetic.account_path(0)
    path.unlink()
    path.mkdir(mode=0o700)
    path.chmod(0o700)


def _hardlink_case(synthetic: SyntheticFixture, tmp_path: Path) -> None:
    os.link(synthetic.account_path(0), tmp_path / "accounts-hardlink")


def _chmod_file_case(mode: int):
    def mutate(synthetic: SyntheticFixture, _tmp_path: Path) -> None:
        synthetic.account_path(0).chmod(mode)

    return mutate


def _chmod_dir_case(relative: Path, mode: int):
    def mutate(synthetic: SyntheticFixture, _tmp_path: Path) -> None:
        (synthetic.root / relative).chmod(mode)

    return mutate


def _wrong_type_component_case(synthetic: SyntheticFixture, tmp_path: Path) -> None:
    source = synthetic.root / CAPTURE_REL / "25"
    source.rename(tmp_path / "real-extra-25")
    source.write_bytes(b"not a directory")
    source.chmod(0o600)


@pytest.mark.parametrize(
    "mutate",
    [
        pytest.param(_symlink_dir_case, id="symlink-directory"),
        pytest.param(_symlink_file_case, id="symlink-file"),
        pytest.param(_fifo_case, id="fifo"),
        pytest.param(_directory_at_file_case, id="directory-at-file"),
        pytest.param(_hardlink_case, id="hardlink-nlink-2"),
        pytest.param(_chmod_file_case(0o644), id="file-mode-0644"),
        pytest.param(_chmod_file_case(0o660), id="file-mode-0660"),
        pytest.param(_chmod_file_case(0o640), id="file-mode-0640"),
        pytest.param(_chmod_file_case(0o400), id="file-mode-0400"),
        pytest.param(
            _chmod_dir_case(Path("reports"), 0o750),
            id="reports-group-bits",
        ),
        pytest.param(
            _chmod_dir_case(CAPTURE_REL, 0o705),
            id="capture-dir-other-bits",
        ),
        pytest.param(
            _chmod_dir_case(CAPTURE_REL / "0", 0o750),
            id="profile-dir-group-bits",
        ),
        pytest.param(_wrong_type_component_case, id="file-as-private-directory"),
    ],
)
def test_unsafe_capture_path_rejected(
    synthetic: SyntheticFixture, tmp_path: Path, mutate
) -> None:
    mutate(synthetic, tmp_path)
    _assert_error("REFERENCE_RECOVERY_CAPTURE_UNSAFE", synthetic.root)


def test_capture_size_bound_exceeded_rejected(
    synthetic: SyntheticFixture,
) -> None:
    path = synthetic.account_path(0)
    os.truncate(path, recovery.MAX_CAPTURE_BYTES + 1)
    _assert_error("REFERENCE_RECOVERY_CAPTURE_TOO_LARGE", synthetic.root)


def test_capture_file_digest_mismatch_rejected(
    synthetic: SyntheticFixture,
) -> None:
    path = synthetic.account_path(0)
    path.write_bytes(path.read_bytes() + b"\n")
    path.chmod(0o600)
    _assert_error("REFERENCE_RECOVERY_CAPTURE_DIGEST_MISMATCH", synthetic.root)


def test_manifest_private_digest_mismatch_rejected(
    synthetic: SyntheticFixture,
) -> None:
    doc = copy.deepcopy(synthetic.capture_doc)
    doc["results"][0]["private"] = "f" * 64
    synthetic.write_capture_raw(_json_bytes(doc))
    _assert_error("REFERENCE_RECOVERY_CAPTURE_DIGEST_MISMATCH", synthetic.root)


ACCOUNT_EDITS = [
    pytest.param(("runner",), "del", None, id="missing-runner"),
    pytest.param(("source",), "del", None, id="missing-source"),
    pytest.param(("records",), "del", None, id="missing-records"),
    pytest.param(("records",), "set", [], id="records-not-dict"),
    pytest.param(("unexpected",), "set", 1, id="extra-top-key"),
    pytest.param(("runner",), "set", "0" * 64, id="runner-mismatch"),
    pytest.param(("source",), "set", "0" * 64, id="source-mismatch"),
    pytest.param(("records", "unexpected"), "set", 1, id="records-extra-key"),
    pytest.param(("records", "flags"), "del", None, id="missing-flags"),
    pytest.param(("records", "flags"), "set", [], id="flags-not-dict"),
    pytest.param(("records", "capital"), "set", 999_999, id="capital-wrong"),
    pytest.param(("records", "capital"), "set", True, id="capital-bool"),
    pytest.param(("records", "capital"), "set", "1000000", id="capital-string"),
    pytest.param(("records", "extra"), "set", 25, id="extra-mismatch"),
    pytest.param(("records", "extra"), "set", False, id="extra-bool"),
    pytest.param(("records", "daily"), "del", None, id="missing-daily"),
    pytest.param(("records", "daily"), "set", [], id="empty-daily"),
    pytest.param(
        ("records", "daily", 0),
        "set",
        [FIRST_DATE, 100.0],
        id="short-row",
    ),
    pytest.param(("records", "daily", 0, 2), "set", 0.5, id="cash-float"),
    pytest.param(("records", "daily", 0, 3), "set", True, id="third-field-bool"),
    pytest.param(("records", "daily", 0, 4), "set", 7, id="regime-nonstring"),
    pytest.param(("records", "daily", 0, 4), "set", "", id="regime-empty"),
    pytest.param(
        ("records", "daily", 0, 0),
        "set",
        "20250101",
        id="date-noncanonical-basic",
    ),
    pytest.param(("records", "daily", 0, 0), "set", "2025-02-30", id="date-invalid"),
    pytest.param(
        ("records", "daily", 1, 0),
        "set",
        FIRST_DATE,
        id="date-not-increasing",
    ),
    pytest.param(("records", "daily", 0, 1), "set", 0, id="nav-zero"),
    pytest.param(("records", "daily", 0, 1), "set", -1.0, id="nav-negative"),
    pytest.param(("records", "daily", 0, 1), "set", True, id="nav-bool"),
    pytest.param(("records", "daily", 0, 1), "set", "100", id="nav-string"),
    pytest.param(("records", "flags"), "reorder", None, id="flags-order"),
    pytest.param(("records", "flags", FIRST_DATE), "del", None, id="flags-short"),
    pytest.param(
        ("records", "flags", "2030-01-01"),
        "set",
        True,
        id="flags-extra-date",
    ),
    pytest.param(("records", "flags", FIRST_DATE), "set", 0, id="flags-nonbool"),
    pytest.param(("records", "cases"), "set", {}, id="cases-not-list"),
    pytest.param(("records", "cases", 0), "del", None, id="cases-short"),
]


@pytest.mark.parametrize(("path", "action", "value"), ACCOUNT_EDITS)
def test_account_schema_and_value_failures_rejected(
    synthetic: SyntheticFixture,
    path: tuple[object, ...],
    action: str,
    value: object,
) -> None:
    doc = copy.deepcopy(synthetic.docs[0])
    _edit(doc, path, action, value)
    synthetic.write_account(0, doc)
    synthetic.sync_manifests()
    _assert_error("REFERENCE_RECOVERY_CAPTURE_INVALID", synthetic.root)


@pytest.mark.parametrize(
    "kind",
    [
        "malformed",
        "invalid-utf8",
        "duplicate-keys",
        "nan",
        "infinity",
        "overflow-infinity",
        "top-level-list",
    ],
)
def test_account_strict_json_and_nonfinite_rejected(
    synthetic: SyntheticFixture, kind: str
) -> None:
    doc = synthetic.docs[0]
    if kind == "malformed":
        raw = b"{"
    elif kind == "invalid-utf8":
        raw = b"\xff\xfe"
    elif kind == "duplicate-keys":
        base = _json_bytes(doc)
        raw = base[:-1] + b',"runner":"' + synthetic.runner.encode() + b'"}'
    elif kind in {"nan", "infinity"}:
        bad = copy.deepcopy(doc)
        bad["records"]["daily"][0][1] = NAN if kind == "nan" else INF
        raw = _lenient_json_bytes(bad)
    elif kind == "overflow-infinity":
        bad = copy.deepcopy(doc)
        bad["records"]["daily"][0][1] = "__NAV__"
        raw = _json_bytes(bad).replace(b'"__NAV__"', b"1e400", 1)
    else:
        raw = b"[]"
    synthetic.write_account_raw(0, raw)
    synthetic.sync_manifests()
    _assert_error("REFERENCE_RECOVERY_CAPTURE_INVALID", synthetic.root)


def test_account_manifest_cases_mismatch_rejected(
    synthetic: SyntheticFixture,
) -> None:
    synthetic.manifest_cases[0] = len(synthetic.docs[0]["records"]["cases"]) + 1
    synthetic.sync_manifests()
    _assert_error("REFERENCE_RECOVERY_CAPTURE_INVALID", synthetic.root)


def test_account_daily_shorter_than_253_rejected(
    synthetic: SyntheticFixture,
) -> None:
    doc = synthetic.docs[0]
    rows = doc["records"]["daily"][:252]
    days = [row[0] for row in rows]
    doc["records"]["daily"] = rows
    doc["records"]["flags"] = dict.fromkeys(days, False)
    doc["records"]["cases"] = [{"session": day} for day in days[:-1]]
    synthetic.manifest_cases[0] = len(rows) - 1
    synthetic.write_account(0, doc)
    synthetic.sync_manifests()
    _assert_error("REFERENCE_RECOVERY_CAPTURE_INVALID", synthetic.root)


def test_account_nav_digest_mismatch_rejected(
    synthetic: SyntheticFixture,
) -> None:
    synthetic.trial_nav_override[0] = "f" * 64
    synthetic.sync_manifests()
    _assert_error("REFERENCE_RECOVERY_CAPTURE_INVALID", synthetic.root)


def test_profile_date_sequences_must_match(synthetic: SyntheticFixture) -> None:
    doc = synthetic.docs[25]
    rows = doc["records"]["daily"]
    last = date.fromisoformat(rows[-1][0]) + timedelta(days=1)
    rows[-1][0] = last.isoformat()
    doc["records"]["flags"] = dict.fromkeys([row[0] for row in rows], False)
    synthetic.write_account(25, doc)
    synthetic.sync_manifests()
    _assert_error("REFERENCE_RECOVERY_WINDOW_INVALID", synthetic.root)


def test_default_and_explicit_windows_exact_contract(
    synthetic: SyntheticFixture,
) -> None:
    default = recovery.recover_reference_history(synthetic.root)
    assert set(default) == TOP_KEYS
    assert default["schema"] == recovery.SCHEMA
    assert default["source_manifest_sha256"] == synthetic.capture_sha
    assert default["source_manifest_sha256"] == recovery.CAPTURE_MANIFEST_SHA256
    assert default["end_session"] == synthetic.dates[-1]
    assert default["research_only"] is True
    assert default["live_readiness_admitted"] is False
    assert list(default["profiles"]) == ["0", "25"]
    for key, extra in (("0", 0), ("25", 25)):
        profile = default["profiles"][key]
        assert set(profile) == PROFILE_KEYS
        assert profile == _expected_window(extra, synthetic, synthetic.dates[-1])

    boundary = synthetic.dates[BOUNDARY_INDEX]
    explicit = recovery.recover_reference_history(synthetic.root, end_session=boundary)
    assert explicit["end_session"] == boundary
    assert explicit["research_only"] is True
    assert explicit["live_readiness_admitted"] is False
    assert list(explicit["profiles"]) == ["0", "25"]
    for key, extra in (("0", 0), ("25", 25)):
        profile = explicit["profiles"][key]
        assert set(profile) == PROFILE_KEYS
        assert profile == _expected_window(extra, synthetic, boundary)
        assert profile["extra_bps"] == extra
        assert profile["modeled_cost_bps"] == (25 if extra == 0 else 50)
        assert (
            profile["modeled_cost_bps"] == (recovery.EXTRA_TO_MODELED_COST_BPS[extra])
        )
        assert profile["sessions"] == synthetic.dates[:253]
        assert len(profile["sessions"]) == 253
        assert len(profile["closes"]) == 253
        assert len(profile["return_sessions"]) == 252
        assert len(profile["returns"]) == 252
        assert profile["sessions"][-1] == boundary
        assert profile["return_sessions"][-1] == boundary


def test_end_session_invalid_values_rejected(
    synthetic: SyntheticFixture,
) -> None:
    boundary_day = synthetic.dates[BOUNDARY_INDEX]
    invalid = [
        synthetic.dates[0],
        synthetic.dates[BOUNDARY_INDEX - 1],
        "not-a-date",
        "20250910",
        f"{boundary_day}T00:00:00",
        "2030-01-01",
        "",
        f" {boundary_day}",
    ]
    for value in invalid:
        _assert_error(
            "REFERENCE_RECOVERY_WINDOW_INVALID",
            synthetic.root,
            end_session=value,
        )


def test_recovered_digest_deterministic_and_sensitive(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dates = _dates()
    navs0 = _nav_series(0)
    navs25 = _nav_series(25)
    base = SyntheticFixture(
        tmp_path / "digest-base",
        monkeypatch,
        dates=dates,
        navs_by_extra={0: navs0, 25: navs25},
    )
    end = dates[BOUNDARY_INDEX]
    first = recovery.recover_reference_history(base.root, end_session=end)
    second = recovery.recover_reference_history(base.root, end_session=end)
    assert first == second

    changed0 = list(navs0)
    changed25 = list(navs25)
    changed0[20] *= 1.01
    changed25[20] *= 1.01
    changed = SyntheticFixture(
        tmp_path / "digest-changed",
        monkeypatch,
        dates=dates,
        navs_by_extra={0: changed0, 25: changed25},
    )
    third = recovery.recover_reference_history(changed.root, end_session=end)
    for key in ("0", "25"):
        original_profile = first["profiles"][key]
        changed_profile = third["profiles"][key]
        assert changed_profile["closes"] != original_profile["closes"]
        assert changed_profile["returns"] != original_profile["returns"]
        assert (
            changed_profile["recovered_digest"] != original_profile["recovered_digest"]
        )
        assert (
            changed_profile["recovered_digest"]
            == (_expected_window(int(key), changed, end)["recovered_digest"])
        )


def test_causal_decisions_match_batch_classifier_and_reference(
    synthetic: SyntheticFixture,
) -> None:
    boundary = synthetic.dates[BOUNDARY_INDEX]
    result = recovery.recover_reference_history(synthetic.root, end_session=boundary)
    for key, extra in (("0", 0), ("25", 25)):
        rows = synthetic.docs[extra]["records"]["daily"][: BOUNDARY_INDEX + 1]
        batch = preview.model.vol.classifications(rows, float(CAPITAL))
        causal = _causal_states(CAPITAL, [row[1] for row in rows])
        assert causal == batch
        counts = {
            "warmup": sum(state is None for state in batch),
            "calm": batch.count("calm"),
            "elevated": batch.count("elevated"),
        }
        profile = result["profiles"][key]
        assert profile["decision_counts"] == counts
        assert profile["decisions_verified"] == len(rows) == 253
        assert sum(profile["decision_counts"].values()) == profile["decisions_verified"]
        assert profile["decision_counts"]["warmup"] == 251
        assert profile["decision_counts"]["calm"] > 0
        assert profile["decision_counts"]["elevated"] > 0
        closes = profile["closes"]
        assert profile["volatility"] == reference.volatility(closes[0], closes[1:])
        assert profile["volatility"] in {"calm", "elevated"}


def test_mutable_batch_classifier_mismatch_rejected(
    synthetic: SyntheticFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    original = preview.model.vol.classifications

    def flipped(rows, capital):
        states = list(original(rows, capital))
        states[-1] = "calm" if states[-1] != "calm" else "elevated"
        return states

    def bogus(rows, _capital):
        return ["bogus"] * len(rows)

    def short(rows, capital):
        return list(original(rows, capital))[:-1]

    for fake in (flipped, bogus, short):
        monkeypatch.setattr(preview.model.vol, "classifications", fake)
        _assert_error("REFERENCE_RECOVERY_DECISION_MISMATCH", synthetic.root)


def test_prefix_invariance_and_future_mutation_irrelevance(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    base_dates = _dates()
    base_navs0 = _nav_series(0)
    base_navs25 = _nav_series(25)
    end = base_dates[BOUNDARY_INDEX]
    base = SyntheticFixture(
        tmp_path / "base",
        monkeypatch,
        dates=base_dates,
        navs_by_extra={0: base_navs0, 25: base_navs25},
    )
    before = recovery.recover_reference_history(base.root, end_session=end)
    snapshot = _window_snapshot(before)
    assert before["end_session"] == end
    assert all(
        before["profiles"][key]["decisions_verified"] == 253 for key in ("0", "25")
    )

    future_start = date.fromisoformat(end) + timedelta(days=1)
    future_count = len(base_dates) - BOUNDARY_INDEX - 1
    future_dates = base_dates[: BOUNDARY_INDEX + 1] + [
        (future_start + timedelta(days=i)).isoformat() for i in range(future_count)
    ]
    future_navs0 = list(base_navs0)
    future_navs25 = list(base_navs25)
    for index in range(BOUNDARY_INDEX + 1, len(base_dates)):
        future_navs0[index] *= 1.5 + 0.01 * (index % 7)
        future_navs25[index] *= 0.5 + 0.01 * (index % 5)
    future = SyntheticFixture(
        tmp_path / "future",
        monkeypatch,
        dates=future_dates,
        navs_by_extra={0: future_navs0, 25: future_navs25},
    )
    for extra in (0, 25):
        doc = future.docs[extra]
        for day in future_dates[BOUNDARY_INDEX + 1 :]:
            doc["records"]["flags"][day] = True
        for case in doc["records"]["cases"][BOUNDARY_INDEX + 1 :]:
            case["session"] = "MUTATED-FUTURE"
        future.write_account(extra, doc)
    future.sync_manifests()
    after_future = recovery.recover_reference_history(future.root, end_session=end)
    assert after_future["end_session"] == end
    assert _window_snapshot(after_future) == snapshot
    assert all(
        after_future["profiles"][key]["decisions_verified"] == 253
        for key in ("0", "25")
    )

    append_start = date.fromisoformat(base_dates[-1]) + timedelta(days=1)
    appended_dates = base_dates + [
        (append_start + timedelta(days=i)).isoformat() for i in range(10)
    ]
    appended_navs0 = base_navs0 + [
        base_navs0[-1] * (1.0 + 0.001 * (i + 1)) for i in range(10)
    ]
    appended_navs25 = base_navs25 + [
        base_navs25[-1] * (1.0 - 0.001 * (i + 1)) for i in range(10)
    ]
    appended = SyntheticFixture(
        tmp_path / "appended",
        monkeypatch,
        dates=appended_dates,
        navs_by_extra={0: appended_navs0, 25: appended_navs25},
    )
    after_append = recovery.recover_reference_history(appended.root, end_session=end)
    assert after_append["end_session"] == end
    assert _window_snapshot(after_append) == snapshot

    prefix_dates = base_dates[: BOUNDARY_INDEX + 1]
    prefix = SyntheticFixture(
        tmp_path / "prefix",
        monkeypatch,
        dates=prefix_dates,
        navs_by_extra={
            0: base_navs0[: BOUNDARY_INDEX + 1],
            25: base_navs25[: BOUNDARY_INDEX + 1],
        },
    )
    after_prefix = recovery.recover_reference_history(prefix.root)
    assert after_prefix["end_session"] == end
    assert _window_snapshot(after_prefix) == snapshot
    assert all(
        after_prefix["profiles"][key]["decisions_verified"] == 253
        for key in ("0", "25")
    )


def test_cli_success_exact_summary_and_privacy(
    synthetic: SyntheticFixture,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    expected = recovery.recover_reference_history(synthetic.root)
    capsys.readouterr()
    assert _invoke_main(["--data-root", str(synthetic.root)], monkeypatch) == 0
    captured = capsys.readouterr()
    assert captured.err == ""
    lines = captured.out.splitlines()
    assert len(lines) == 1
    summary = json.loads(lines[0])
    assert set(summary) == CLI_SUMMARY_KEYS
    assert summary["status"] == "RECOVERED"
    assert summary["schema"] == recovery.SCHEMA
    assert summary["end_session"] == synthetic.dates[-1]
    assert list(summary["profiles"]) == ["0", "25"]
    for key, extra in (("0", 0), ("25", 25)):
        card = summary["profiles"][key]
        assert set(card) == CLI_PROFILE_KEYS
        profile = expected["profiles"][key]
        assert card["extra_bps"] == extra
        assert card["modeled_cost_bps"] == (25 if extra == 0 else 50)
        assert card["close_count"] == 253
        assert card["return_count"] == 252
        assert card["close_count"] == len(profile["closes"])
        assert card["return_count"] == len(profile["returns"])
        assert card["volatility"] == profile["volatility"]
        assert card["decisions_verified"] == profile["decisions_verified"]
        assert card["decision_counts"] == profile["decision_counts"]
        assert card["recovered_digest"] == profile["recovered_digest"]
        assert card["source_account_sha256"] == profile["source_account_sha256"]
        assert card["historical_nav_sha256"] == profile["historical_nav_sha256"]
    combined = captured.out + captured.err
    forbidden_values = [
        str(synthetic.base),
        str(synthetic.root),
        str(synthetic.capture_path),
        str(synthetic.trial_path),
        "accounts.json",
        "reports",
        "selective-notice-cases-v1",
        "closes",
        "returns",
        "sessions",
        "source_manifest_sha256",
        "runner",
        "handoff",
        synthetic.runner,
        synthetic.handoff,
        synthetic.trial_sha,
        synthetic.capture_sha,
        str(CAPITAL),
    ]
    for profile in expected["profiles"].values():
        forbidden_values.extend(str(value) for value in profile["closes"])
        forbidden_values.extend(str(value) for value in profile["returns"])
    for forbidden in forbidden_values:
        assert forbidden not in combined

    boundary = synthetic.dates[BOUNDARY_INDEX]
    capsys.readouterr()
    assert (
        _invoke_main(
            [
                "--data-root",
                str(synthetic.root),
                "--end-session",
                boundary,
            ],
            monkeypatch,
        )
        == 0
    )
    captured_boundary = capsys.readouterr()
    assert captured_boundary.err == ""
    boundary_summary = json.loads(captured_boundary.out)
    assert boundary_summary["end_session"] == boundary
    for key in ("0", "25"):
        assert boundary_summary["profiles"][key]["decisions_verified"] == 253
        assert boundary_summary["profiles"][key]["close_count"] == 253
        assert boundary_summary["profiles"][key]["return_count"] == 252


def test_cli_blocked_error_exact_one_line_and_no_leak(
    synthetic: SyntheticFixture,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    synthetic.account_path(0).unlink()
    assert _invoke_main(["--data-root", str(synthetic.root)], monkeypatch) == 2
    captured = capsys.readouterr()
    assert captured.err == ""
    lines = captured.out.splitlines()
    assert len(lines) == 1
    assert json.loads(lines[0]) == {
        "status": "BLOCKED",
        "error": "REFERENCE_RECOVERY_CAPTURE_MISSING",
    }
    for forbidden in (
        str(synthetic.base),
        str(synthetic.root),
        "accounts.json",
        "reports",
        "selective-notice-cases-v1",
        synthetic.runner,
        synthetic.handoff,
        synthetic.trial_sha,
        synthetic.capture_sha,
    ):
        assert forbidden not in captured.out

    missing = tmp_path / "absent-root"
    capsys.readouterr()
    assert _invoke_main(["--data-root", str(missing)], monkeypatch) == 2
    captured_root = capsys.readouterr()
    assert captured_root.err == ""
    assert len(captured_root.out.splitlines()) == 1
    assert json.loads(captured_root.out) == {
        "status": "BLOCKED",
        "error": "REFERENCE_RECOVERY_ROOT_INVALID",
    }
    assert str(missing) not in captured_root.out


def test_cli_unexpected_error_fallback_hides_details(
    synthetic: SyntheticFixture,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def crash(*_args: object, **_kwargs: object) -> dict:
        raise RuntimeError("secret /private/accounts.json 424242")

    monkeypatch.setattr(recovery, "recover_reference_history", crash)
    assert _invoke_main(["--data-root", str(synthetic.root)], monkeypatch) == 2
    captured = capsys.readouterr()
    assert captured.err == ""
    lines = captured.out.splitlines()
    assert len(lines) == 1
    assert json.loads(lines[0]) == {
        "status": "BLOCKED",
        "error": "REFERENCE_RECOVERY_FAILED",
    }
    combined = captured.out + captured.err
    assert "secret" not in combined
    assert "424242" not in combined
    assert "Traceback" not in combined


def test_cli_argparse_syntax_error_exits_two(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    with pytest.raises(SystemExit) as exc_info:
        _invoke_main(["--unknown-option"], monkeypatch)
    assert exc_info.value.code == 2


def test_recovery_and_cli_are_read_only(
    synthetic: SyntheticFixture,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cache = tmp_path / "xdg-cache"
    monkeypatch.setenv("XDG_CACHE_HOME", str(cache))
    before = _snapshot_tree(tmp_path)
    recovery.recover_reference_history(synthetic.root)
    recovery.recover_reference_history(
        synthetic.root, end_session=synthetic.dates[BOUNDARY_INDEX]
    )
    assert _invoke_main(["--data-root", str(synthetic.root)], monkeypatch) == 0
    capsys.readouterr()
    assert _snapshot_tree(tmp_path) == before


def _write_huge_int_account(
    synthetic: SyntheticFixture, field: str, value: int
) -> None:
    doc = synthetic.docs[0]
    if field == "capital":
        doc["records"]["capital"] = value
    else:
        doc["records"]["daily"][10][1] = value
    synthetic.write_account(0, doc)
    synthetic.sync_manifests()


HUGE_INT_CASES = [
    pytest.param("capital", 10**400, id="huge-capital-int"),
    pytest.param("nav", 10**400, id="huge-nav-int"),
]


@pytest.mark.parametrize(("field", "value"), HUGE_INT_CASES)
def test_huge_integer_capital_and_nav_rejected(
    synthetic: SyntheticFixture, field: str, value: int
) -> None:
    _write_huge_int_account(synthetic, field, value)
    _assert_error("REFERENCE_RECOVERY_CAPTURE_INVALID", synthetic.root)


@pytest.mark.parametrize(("field", "value"), HUGE_INT_CASES)
def test_cli_huge_integer_capital_and_nav_blocked(
    synthetic: SyntheticFixture,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    field: str,
    value: int,
) -> None:
    _write_huge_int_account(synthetic, field, value)
    capsys.readouterr()
    assert _invoke_main(["--data-root", str(synthetic.root)], monkeypatch) == 2
    captured = capsys.readouterr()
    assert captured.err == ""
    lines = captured.out.splitlines()
    assert len(lines) == 1
    assert json.loads(lines[0]) == {
        "status": "BLOCKED",
        "error": "REFERENCE_RECOVERY_CAPTURE_INVALID",
    }
    combined = captured.out + captured.err
    assert "OverflowError" not in combined
    assert "REFERENCE_RECOVERY_FAILED" not in combined
    assert str(value) not in combined


def _write_extreme_nav_transition(
    synthetic: SyntheticFixture, opening: float, closing: float
) -> None:
    doc = synthetic.docs[0]
    doc["records"]["daily"][-2][1] = opening
    doc["records"]["daily"][-1][1] = closing
    synthetic.write_account(0, doc)
    synthetic.sync_manifests()


EXTREME_TRANSITIONS = [
    pytest.param(1e20, 1.0, id="return-minus-one-1e20"),
    pytest.param(1e308, 5e-324, id="return-minus-one-1e308"),
    pytest.param(5e-324, 1.7e308, id="return-overflow"),
]


@pytest.mark.parametrize(("opening", "closing"), EXTREME_TRANSITIONS)
def test_extreme_finite_nav_transitions_rejected(
    synthetic: SyntheticFixture, opening: float, closing: float
) -> None:
    _write_extreme_nav_transition(synthetic, opening, closing)
    _assert_error("REFERENCE_RECOVERY_DECISION_MISMATCH", synthetic.root)


@pytest.mark.parametrize(("opening", "closing"), EXTREME_TRANSITIONS)
def test_cli_extreme_finite_nav_transitions_blocked(
    synthetic: SyntheticFixture,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    opening: float,
    closing: float,
) -> None:
    _write_extreme_nav_transition(synthetic, opening, closing)
    capsys.readouterr()
    assert _invoke_main(["--data-root", str(synthetic.root)], monkeypatch) == 2
    captured = capsys.readouterr()
    assert captured.err == ""
    lines = captured.out.splitlines()
    assert len(lines) == 1
    assert json.loads(lines[0]) == {
        "status": "BLOCKED",
        "error": "REFERENCE_RECOVERY_DECISION_MISMATCH",
    }
    combined = captured.out + captured.err
    assert "RECOVERED" not in combined
    assert "REFERENCE_RECOVERY_FAILED" not in combined
    assert "AttributeError" not in combined
    assert "OverflowError" not in combined
    assert "Traceback" not in combined


@pytest.mark.parametrize("call", ["fstat", "read"])
def test_capture_descriptor_oserror_mapped_to_unsafe(
    synthetic: SyntheticFixture,
    monkeypatch: pytest.MonkeyPatch,
    call: str,
) -> None:
    closed: list[int] = []
    real_close = os.close

    def failing(*_args: object) -> object:
        raise OSError("secret descriptor failure")

    def record_close(fd: int) -> None:
        closed.append(fd)
        real_close(fd)

    with monkeypatch.context() as patch:
        patch.setattr(recovery.os, call, failing)
        patch.setattr(recovery.os, "close", record_close)
        _assert_error("REFERENCE_RECOVERY_CAPTURE_UNSAFE", synthetic.root)
    assert len(closed) == 1


@pytest.mark.parametrize("mode", ["raise", "unserializable"])
def test_cli_summary_failure_falls_back_sanitized(
    synthetic: SyntheticFixture,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    mode: str,
) -> None:
    def broken_summary(_result: dict) -> dict:
        if mode == "raise":
            raise RuntimeError("secret /private/accounts.json 424242")
        return {"status": "RECOVERED", "secret": object()}

    monkeypatch.setattr(recovery, "_cli_summary", broken_summary)
    capsys.readouterr()
    assert _invoke_main(["--data-root", str(synthetic.root)], monkeypatch) == 2
    captured = capsys.readouterr()
    assert captured.err == ""
    lines = captured.out.splitlines()
    assert len(lines) == 1
    assert json.loads(lines[0]) == {
        "status": "BLOCKED",
        "error": "REFERENCE_RECOVERY_FAILED",
    }
    combined = captured.out + captured.err
    for forbidden in (
        "secret",
        "424242",
        "accounts.json",
        "Traceback",
        "TypeError",
    ):
        assert forbidden not in combined


def test_recovery_module_does_not_import_readiness_admission() -> None:
    source = Path(recovery.__file__).read_text(encoding="utf-8")
    tree = ast.parse(source)
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module)
    assert not any(
        name == "rotation4_readiness" or name.startswith("rotation4_readiness.")
        for name in imported
    )


def test_readiness_short_reference_history_remains_insufficient(
    tmp_path: Path,
) -> None:
    now = datetime(2026, 12, 18, 16, 0, tzinfo=UTC)
    histories, warnings = readiness._retained_reference_histories(
        tmp_path,
        "2026-12-18",
        ("2026-12-17", "2026-12-18"),
        now,
    )
    assert histories == {}
    assert warnings == ["REFERENCE_HISTORY_EXCHANGE_SESSIONS:2:NEEDS_253"]
