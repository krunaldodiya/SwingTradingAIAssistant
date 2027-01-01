"""Synthetic regressions for #667 daily NOVOL25 research independence."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from tests import test_daily_scan_runner as daily_helpers
from tests import test_scan_freshness as freshness_helpers

REPO = Path(__file__).parents[1]
HELPER = REPO / "scripts" / "research_default_freshness.py"
SESSION = "2026-10-23"
NEXT_SESSION = "2026-10-26"
PRIMARY = "GATE_RANK_NOVOL_PLUS_RETAIN"
COMPARISON = "BASELINE_R4"


def _write_stubs(repo: Path) -> None:
    (repo / "scripts" / "seal_rotation4_ranking.py").write_text(
        "#!/usr/bin/env python3\n"
        "import json, os, sys\n"
        "from pathlib import Path\n"
        "log = os.environ.get('ROTATION4_CALL_LOG')\n"
        "if log:\n"
        "    with open(log, 'a', encoding='utf-8') as handle:\n"
        "        handle.write('seal ' + ' '.join(sys.argv[1:]) + '\\n')\n"
        "mode = os.environ.get('SEAL_MODE', 'ok')\n"
        "root = Path(sys.argv[sys.argv.index('--storage-root') + 1])\n"
        "session = sys.argv[sys.argv.index('--session') + 1]\n"
        "target = root / 'paper-observations-v1/rank-first-daily/ranked-watchlists' / f'paper-rank-first-{session}.json'\n"
        "if mode != 'no_write':\n"
        "    template = os.environ.get('CANONICAL_TEMPLATE')\n"
        "    if template:\n"
        "        target.parent.mkdir(parents=True, exist_ok=True)\n"
        "        target.write_bytes(Path(template).read_bytes())\n"
        "if mode == 'empty':\n"
        "    raise SystemExit(0)\n"
        "if mode == 'invalid_status':\n"
        "    print(json.dumps({'status': 'REJECTED', 'session': session}))\n"
        "    raise SystemExit(0)\n"
        "if mode == 'wrong_session':\n"
        "    print(json.dumps({'status': 'RANKING_SEALED', 'session': '1999-01-01',\n"
        "                      'watchlist_digest': 'a' * 64,\n"
        "                      'watchlist_receipt_digest': 'c' * 64}))\n"
        "    raise SystemExit(0)\n"
        "if mode == 'missing_digest':\n"
        "    print(json.dumps({'status': 'RANKING_SEALED', 'session': session}))\n"
        "    raise SystemExit(0)\n"
        "code = int(os.environ.get('SEAL_EXIT', '0'))\n"
        "if code:\n"
        "    print(json.dumps({'status': 'REJECTED', 'error': 'RANKING_SEAL_FAILED'}))\n"
        "    raise SystemExit(code)\n"
        "watchlist_digest = 'a' * 64\n"
        "receipt_digest = 'c' * 64\n"
        "if mode != 'no_write':\n"
        "    try:\n"
        "        envelope = json.loads(target.read_text(encoding='utf-8'))\n"
        "        watchlist_digest = envelope['decision']['digest']\n"
        "        receipt_digest = envelope['receipt_digest']\n"
        "    except (OSError, ValueError, KeyError, TypeError):\n"
        "        pass\n"
        "if mode == 'wrong_watchlist_digest':\n"
        "    watchlist_digest = ('0' if watchlist_digest[0] != '0' else '1') + watchlist_digest[1:]\n"
        "if mode == 'wrong_receipt_digest':\n"
        "    receipt_digest = ('0' if receipt_digest[0] != '0' else '1') + receipt_digest[1:]\n"
        "print(json.dumps({'status': 'RANKING_SEALED', 'session': session,\n"
        "                  'watchlist_digest': watchlist_digest,\n"
        "                  'watchlist_receipt_digest': receipt_digest}))\n"
    )
    (repo / "research" / "rotation_challenger" / "rotation4_readiness.py").write_text(
        "import json, os, sys\n"
        "log = os.environ.get('ROTATION4_CALL_LOG')\n"
        "if log:\n"
        "    with open(log, 'a', encoding='utf-8') as handle:\n"
        "        handle.write('review ' + ' '.join(sys.argv[1:]) + '\\n')\n"
        "if os.environ.get('REVIEW_MODE') == 'blocked':\n"
        "    with open(os.environ['BLOCKED_SUMMARY'], encoding='utf-8') as handle:\n"
        "        print(handle.read(), end='')\n"
        "    raise SystemExit(0)\n"
        "if int(os.environ.get('REVIEW_EXIT', '0')):\n"
        "    print(json.dumps({'status': 'BLOCKED', 'error': os.environ.get(\n"
        "        'REVIEW_ERROR', 'OWNER_ATTESTATION_UNSAFE')}))\n"
        "    raise SystemExit(int(os.environ['REVIEW_EXIT']))\n"
        "print(json.dumps({\n"
        "    'status': 'OWNER_ATTESTED_REVIEW', 'review_id': 'd' * 16,\n"
        "    'blockers': [], 'recheck_performed': True,\n"
        "    'ranking_session': '2026-10-23', 'market_state': 'AFTER_CLOSE',\n"
        "    'ledger_loaded': True, 'record_status': None,\n"
        "    'json': '/private/cache/rotation4_review.json',\n"
        "    'text': '/private/cache/rotation4_review.txt',\n"
        "}, sort_keys=True))\n"
    )
    (repo / "scripts" / "check_rotation4_daily_review.py").write_text(
        "#!/usr/bin/env python3\n"
        "import json, os, sys\n"
        "log = os.environ.get('ROTATION4_CALL_LOG')\n"
        "if log:\n"
        "    with open(log, 'a', encoding='utf-8') as handle:\n"
        "        handle.write('check ' + ' '.join(sys.argv[1:]) + '\\n')\n"
        "code = int(os.environ.get('CHECK_EXIT', '0'))\n"
        "if code:\n"
        "    print(json.dumps({'status': 'REJECTED', 'error': os.environ.get(\n"
        "        'CHECK_ERROR', 'TEST_CHECK_REJECTED')}))\n"
        "    raise SystemExit(code)\n"
        "print(json.dumps({\n"
        "    'status': os.environ.get('CHECK_STATUS', 'VERIFIED'),\n"
        "    'review_id': 'd' * 16,\n"
        "    'assessment_status': 'OWNER_ATTESTED_REVIEW',\n"
        "    'ranking_session': '2026-10-23', 'market_state': 'AFTER_CLOSE',\n"
        "}, sort_keys=True))\n"
    )
    (repo / "research" / "rotation_challenger" / "forward_paper_shadow.py").write_text(
        "#!/usr/bin/env python3\n"
        "import os, sys\n"
        "from pathlib import Path\n"
        "args = sys.argv[1:]\n"
        "target = Path(args[args.index('--ranked-watchlist') + 1])\n"
        "assert target.is_file(), 'canonical ranked watchlist not produced yet'\n"
        "log = os.environ.get('ROTATION4_CALL_LOG')\n"
        "if log:\n"
        "    with open(log, 'a', encoding='utf-8') as handle:\n"
        "        handle.write('shadow\\n')\n"
        "sys.stdout.write(Path(os.environ['SUMMARY_TEMPLATE']).read_text(\n"
        "    encoding='utf-8'))\n"
    )


def _fixture(tmp_path: Path) -> dict[str, object]:
    repo = daily_helpers._rotation4_stub_repo(tmp_path)
    daily_helpers._schedule(tmp_path, closed=None)
    root = tmp_path
    log = root / "daily-scan"
    log.mkdir(mode=0o700, exist_ok=True)
    log.chmod(0o700)
    source = root / "scan-source.json"
    daily_helpers._page(source, ["AAA"])
    doppler = root / "doppler"
    stub_log = root / "calls.log"
    daily_helpers._stub_doppler(doppler, stub_log, log / f"scan-{SESSION}.json")
    identity = {"nifty500_source_sha256": "a" * 64}
    receipt = daily_helpers._capture_receipt(
        provider="nse-bhavcopy", universe_name="nifty500"
    )
    for key in ("sessions", "adjusted"):
        section = receipt[key]
        assert isinstance(section, dict)
        section["universe"] = identity
    capture = daily_helpers._capture_env(root, log, receipt=receipt)
    capture.update(SWING_SCAN_PROVIDER="nse-bhavcopy", SWING_SCAN_UNIVERSE="nifty500")
    _t_root, t_canonical, t_ledger, t_shadow, _summary = (
        freshness_helpers._shadow_fixture(tmp_path / "template", SESSION, ["AAA"])
    )
    canonical_template = tmp_path / "canonical-template.json"
    canonical_template.write_bytes(t_canonical.read_bytes())
    summary_template = tmp_path / "summary-template.json"
    summary_template.write_bytes(t_shadow.read_bytes())
    shadow_ledger = log / "forward-paper-shadow.jsonl"
    shadow_ledger.write_bytes(t_ledger.read_bytes())
    (root / "adjusted_daily").mkdir(exist_ok=True)
    _write_stubs(repo)
    call_log = root / "rotation4-calls.log"
    extra = {
        "SWING_ROTATION4_REVIEW": "1",
        "SWING_OWNER_ATTESTATION": str(tmp_path / "private" / "owner.json"),
        "ROTATION4_CALL_LOG": str(call_log),
        "CANONICAL_TEMPLATE": str(canonical_template),
        "SUMMARY_TEMPLATE": str(summary_template),
    }
    return {
        "repo": repo,
        "script": repo / "scripts" / "daily_after_close_scan.sh",
        "root": root,
        "log": log,
        "doppler": doppler,
        "calls": stub_log,
        "source": source,
        "capture": capture,
        "extra": extra,
        "call_log": call_log,
        "canonical": root
        / "paper-observations-v1"
        / "rank-first-daily"
        / "ranked-watchlists"
        / f"paper-rank-first-{SESSION}.json",
    }


def _run(
    fixture: dict[str, object], **overrides: str
) -> subprocess.CompletedProcess[str]:
    extra = dict(fixture["extra"])  # type: ignore[arg-type]
    extra.update(overrides)
    return daily_helpers._run_full(
        fixture["script"],  # type: ignore[arg-type]
        fixture["root"],  # type: ignore[arg-type]
        fixture["log"],  # type: ignore[arg-type]
        fixture["doppler"],  # type: ignore[arg-type]
        fixture["calls"],  # type: ignore[arg-type]
        fixture["source"],  # type: ignore[arg-type]
        capture=fixture["capture"],  # type: ignore[arg-type]
        extra=extra,
    )


def _calls(fixture: dict[str, object]) -> list[str]:
    path = fixture["call_log"]
    assert isinstance(path, Path)
    if not path.exists():
        return []
    return [line.split()[0] for line in path.read_text(encoding="utf-8").splitlines()]


def _daily_artifact(fixture: dict[str, object]) -> dict[str, object]:
    log = fixture["log"]
    assert isinstance(log, Path)
    return json.loads(
        (log / f"research-default-{SESSION}.json").read_text(encoding="utf-8")
    )


def _ndjson(value: object) -> str:
    return json.dumps(value)


@pytest.mark.parametrize(
    ("case", "expected_code", "expected_calls", "expected_error"),
    [
        (
            "missing_attestation",
            78,
            ["seal", "shadow"],
            "rotation4_review_unavailable: owner_attestation_missing",
        ),
        (
            "unsafe_attestation",
            78,
            ["seal", "shadow"],
            "rotation4_review_unavailable: unsafe_private_path",
        ),
        (
            "unsafe_ledger",
            78,
            ["seal", "shadow"],
            "rotation4_review_unavailable: unsafe_private_path",
        ),
        (
            "review_timeout",
            124,
            ["seal", "review", "shadow"],
            "rotation4_review_exit=124",
        ),
        (
            "review_failure",
            2,
            ["seal", "review", "shadow"],
            "rotation4_review_error=BROKER_TIMEOUT",
        ),
        (
            "blocked_review",
            3,
            ["seal", "review", "check", "shadow"],
            "rotation4_review_check_exit=3 error=SUMMARY_STATUS_INVALID",
        ),
        (
            "not_verified",
            3,
            ["seal", "review", "check", "shadow"],
            "rotation4_review_check_rejected: status_not_verified",
        ),
        (
            "ranking_publication",
            75,
            ["seal", "review", "check", "shadow"],
            "rotation4_ranking_publication_failed",
        ),
        (
            "review_publication",
            75,
            ["seal", "review", "check", "shadow"],
            "rotation4_review_publication_failed",
        ),
    ],
)
def test_daily_private_failures_keep_independent_current_research(
    tmp_path: Path,
    case: str,
    expected_code: int,
    expected_calls: list[str],
    expected_error: str,
) -> None:
    fixture = _fixture(tmp_path)
    repo = fixture["repo"]
    log = fixture["log"]
    root = fixture["root"]
    assert isinstance(repo, Path) and isinstance(log, Path) and isinstance(root, Path)
    overrides: dict[str, str] = {}
    if case == "missing_attestation":
        overrides["SWING_OWNER_ATTESTATION"] = ""
    elif case == "unsafe_attestation":
        overrides["SWING_OWNER_ATTESTATION"] = str(repo / "owner-attestation.json")
    elif case == "unsafe_ledger":
        overrides["SWING_ROTATION4_LEDGER"] = str(repo / "ledger.json")
    elif case == "review_timeout":
        overrides.update(REVIEW_EXIT="124", REVIEW_ERROR="REVIEW_TIMEOUT")
    elif case == "review_failure":
        overrides.update(REVIEW_EXIT="2", REVIEW_ERROR="BROKER_TIMEOUT")
    elif case == "blocked_review":
        blocked = tmp_path / "blocked-summary.json"
        blocked.write_text(
            _ndjson(
                {
                    "status": "BLOCKED",
                    "review_id": "d" * 16,
                    "error": "OWNER_ATTESTATION_BLOCKED",
                    "blockers": ["OWNER_ATTESTATION_UNSAFE:/private/secret/owner.json"],
                    "json": "/private/secret/cache/rotation4_review.json",
                    "text": "/private/secret/cache/rotation4_review.txt",
                }
            ),
            encoding="utf-8",
        )
        overrides.update(
            REVIEW_MODE="blocked",
            BLOCKED_SUMMARY=str(blocked),
            CHECK_EXIT="3",
            CHECK_ERROR="SUMMARY_STATUS_INVALID",
        )
    elif case == "not_verified":
        overrides["CHECK_STATUS"] = "MAYBE"
    elif case in {"ranking_publication", "review_publication"}:
        wrapper_dir = tmp_path / "bin"
        wrapper_dir.mkdir()
        wrapper = wrapper_dir / "mv"
        wrapper.write_text(
            "#!/usr/bin/env bash\n"
            'for arg in "$@"; do\n'
            '  if [ "$arg" = "$FAIL_MV_TARGET" ]; then exit 1; fi\n'
            "done\n"
            'exec /usr/bin/mv "$@"\n'
        )
        wrapper.chmod(0o755)
        name = (
            "rotation4-ranking" if case == "ranking_publication" else "rotation4-review"
        )
        overrides["PATH"] = f"{wrapper_dir}:{os.environ.get('PATH', '')}"
        overrides["FAIL_MV_TARGET"] = str(log / f"{name}-{SESSION}.json")

    stale_ranking = log / f"rotation4-ranking-{SESSION}.json"
    stale_review = log / f"rotation4-review-{SESSION}.json"
    stale_ranking.write_text('{"status":"RANKING_SEALED"}\n', encoding="utf-8")
    stale_review.write_text('{"status":"OWNER_ATTESTED_REVIEW"}\n', encoding="utf-8")

    result = _run(fixture, **overrides)

    assert result.returncode == expected_code
    assert _calls(fixture) == expected_calls
    error = (log / f"scan-{SESSION}.err").read_text(encoding="utf-8")
    assert expected_error in error
    for leaked in (
        "OWNER_ATTESTATION_BLOCKED",
        "OWNER_ATTESTATION_UNSAFE",
        "/private/secret",
        "MAYBE",
    ):
        assert leaked not in error
        assert leaked not in result.stdout
        assert leaked not in result.stderr
    assert not stale_ranking.exists()
    assert not stale_review.exists()
    assert not list(log.glob(".rotation4-*"))
    payload = _daily_artifact(fixture)
    assert payload["status"] == "COMPUTED"
    assert payload["freshness_state"] == "CURRENT"
    assert payload["current_eligibility"] is True
    assert payload["reason"] is None
    assert payload["decision_session"] == SESSION
    assert payload["actual_session"] == SESSION
    assert payload["expected_session"] == SESSION
    assert payload["default_research_profile"] == PRIMARY
    assert payload["default_research_profile_alias"] == "NOVOL25_RETAIN"
    profiles = payload["profiles"]
    assert profiles[PRIMARY]["role"] == "PRIMARY_DEFAULT_RESEARCH"
    assert profiles[COMPARISON]["role"] == "COMPARISON_BASELINE"
    assert profiles[PRIMARY]["symbols"] == ["AAA"]


def test_daily_private_failure_consumes_in_morning_without_later_overwrite(
    tmp_path: Path,
) -> None:
    fixture = _fixture(tmp_path)
    root = fixture["root"]
    log = fixture["log"]
    assert isinstance(root, Path) and isinstance(log, Path)
    daily = _run(fixture, REVIEW_EXIT="2")
    assert daily.returncode == 2
    daily_artifact = log / f"research-default-{SESSION}.json"
    evidence = log / f"research-default-evidence-{SESSION}.json"
    report = log / f"report-{SESSION}.md"
    protected = (daily_artifact, evidence, report)
    before = {path: path.read_bytes() for path in protected}
    row = _daily_artifact(fixture)
    assert row["status"] == "COMPUTED"
    assert row["freshness_state"] == "CURRENT"
    assert row["current_eligibility"] is True

    pm_repo = freshness_helpers._premarket_repo(tmp_path / "pm")
    morning = freshness_helpers._run_premarket(
        pm_repo,
        root,
        NEXT_SESSION,
        STUB_PREMARKET_STATUS="GENERATED",
        STUB_AS_OF_SESSION=SESSION,
    )

    assert morning.returncode == 0, morning.stderr
    payload = json.loads(
        (
            root / "daily-scan" / "premarket" / f"research-default-{NEXT_SESSION}.json"
        ).read_text(encoding="utf-8")
    )
    assert payload["status"] == "COMPUTED"
    assert payload["decision_session"] == SESSION
    assert payload["expected_session"] == SESSION
    assert payload["freshness_state"] == "CURRENT"
    assert payload["current_eligibility"] is True
    assert payload["profiles"][PRIMARY]["symbols"] == ["AAA"]
    assert {path: path.read_bytes() for path in protected} == before


def test_daily_valid_current_control_publishes_research_and_private_pointers(
    tmp_path: Path,
) -> None:
    fixture = _fixture(tmp_path)
    log = fixture["log"]
    assert isinstance(log, Path)

    result = _run(fixture)

    assert result.returncode == 0, result.stderr
    assert _calls(fixture) == ["seal", "review", "check", "shadow"]
    payload = _daily_artifact(fixture)
    assert payload["status"] == "COMPUTED"
    assert payload["freshness_state"] == "CURRENT"
    assert payload["current_eligibility"] is True
    assert payload["profiles"][PRIMARY]["symbols"] == ["AAA"]
    ranking = log / f"rotation4-ranking-{SESSION}.json"
    review = log / f"rotation4-review-{SESSION}.json"
    assert ranking.exists() and review.exists()
    assert ranking.stat().st_mode & 0o777 == 0o600
    assert review.stat().st_mode & 0o777 == 0o600


def test_daily_preseeded_canonical_with_mismatched_seal_fails_not_current(
    tmp_path: Path,
) -> None:
    fixture = _fixture(tmp_path)
    canonical = fixture["canonical"]
    root = fixture["root"]
    log = fixture["log"]
    assert (
        isinstance(canonical, Path) and isinstance(root, Path) and isinstance(log, Path)
    )
    canonical.parent.mkdir(parents=True, exist_ok=True)
    canonical.write_bytes((root / "canonical-template.json").read_bytes())
    stale = log / f"research-default-{SESSION}.json"
    stale.write_text(_ndjson(freshness_helpers._computed(SESSION)), encoding="utf-8")

    result = _run(fixture, SEAL_MODE="no_write", SWING_OWNER_ATTESTATION="")

    assert result.returncode == 3
    assert _calls(fixture) == ["seal"]
    payload = _daily_artifact(fixture)
    assert payload["status"] == "NOT_COMPUTED"
    assert payload["freshness_state"] == "FAILED"
    assert payload["current_eligibility"] is False
    assert payload["reason"] == "rotation4_ranking_failed"
    assert payload["profiles"] is None


def test_daily_duplicate_page_failure_updates_report_and_preserves_unrelated_content(
    tmp_path: Path,
) -> None:
    fixture = _fixture(tmp_path)
    log = fixture["log"]
    assert isinstance(log, Path)
    first = _run(fixture)
    assert first.returncode == 0, first.stderr
    report = log / f"report-{SESSION}.md"
    initial = report.read_text(encoding="utf-8")
    assert "Status: `COMPUTED`" in initial
    assert f"`{PRIMARY}` (`{SESSION}`): AAA" in initial
    report.write_text(
        "## Unrelated intro\n\nkeep this\n\n"
        + initial
        + "trailing unrelated line\n"
        + "\n## Unrelated tail\n\nkeep tail\n",
        encoding="utf-8",
    )

    result = _run(fixture, SWING_ALLOW_OVERWRITE="0")

    assert result.returncode == 75
    payload = _daily_artifact(fixture)
    assert payload["status"] == "NOT_COMPUTED"
    assert payload["freshness_state"] == "FAILED"
    assert payload["reason"] == "duplicate_page_requires_overwrite"
    updated = report.read_text(encoding="utf-8")
    assert updated.count("## Default research profile (`#644`)") == 1
    assert "Status: `NOT_COMPUTED` (`duplicate_page_requires_overwrite`)" in updated
    assert "Status: `COMPUTED`" not in updated
    assert f"`{PRIMARY}` (`{SESSION}`): AAA" not in updated
    assert "## Unrelated intro" in updated and "keep this" in updated
    assert "trailing unrelated line" in updated
    assert "## Unrelated tail" in updated and "keep tail" in updated


def test_freshness_failure_report_write_rejects_symlink(tmp_path: Path) -> None:
    log = tmp_path / "daily-scan"
    log.mkdir(mode=0o700)
    log.chmod(0o700)
    sentinel = tmp_path / "sentinel.md"
    sentinel.write_text("KEEP", encoding="utf-8")
    report = log / f"report-{SESSION}.md"
    report.symlink_to(sentinel)

    result = subprocess.run(  # noqa: S603 - trusted repository test script
        [
            sys.executable,
            str(HELPER),
            "failure",
            "--view",
            "after-close",
            "--storage-root",
            str(tmp_path),
            "--session",
            SESSION,
            "--output",
            str(log / f"research-default-{SESSION}.json"),
            "--log-dir",
            str(log),
            "--log",
            str(log / f"scan-{SESSION}.err"),
            "--state",
            str(log / "freshness-alert-state.json"),
            "--evidence-output",
            str(log / f"research-default-evidence-{SESSION}.json"),
            "--report",
            str(report),
            "--reason",
            "duplicate_page_requires_overwrite",
        ],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode != 0
    assert sentinel.read_text(encoding="utf-8") == "KEEP"
    assert not (log / f"research-default-{SESSION}.json").exists()


@pytest.mark.parametrize("field", ["watchlist", "receipt"])
def test_after_close_final_check_binds_both_seal_digests(
    tmp_path: Path, field: str
) -> None:
    root, canonical, ledger, shadow, _summary = freshness_helpers._shadow_fixture(
        tmp_path, SESSION, ["AAA"]
    )
    log = root / "daily-scan"
    envelope = json.loads(canonical.read_text(encoding="utf-8"))
    watchlist_digest = envelope["decision"]["digest"]
    receipt_digest = envelope["receipt_digest"]
    if field == "watchlist":
        watchlist_digest = (
            "0" if watchlist_digest[0] != "0" else "1"
        ) + watchlist_digest[1:]
    else:
        receipt_digest = ("0" if receipt_digest[0] != "0" else "1") + receipt_digest[1:]

    result = subprocess.run(  # noqa: S603 - trusted repository test script
        [
            sys.executable,
            str(HELPER),
            "after-close",
            "--storage-root",
            str(root),
            "--log-dir",
            str(log),
            "--session",
            SESSION,
            "--output",
            str(log / f"research-default-{SESSION}.json"),
            "--report",
            str(log / f"report-{SESSION}.md"),
            "--log",
            str(log / f"scan-{SESSION}.err"),
            "--state",
            str(log / "freshness-alert-state.json"),
            "--shadow-output",
            str(shadow),
            "--shadow-ledger",
            str(ledger),
            "--canonical-ranking",
            str(canonical),
            "--evidence-output",
            str(log / f"research-default-evidence-{SESSION}.json"),
            "--seal-watchlist-digest",
            watchlist_digest,
            "--seal-receipt-digest",
            receipt_digest,
        ],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    payload = json.loads(
        (log / f"research-default-{SESSION}.json").read_text(encoding="utf-8")
    )
    assert payload["status"] == "NOT_COMPUTED"
    assert payload["freshness_state"] == "FAILED"
    assert payload["current_eligibility"] is False
    assert payload["reason"] == "rotation4_ranking_failed"
    assert payload["profiles"] is None


@pytest.mark.parametrize(
    ("mode", "expected_code", "expected_reason"),
    [
        ("empty", 3, "rotation4_ranking_failed"),
        ("invalid_status", 3, "rotation4_ranking_failed"),
        ("wrong_session", 3, "rotation4_ranking_failed"),
        ("missing_digest", 3, "rotation4_ranking_failed"),
        ("wrong_watchlist_digest", 3, "rotation4_ranking_failed"),
        ("wrong_receipt_digest", 3, "rotation4_ranking_failed"),
        ("exit3", 3, "rotation4_seal_exit_3"),
        ("temp_fail", 75, "rotation4_ranking_failed"),
    ],
)
def test_daily_failed_seal_always_fails_freshness_over_stale_same_date(
    tmp_path: Path,
    mode: str,
    expected_code: int,
    expected_reason: str,
) -> None:
    fixture = _fixture(tmp_path)
    log = fixture["log"]
    root = fixture["root"]
    canonical = fixture["canonical"]
    assert (
        isinstance(log, Path) and isinstance(root, Path) and isinstance(canonical, Path)
    )
    canonical.parent.mkdir(parents=True, exist_ok=True)
    canonical.write_bytes((root / "canonical-template.json").read_bytes())
    stale = log / f"research-default-{SESSION}.json"
    stale.write_text(_ndjson(freshness_helpers._computed(SESSION)), encoding="utf-8")
    evidence = log / f"research-default-evidence-{SESSION}.json"
    evidence.write_text('{"stale":true}\n', encoding="utf-8")
    overrides: dict[str, str] = {}
    if mode == "exit3":
        overrides["SEAL_EXIT"] = "3"
    elif mode != "temp_fail":
        overrides["SEAL_MODE"] = mode
    else:
        wrapper_dir = tmp_path / "bin"
        wrapper_dir.mkdir()
        wrapper = wrapper_dir / "mktemp"
        wrapper.write_text(
            "#!/usr/bin/env bash\n"
            'case " $* " in\n'
            '  *".rotation4-ranking-"*) exit 1 ;;\n'
            "esac\n"
            'exec /usr/bin/mktemp "$@"\n'
        )
        wrapper.chmod(0o755)
        overrides["PATH"] = f"{wrapper_dir}:{os.environ.get('PATH', '')}"

    result = _run(fixture, **overrides)

    assert result.returncode == expected_code
    assert _calls(fixture) == ([] if mode == "temp_fail" else ["seal"])
    assert not list(log.glob(".rotation4-*"))
    assert not (log / f"rotation4-ranking-{SESSION}.json").exists()
    assert not (log / f"rotation4-review-{SESSION}.json").exists()
    assert not evidence.exists()
    payload = _daily_artifact(fixture)
    assert payload["status"] == "NOT_COMPUTED"
    assert payload["freshness_state"] == "FAILED"
    assert payload["current_eligibility"] is False
    assert payload["historical_only"] is False
    assert payload["reason"] == expected_reason
    assert payload["decision_session"] is None
    assert payload["actual_session"] is None
    assert payload["profiles"] is None


@pytest.mark.parametrize(
    ("case", "expected_status", "expected_freshness", "expected_reason", "calls"),
    [
        (
            "missing",
            "NOT_COMPUTED",
            "FAILED",
            "rotation4_ranking_failed",
            ["seal"],
        ),
        (
            "invalid",
            "NOT_COMPUTED",
            "FAILED",
            "rotation4_ranking_failed",
            ["seal"],
        ),
    ],
)
def test_daily_private_failure_invalid_market_input_overwrites_stale_current(
    tmp_path: Path,
    case: str,
    expected_status: str,
    expected_freshness: str,
    expected_reason: str,
    calls: list[str],
) -> None:
    fixture = _fixture(tmp_path)
    log = fixture["log"]
    canonical = fixture["canonical"]
    assert isinstance(log, Path) and isinstance(canonical, Path)
    stale = log / f"research-default-{SESSION}.json"
    stale.write_text(_ndjson(freshness_helpers._computed(SESSION)), encoding="utf-8")
    overrides = {"REVIEW_EXIT": "2", "SEAL_MODE": "no_write"}
    if case == "invalid":
        canonical.parent.mkdir(parents=True, exist_ok=True)
        canonical.write_text('{"tampered": true}\n', encoding="utf-8")

    result = _run(fixture, **overrides)

    assert result.returncode == 3
    assert _calls(fixture) == calls
    assert not (log / f"rotation4-ranking-{SESSION}.json").exists()
    assert not (log / f"rotation4-review-{SESSION}.json").exists()
    payload = _daily_artifact(fixture)
    assert payload["status"] == expected_status
    assert payload["freshness_state"] == expected_freshness
    assert payload["current_eligibility"] is False
    assert payload["reason"] == expected_reason
    assert payload["profiles"] is None


def _canonical_envelope(decision: dict[str, object]) -> dict[str, object]:
    body = dict(decision)
    body.pop("digest", None)
    body["digest"] = hashlib.sha256(
        json.dumps(body, sort_keys=True, allow_nan=False).encode()
    ).hexdigest()
    envelope: dict[str, object] = {
        "recorded_at": "2026-10-23T11:00:00+00:00",
        "decision": body,
    }
    envelope["receipt_digest"] = hashlib.sha256(
        json.dumps(envelope, sort_keys=True, allow_nan=False).encode()
    ).hexdigest()
    return envelope


def _base_decision(*, empty: bool = False) -> dict[str, object]:
    names = [] if empty else ["AAA", "BBB"]
    pool = [
        {
            "rank": index,
            "symbol": symbol,
            "isin": f"INE{index:09d}",
            "industry": f"IND{index}",
            "score": float(len(names) - index + 1),
        }
        for index, symbol in enumerate(names, 1)
    ]
    return {
        "schema": "isolated-swing-paper-close@v1",
        "profile": "nifty500-industry-buffered-breadth-rank-first",
        "status": "WATCHLIST_ONLY",
        "universe": "NIFTY_500",
        "session": SESSION,
        "next_session": None,
        "review": None,
        "shortlist": list(names),
        "ranked_pool": pool,
        "sources": {},
        "inception_digest": None,
        "policy_exposure": None,
    }


def _mutate(decision: dict[str, object], case: str) -> None:  # noqa: C901
    if case == "empty":
        decision["ranked_pool"] = []
        decision["shortlist"] = []
    elif case == "ranked_pool_missing":
        decision.pop("ranked_pool")
    elif case == "ranked_pool_not_list":
        decision["ranked_pool"] = None
    elif case == "ranked_pool_malformed_row":
        decision["ranked_pool"] = [{"rank": 1, "symbol": "AAA"}]
        decision["shortlist"] = ["AAA"]
    elif case == "shortlist_missing":
        decision.pop("shortlist")
    elif case == "shortlist_not_list":
        decision["shortlist"] = "AAA"
    elif case == "empty_pool_nonempty_shortlist":
        decision["ranked_pool"] = []
        decision["shortlist"] = ["AAA"]
    elif case == "nonempty_pool_empty_shortlist":
        decision["shortlist"] = []
    elif case == "shortlist_outside_pool":
        decision["shortlist"] = ["ZZZ"]
    elif case == "shortlist_duplicate":
        decision["shortlist"] = ["AAA", "AAA"]
    else:
        raise AssertionError(case)


def _write_canonical_case(
    root: Path, decision: dict[str, object]
) -> tuple[Path, dict[str, object]]:
    directory = (
        root / "paper-observations-v1" / "rank-first-daily" / "ranked-watchlists"
    )
    directory.mkdir(parents=True, exist_ok=True)
    envelope = _canonical_envelope(decision)
    canonical = directory / f"paper-rank-first-{SESSION}.json"
    canonical.write_text(json.dumps(envelope), encoding="utf-8")
    return canonical, envelope


def _seal_payload(
    envelope: dict[str, object], **overrides: object
) -> dict[str, object]:
    decision = envelope["decision"]
    assert isinstance(decision, dict)
    payload: dict[str, object] = {
        "status": "RANKING_SEALED",
        "session": SESSION,
        "watchlist_digest": decision["digest"],
        "watchlist_receipt_digest": envelope["receipt_digest"],
    }
    payload.update(overrides)
    return payload


def _run_validate_seal(canonical: Path, seal: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603 - trusted repository test script
        [
            sys.executable,
            str(HELPER),
            "validate-seal",
            "--seal-summary",
            str(seal),
            "--canonical-ranking",
            str(canonical),
            "--session",
            SESSION,
        ],
        capture_output=True,
        text=True,
        check=False,
    )


def _fixture_template(fixture: dict[str, object], tmp_path: Path, case: str) -> Path:
    root = fixture["root"]
    assert isinstance(root, Path)
    envelope = json.loads(
        (root / "canonical-template.json").read_text(encoding="utf-8")
    )
    decision = envelope["decision"]
    assert isinstance(decision, dict)
    _mutate(decision, case)
    path = tmp_path / f"canonical-{case}.json"
    path.write_text(json.dumps(_canonical_envelope(decision)), encoding="utf-8")
    return path


def test_validate_seal_accepts_valid_bound_empty_ranking(tmp_path: Path) -> None:
    canonical, envelope = _write_canonical_case(tmp_path, _base_decision(empty=True))
    seal = tmp_path / "rotation4-ranking.json"
    seal.write_text(json.dumps(_seal_payload(envelope)), encoding="utf-8")

    result = _run_validate_seal(canonical, seal)

    assert result.returncode == 0, result.stderr
    decision = envelope["decision"]
    assert isinstance(decision, dict)
    assert result.stdout.strip() == (
        f"{decision['digest']} {envelope['receipt_digest']}"
    )


@pytest.mark.parametrize(
    "case",
    [
        "ranked_pool_missing",
        "ranked_pool_not_list",
        "ranked_pool_malformed_row",
        "shortlist_missing",
        "shortlist_not_list",
        "empty_pool_nonempty_shortlist",
        "nonempty_pool_empty_shortlist",
        "shortlist_outside_pool",
        "shortlist_duplicate",
    ],
)
def test_validate_seal_rejects_invalid_or_contradictory_ranking_lists(
    tmp_path: Path, case: str
) -> None:
    decision = _base_decision()
    _mutate(decision, case)
    canonical, envelope = _write_canonical_case(tmp_path, decision)
    seal = tmp_path / "rotation4-ranking.json"
    seal.write_text(json.dumps(_seal_payload(envelope)), encoding="utf-8")

    result = _run_validate_seal(canonical, seal)

    assert result.returncode == 5
    assert "freshness_error: canonical_ranking_invalid" in result.stderr


@pytest.mark.parametrize("field", ["watchlist", "receipt"])
def test_validate_seal_rejects_empty_ranking_digest_mismatch(
    tmp_path: Path, field: str
) -> None:
    canonical, envelope = _write_canonical_case(tmp_path, _base_decision(empty=True))
    payload = _seal_payload(envelope)
    key = "watchlist_digest" if field == "watchlist" else "watchlist_receipt_digest"
    value = payload[key]
    assert isinstance(value, str)
    payload[key] = ("0" if value[0] != "0" else "1") + value[1:]
    seal = tmp_path / "rotation4-ranking.json"
    seal.write_text(json.dumps(payload), encoding="utf-8")

    result = _run_validate_seal(canonical, seal)

    assert result.returncode == 5
    assert "freshness_error: rotation4_ranking_failed" in result.stderr


@pytest.mark.parametrize("field", ["decision", "receipt"])
def test_validate_seal_rejects_tampered_empty_canonical_digest(
    tmp_path: Path, field: str
) -> None:
    canonical, envelope = _write_canonical_case(tmp_path, _base_decision(empty=True))
    decision = envelope["decision"]
    assert isinstance(decision, dict)
    target: dict[str, object] = decision if field == "decision" else envelope
    key = "digest" if field == "decision" else "receipt_digest"
    value = target[key]
    assert isinstance(value, str)
    target[key] = ("0" if value[0] != "0" else "1") + value[1:]
    canonical.write_text(json.dumps(envelope), encoding="utf-8")
    seal = tmp_path / "rotation4-ranking.json"
    seal.write_text(json.dumps(_seal_payload(envelope)), encoding="utf-8")

    result = _run_validate_seal(canonical, seal)

    assert result.returncode == 5
    assert "freshness_error: canonical_ranking_invalid" in result.stderr


def test_daily_valid_empty_ranking_allows_review_without_pick(
    tmp_path: Path,
) -> None:
    fixture = _fixture(tmp_path)
    template = _fixture_template(fixture, tmp_path, "empty")

    result = _run(fixture, CANONICAL_TEMPLATE=str(template))

    assert result.returncode == 0, result.stderr
    assert _calls(fixture) == ["seal", "review", "check", "shadow"]
    log = fixture["log"]
    assert isinstance(log, Path)
    ranking = log / f"rotation4-ranking-{SESSION}.json"
    review = log / f"rotation4-review-{SESSION}.json"
    assert ranking.stat().st_mode & 0o777 == 0o600
    assert review.stat().st_mode & 0o777 == 0o600
    assert json.loads(ranking.read_text(encoding="utf-8"))["status"] == (
        "RANKING_SEALED"
    )
    assert json.loads(review.read_text(encoding="utf-8"))["status"] == (
        "OWNER_ATTESTED_REVIEW"
    )
    payload = _daily_artifact(fixture)
    assert payload["status"] == "MISMATCHED"
    assert payload["freshness_state"] == "MISMATCHED"
    assert payload["current_eligibility"] is False
    assert payload["reason"] == "canonical_ranking_invalid"
    assert payload["profiles"] is None
    assert payload["decision_session"] is None
    report = (log / f"report-{SESSION}.md").read_text(encoding="utf-8")
    assert "Status: `MISMATCHED` (`canonical_ranking_invalid`)" in report
    assert "Non-current profile statuses (no current candidates)" in report


@pytest.mark.parametrize(
    "case",
    [
        "ranked_pool_missing",
        "ranked_pool_not_list",
        "ranked_pool_malformed_row",
        "shortlist_missing",
        "shortlist_not_list",
        "empty_pool_nonempty_shortlist",
        "nonempty_pool_empty_shortlist",
        "shortlist_outside_pool",
        "shortlist_duplicate",
    ],
)
def test_daily_invalid_ranking_lists_fail_before_review(
    tmp_path: Path, case: str
) -> None:
    fixture = _fixture(tmp_path)
    template = _fixture_template(fixture, tmp_path, case)

    result = _run(fixture, CANONICAL_TEMPLATE=str(template))

    assert result.returncode == 3
    assert _calls(fixture) == ["seal"]
    log = fixture["log"]
    assert isinstance(log, Path)
    assert not (log / f"rotation4-ranking-{SESSION}.json").exists()
    assert not (log / f"rotation4-review-{SESSION}.json").exists()
    assert not list(log.glob(".rotation4-*"))
    payload = _daily_artifact(fixture)
    assert payload["status"] == "NOT_COMPUTED"
    assert payload["freshness_state"] == "FAILED"
    assert payload["current_eligibility"] is False
    assert payload["reason"] == "rotation4_ranking_failed"
    assert payload["profiles"] is None


def test_after_close_empty_ranking_remains_non_current_without_pick(
    tmp_path: Path,
) -> None:
    root, canonical, ledger, shadow, _summary = freshness_helpers._shadow_fixture(
        tmp_path, SESSION, ["AAA"]
    )
    freshness_helpers._write_canonical_watchlist(root, SESSION, [])
    log = root / "daily-scan"
    result = subprocess.run(  # noqa: S603 - trusted repository test script
        [
            sys.executable,
            str(HELPER),
            "after-close",
            "--storage-root",
            str(root),
            "--log-dir",
            str(log),
            "--session",
            SESSION,
            "--output",
            str(log / f"research-default-{SESSION}.json"),
            "--report",
            str(log / f"report-{SESSION}.md"),
            "--log",
            str(log / f"scan-{SESSION}.err"),
            "--state",
            str(log / "freshness-alert-state.json"),
            "--shadow-output",
            str(shadow),
            "--shadow-ledger",
            str(ledger),
            "--canonical-ranking",
            str(canonical),
            "--evidence-output",
            str(log / f"research-default-evidence-{SESSION}.json"),
        ],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    payload = json.loads(
        (log / f"research-default-{SESSION}.json").read_text(encoding="utf-8")
    )
    assert payload["status"] == "MISMATCHED"
    assert payload["freshness_state"] == "MISMATCHED"
    assert payload["current_eligibility"] is False
    assert payload["reason"] == "canonical_ranking_invalid"
    assert payload["profiles"] is None
    assert payload["source_artifact"] is None
    assert not (log / f"research-default-evidence-{SESSION}.json").exists()


def test_forward_paper_shadow_rejects_empty_ranking(tmp_path: Path) -> None:
    root = tmp_path / "shadow-empty"
    root.mkdir(mode=0o700)
    canonical = freshness_helpers._write_canonical_watchlist(root, SESSION, [])
    (root / "adjusted_daily").mkdir()
    daily = root / "daily-scan"
    daily.mkdir(mode=0o700)
    ledger = root / "forward-paper-shadow.jsonl"
    result = subprocess.run(  # noqa: S603 - trusted repository test script
        [
            sys.executable,
            str(REPO / "research" / "rotation_challenger" / "forward_paper_shadow.py"),
            "--ledger",
            str(ledger),
            "record",
            "--session",
            SESSION,
            "--daily-scan-dir",
            str(daily),
            "--adjusted-daily-root",
            str(root / "adjusted_daily"),
            "--ranked-watchlist",
            str(canonical),
        ],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode != 0
    assert "canonical ranked pool missing or empty" in result.stderr
    assert not ledger.exists()
