"""Synthetic, network-free tests for historical corporate-action evidence."""

from __future__ import annotations

import csv
import hashlib
import json
import os
import stat
import sys
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "research" / "rotation_challenger"))
import historical_corporate_action_evidence as evidence  # noqa: E402

SCHEMA = "historical-corporate-action-evidence@v1"
GAPS_SCHEMA = "historical-corporate-action-gaps@v1"
ACTION_LABEL = "RETROSPECTIVE_OFFICIAL_ACTION_SNAPSHOT"
UNIT_LABEL = "RETROSPECTIVE_OFFICIAL_UNIT_FACTOR"
GAP_REASON_KEYS = {
    "UNAVAILABLE_PRE_2013_CORPORATE_ACTIONS",
    "RETROSPECTIVE_ONLY_NO_PUBLICATION_TIMESTAMPS",
    "ACTION_TERM_CONFLICT_GROUPS",
    "ACTION_TERM_CONFLICT_VARIANTS",
    "SAME_DATE_UNIT_FACTOR_CONFLICTS",
    "SAME_DATE_UNIT_FACTOR_CONFLICT_EVENTS",
    "DELISTING_SUSPENSION_TERMINAL_EVIDENCE_UNAVAILABLE",
    "LAST_PRICE_NOT_TERMINAL_PROCEEDS",
    "CASH_DIVIDEND_ENTITLEMENT_NOT_ADMITTED",
    "RIGHTS_ENTITLEMENT_NOT_ADMITTED",
    "RESTRUCTURING_TERMS_AND_SUCCESSORS_UNRESOLVED",
    "CAPITAL_RECONSTRUCTION_UNSUPPORTED",
    "INVALID_UNIT_FACTOR_TERMS",
    "UNSUPPORTED_NON_EQUITY_UNIT_ACTION",
    "UNSUPPORTED_COMPOUND_ACTION",
    "MISSING_ISIN",
    "UNCLASSIFIED_ACTION_REQUIRES_REVIEW",
}


def _isin(number: int) -> str:
    return f"INE{number:03d}A0101{number % 10}"


def _event(**overrides: Any) -> dict[str, Any]:
    event: dict[str, Any] = {
        "bcEndDate": "-",
        "bcStartDate": "-",
        "caBroadcastDate": None,
        "comp": "Alpha Industries Limited",
        "exDate": "15-Jan-2024",
        "faceVal": "10",
        "ind": "-",
        "isin": _isin(1),
        "ndEndDate": "-",
        "ndStartDate": "-",
        "recDate": "-",
        "series": "EQ",
        "subject": "Dividend - Re 1 Per Share",
        "symbol": "ALPHA",
    }
    event.update(overrides)
    return event


def _write_snapshot(
    root: Path,
    year: int,
    events: list[dict[str, Any]] | None = None,
    *,
    raw_bytes: bytes | None = None,
    filename: str | None = None,
    directory_name: str | None = None,
) -> tuple[Path, str, bytes]:
    directory = (
        root
        / "corporate-actions"
        / "source=nse"
        / (directory_name if directory_name is not None else f"year={year}")
    )
    directory.mkdir(parents=True, exist_ok=True)
    payload = (
        raw_bytes
        if raw_bytes is not None
        else (
            json.dumps(events or [], sort_keys=True, ensure_ascii=True) + "\n"
        ).encode("utf-8")
    )
    digest = hashlib.sha256(payload).hexdigest()
    path = directory / (filename if filename is not None else f"{digest}.json")
    path.write_bytes(payload)
    return path, digest, payload


def _output_paths(out: Path) -> dict[str, Path]:
    return {
        "json": out / "summary.json",
        "actions": out / "actions.csv",
        "factors": out / "unit_factors.csv",
        "gaps": out / "gaps.json",
    }


def _build_args(
    root: Path,
    out: Path,
    *,
    outputs: tuple[str, ...] = ("json", "actions", "factors", "gaps"),
) -> list[str]:
    flags = {
        "json": "--output-json",
        "actions": "--output-actions",
        "factors": "--output-factors",
        "gaps": "--output-gaps",
    }
    paths = _output_paths(out)
    args = ["build", "--data-root", str(root)]
    for key in outputs:
        args.extend([flags[key], str(paths[key])])
    return args


def _run(args: list[str], capsys: pytest.CaptureFixture[str]) -> tuple[int, str, str]:
    code = evidence.main(args)
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def _read_json(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert isinstance(payload, dict)
    return payload


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def _csv_header(path: Path) -> list[str]:
    with path.open(newline="", encoding="utf-8") as stream:
        return next(csv.reader(stream))


def _tree(root: Path) -> dict[str, tuple[Any, ...]]:
    entries: dict[str, tuple[Any, ...]] = {}
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root).as_posix()
        if path.is_symlink():
            entries[relative] = ("link", os.readlink(path))
        elif path.is_dir():
            entries[relative] = ("dir", stat.S_IMODE(path.stat().st_mode))
        else:
            info = path.stat()
            entries[relative] = (
                "file",
                hashlib.sha256(path.read_bytes()).hexdigest(),
                stat.S_IMODE(info.st_mode),
                info.st_mtime_ns,
            )
    return entries


def _assert_no_private_path(payload: str, *paths: Path) -> None:
    for path in paths:
        assert str(path) not in payload
        assert Path(path).resolve().as_posix() not in payload
    assert "/home/" not in payload
    assert "/tmp/" not in payload  # noqa: S108
    assert "None" not in payload


def _assert_failure(
    root: Path,
    out: Path,
    capsys: pytest.CaptureFixture[str],
) -> tuple[int, str, str]:
    code, stdout, stderr = _run(_build_args(root, out), capsys)
    assert code == 2, stderr
    assert stdout == ""
    assert stderr.startswith("error: ")
    assert "\n" not in stderr.rstrip("\n")
    _assert_no_private_path(stdout + stderr, root, out)
    for path in _output_paths(out).values():
        assert not path.exists()
    return code, stdout, stderr


def _action_row(rows: list[dict[str, str]], **match: str) -> dict[str, str]:
    selected = [
        row for row in rows if all(row[key] == value for key, value in match.items())
    ]
    assert len(selected) == 1, selected
    return selected[0]


# ---------------------------------------------------------------------------
# Validation and snapshot schema
# ---------------------------------------------------------------------------


def test_missing_source_missing_year_and_empty_snapshots_fail(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # Missing data root.
    _assert_failure(tmp_path / "missing-root", tmp_path / "out1", capsys)
    # Data root exists but action source directory is missing.
    root = tmp_path / "root-no-source"
    root.mkdir()
    _assert_failure(root, tmp_path / "out2", capsys)
    # Source exists but has no year snapshots.
    (root / "corporate-actions" / "source=nse").mkdir(parents=True)
    _assert_failure(root, tmp_path / "out3", capsys)
    # A year directory with no snapshot file is a missing snapshot.
    (root / "corporate-actions" / "source=nse" / "year=2024").mkdir()
    _assert_failure(root, tmp_path / "out4", capsys)


def test_snapshot_symlinks_unexpected_entries_and_names_fail(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    event = _event()
    # Symlinked snapshot file.
    root = tmp_path / "symlink-file"
    path, _digest, _payload = _write_snapshot(root, 2024, [event])
    link_dir = root / "corporate-actions" / "source=nse" / "year=2024"
    real = link_dir / "real.json"
    real.write_bytes(path.read_bytes())
    path.unlink()
    path.symlink_to(real)
    _assert_failure(root, tmp_path / "out1", capsys)

    # Symlinked year directory.
    root = tmp_path / "symlink-year"
    target = tmp_path / "outside-year"
    target.mkdir()
    _write_snapshot(root, 2024, [event])
    year_dir = root / "corporate-actions" / "source=nse" / "year=2024"
    for child in list(year_dir.iterdir()):
        child.unlink()
    year_dir.rmdir()
    year_dir.symlink_to(target)
    _assert_failure(root, tmp_path / "out2", capsys)

    # Symlinked corporate-actions/source=nse directory.
    root = tmp_path / "symlink-source"
    _write_snapshot(root, 2024, [event])
    source = root / "corporate-actions" / "source=nse"
    real_source = tmp_path / "real-source"
    source.rename(real_source)
    source.symlink_to(real_source)
    _assert_failure(root, tmp_path / "out3", capsys)

    # Invalid year directory name.
    for name in ("year=24", "year=abcd", "year=20245", "2024", "source=bse"):
        root = tmp_path / f"bad-year-{name.replace('=', '-')}"
        _write_snapshot(root, 2024, [event], directory_name=name)
        _assert_failure(root, tmp_path / f"out-year-{name}", capsys)

    # Unexpected entry in source directory.
    root = tmp_path / "unexpected-source-file"
    _write_snapshot(root, 2024, [event])
    (root / "corporate-actions" / "source=nse" / "README.txt").write_text("x\n")
    _assert_failure(root, tmp_path / "out4", capsys)

    # Unexpected entry beside source=nse under corporate-actions.
    root = tmp_path / "unexpected-corporate-file"
    _write_snapshot(root, 2024, [event])
    (root / "corporate-actions" / "README.txt").write_text("x\n")
    _assert_failure(root, tmp_path / "out4b", capsys)

    # Unexpected subdirectory in year directory.
    root = tmp_path / "unexpected-year-dir"
    _write_snapshot(root, 2024, [event])
    (root / "corporate-actions" / "source=nse" / "year=2024" / "sub").mkdir()
    _assert_failure(root, tmp_path / "out5", capsys)

    # Unexpected file name and uppercase hex name.
    for filename in ("notes.txt", "0" * 64 + ".txt", "A" * 64 + ".json"):
        root = tmp_path / f"bad-name-{filename[:8]}"
        _write_snapshot(root, 2024, [event], filename=filename)
        _assert_failure(root, tmp_path / f"out-name-{filename[:8]}", capsys)

    # Non-regular file with a recognized filename.
    root = tmp_path / "nonregular"
    _write_snapshot(root, 2024, [event])
    year_dir = root / "corporate-actions" / "source=nse" / "year=2024"
    for child in year_dir.iterdir():
        child.unlink()
    (year_dir / ("a" * 64 + ".json")).mkdir()
    _assert_failure(root, tmp_path / "out6", capsys)


def test_snapshot_hash_tamper_bounds_json_and_event_count_fail(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    event = _event()
    # Filename hash mismatch.
    root = tmp_path / "hash-mismatch"
    _write_snapshot(root, 2024, [event], filename="0" * 64 + ".json")
    _assert_failure(root, tmp_path / "out-hash", capsys)

    # Malformed JSON and non-array top level.
    for label, payload in (
        ("malformed", b"{not json\n"),
        ("non-array", b'{"events": []}\n'),
        ("invalid-utf8", b"\xff\xfe\x00"),
        ("duplicate-keys", b'[{"a": 1, "a": 2}]\n'),
        ("nonfinite", b'[{"a": NaN}]\n'),
    ):
        root = tmp_path / f"json-{label}"
        _write_snapshot(root, 2024, raw_bytes=payload)
        _assert_failure(root, tmp_path / f"out-json-{label}", capsys)

    # File too large (bounded by patched limit).
    root = tmp_path / "oversize"
    _write_snapshot(root, 2024, [event])
    monkeypatch.setattr(evidence, "MAX_SNAPSHOT_BYTES", 10)
    _assert_failure(root, tmp_path / "out-size", capsys)
    monkeypatch.undo()

    # Too many events in one snapshot (bounded by patched limit).
    root = tmp_path / "too-many"
    _write_snapshot(root, 2024, [_event(), _event(subject="Dividend - Re 2 Per Share")])
    monkeypatch.setattr(evidence, "MAX_SNAPSHOT_EVENTS", 1)
    _assert_failure(root, tmp_path / "out-count", capsys)
    monkeypatch.undo()

    # Duplicate hashes across year directories are rejected.
    root = tmp_path / "duplicate-hash"
    payload = (json.dumps([event], sort_keys=True) + "\n").encode("utf-8")
    digest = hashlib.sha256(payload).hexdigest()
    for year in (2024, 2025):
        directory = root / "corporate-actions" / "source=nse" / f"year={year}"
        directory.mkdir(parents=True)
        (directory / f"{digest}.json").write_bytes(payload)
    _assert_failure(root, tmp_path / "out-dup", capsys)


def test_event_schema_type_date_isin_faceval_and_timestamp_validation(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    base = _event()
    mutations: list[tuple[str, Any]] = [
        ("missing-key", {k: v for k, v in base.items() if k != "ind"}),
        ("extra-key", {**base, "extra": "x"}),
        ("non-object", "not an object"),
        ("comp-empty", {**base, "comp": "   "}),
        ("comp-null", {**base, "comp": None}),
        ("subject-empty", {**base, "subject": ""}),
        ("subject-control", {**base, "subject": "Dividend\nInjected"}),
        ("subject-tab", {**base, "subject": "Dividend\tInjected"}),
        ("subject-type", {**base, "subject": 3}),
        ("symbol-invalid", {**base, "symbol": "alpha-1"}),
        ("symbol-space", {**base, "symbol": "AL PHA"}),
        ("symbol-empty", {**base, "symbol": ""}),
        ("series-invalid", {**base, "series": "eq"}),
        ("series-space", {**base, "series": "E Q"}),
        ("series-empty", {**base, "series": ""}),
        ("exdate-invalid", {**base, "exDate": "2024-01-15"}),
        ("exdate-bad-day", {**base, "exDate": "31-Feb-2024"}),
        ("exdate-wrong-year", {**base, "exDate": "15-Jan-2023"}),
        ("exdate-lower-month", {**base, "exDate": "15-jan-2024"}),
        ("exdate-single-digit", {**base, "exDate": "5-Jan-2024"}),
        ("recdate-null", {**base, "recDate": None}),
        ("recdate-blank", {**base, "recDate": ""}),
        ("recdate-invalid", {**base, "recDate": "2024-01-10"}),
        ("bcstart-invalid", {**base, "bcStartDate": "32-Jan-2024"}),
        ("bcend-null", {**base, "bcEndDate": None}),
        ("ndstart-invalid", {**base, "ndStartDate": "01/02/2024"}),
        ("ndend-invalid", {**base, "ndEndDate": "1-Feb-2024"}),
        ("ind-null", {**base, "ind": None}),
        ("ind-int", {**base, "ind": 5}),
        ("faceval-int", {**base, "faceVal": 10}),
        ("faceval-zero", {**base, "faceVal": "0"}),
        ("faceval-negative", {**base, "faceVal": "-10"}),
        ("faceval-nan", {**base, "faceVal": "NaN"}),
        ("faceval-inf", {**base, "faceVal": "Infinity"}),
        ("faceval-blank", {**base, "faceVal": ""}),
        ("faceval-dash", {**base, "faceVal": "-"}),
        ("faceval-garbage", {**base, "faceVal": "10abc"}),
        ("isin-malformed", {**base, "isin": "INE123"}),
        ("isin-lowercase", {**base, "isin": "ine001a01011"}),
        ("isin-null", {**base, "isin": None}),
        ("isin-int", {**base, "isin": 5}),
        ("ca-naive", {**base, "caBroadcastDate": "2024-01-10T10:30:00"}),
        ("ca-date-only", {**base, "caBroadcastDate": "2024-01-10"}),
        ("ca-empty", {**base, "caBroadcastDate": ""}),
        ("ca-invalid", {**base, "caBroadcastDate": "yesterday"}),
        ("ca-int", {**base, "caBroadcastDate": 1700000000}),
        ("ca-null-string", {**base, "caBroadcastDate": "None"}),
    ]
    for index, (label, mutation) in enumerate(mutations):
        root = tmp_path / f"case-{index}-{label}"
        event = mutation if isinstance(mutation, str) else mutation
        _write_snapshot(root, 2024, [event])  # type: ignore[list-item]
        _assert_failure(root, tmp_path / f"out-{index}-{label}", capsys)


def test_valid_optional_fields_isin_faceval_timestamp_and_be_are_accepted(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "valid-edges"
    events = [
        _event(
            symbol="BLANKISIN",
            isin="",
            faceVal=None,
            series="BE",
            subject="Annual General Meeting",
            recDate="12-Feb-2024",
            bcStartDate="13-Feb-2024",
            bcEndDate="14-Feb-2024",
            ndStartDate="15-Feb-2024",
            ndEndDate="16-Feb-2024",
        ),
        _event(
            symbol="DASHISIN",
            isin="-",
            faceVal="2.50",
            caBroadcastDate="2024-01-10T10:30:00+05:30",
            subject="Dividend - Rs 2 Per Share",
            exDate="16-Jan-2024",
        ),
        _event(
            symbol="ZULU",
            isin=_isin(2),
            faceVal="10.0",
            caBroadcastDate="2024-01-10T05:00:00Z",
            subject="Face Value Split Rs 10 To Rs 2",
            exDate="17-Jan-2024",
        ),
    ]
    _write_snapshot(root, 2024, events)
    out = tmp_path / "out"
    code, stdout, stderr = _run(_build_args(root, out), capsys)
    assert code == 0, stderr
    assert stderr == ""
    summary = _read_json(out / "summary.json")
    assert summary["inputs"]["raw_event_count"] == 3
    assert summary["inputs"]["canonical_event_count"] == 3
    assert summary["missing_isin"]["canonical_event_count"] == 2
    assert summary["publication_timestamps"] == {
        "canonical_event_count": 3,
        "events_with_timestamp": 2,
        "events_without_timestamp": 1,
        "all_null": False,
    }
    rows = _read_csv(out / "actions.csv")
    blank = _action_row(rows, symbol="BLANKISIN")
    assert blank["isin"] == ""
    assert blank["isin_normalized"] == "UNAVAILABLE"
    assert blank["isin_available"] == "false"
    assert blank["series"] == "BE"
    assert blank["category"] == "MEETING_ONLY"
    assert blank["status"] == "NO_ECONOMIC_ENTITLEMENT"
    assert blank["record_date"] == "12-Feb-2024"
    assert blank["book_closure_start_date"] == "13-Feb-2024"
    assert blank["book_closure_end_date"] == "14-Feb-2024"
    assert blank["next_date_start"] == "15-Feb-2024"
    assert blank["next_date_end"] == "16-Feb-2024"
    assert blank["face_value_observations"] == "UNAVAILABLE:0"
    dash = _action_row(rows, symbol="DASHISIN")
    assert dash["isin"] == "-"
    assert dash["isin_normalized"] == "UNAVAILABLE"
    assert dash["ca_broadcast_date"] == "2024-01-10T10:30:00+05:30"
    zulu = _action_row(rows, symbol="ZULU")
    assert zulu["status"] == "RETROSPECTIVE_UNIT_FACTOR_ADMITTED"
    assert zulu["factor_kind"] == "SPLIT"
    assert zulu["price_factor_numerator"] == "1"
    assert zulu["price_factor_denominator"] == "5"
    assert zulu["share_multiplier_numerator"] == "5"
    assert zulu["share_multiplier_denominator"] == "1"
    gaps = _read_json(out / "gaps.json")
    assert gaps["gap_reasons"]["MISSING_ISIN"] == 2
    assert gaps["gap_reasons"]["RETROSPECTIVE_ONLY_NO_PUBLICATION_TIMESTAMPS"] == 1
    _assert_no_private_path(stdout + (out / "summary.json").read_text(), root, out)


# ---------------------------------------------------------------------------
# Canonicalization, observations and conflicts
# ---------------------------------------------------------------------------


def test_faceval_only_merge_and_exact_conflict_are_distinct(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "merge-conflict"
    split = (
        "Face Value Split (Sub-Division) - From Rs 10/- Per Share To Rs 2/- Per Share"
    )
    meeting_a = _event(
        symbol="CONFLICT",
        isin=_isin(2),
        exDate="16-Jan-2024",
        subject="Extra Ordinary General Meeting",
        comp="Conflict Limited",
        recDate="-",
    )
    meeting_b = _event(
        symbol="CONFLICT",
        isin=_isin(2),
        exDate="16-Jan-2024",
        subject="Extra Ordinary General Meeting",
        comp="Conflict Limited",
        recDate="16-Jan-2024",
        bcStartDate="10-Jan-2024",
        bcEndDate="16-Jan-2024",
    )
    event_a = _event(
        symbol="SPLITA",
        isin=_isin(3),
        exDate="17-Jan-2024",
        subject=split,
        faceVal="10",
    )
    event_b = {**event_a, "faceVal": "2"}
    event_c = {**event_a, "faceVal": "10"}
    _write_snapshot(root, 2024, [event_a, event_a, meeting_a], raw_bytes=None)
    # Overwrite with distinct snapshots by year? Both belong to 2024; use
    # multiple files in the same year directory.
    year_dir = root / "corporate-actions" / "source=nse" / "year=2024"
    for child in list(year_dir.iterdir()):
        child.unlink()

    def _write_payload(events: list[dict[str, Any]]) -> str:
        payload = (
            json.dumps(events, sort_keys=True, ensure_ascii=True) + "\n"
        ).encode()
        digest = hashlib.sha256(payload).hexdigest()
        (year_dir / f"{digest}.json").write_bytes(payload)
        return digest

    sha_a = _write_payload([event_a, event_a, meeting_a])
    sha_b = _write_payload([event_b, meeting_b])
    sha_c = _write_payload([event_c])
    out = tmp_path / "out"
    code, _stdout, stderr = _run(_build_args(root, out), capsys)
    assert code == 0, stderr
    summary = _read_json(out / "summary.json")
    assert summary["inputs"]["snapshot_count"] == 3
    assert summary["inputs"]["raw_event_count"] == 6
    assert summary["inputs"]["full_field_record_count"] == 4
    assert summary["inputs"]["canonical_event_count"] == 3
    assert summary["inputs"]["merged_face_value_observation_event_count"] == 1
    manifest = summary["inputs"]["manifest"]
    assert [entry["index"] for entry in manifest] == [0, 1, 2]
    assert [entry["sha256"] for entry in manifest] == sorted([sha_a, sha_b, sha_c])
    indices = {entry["sha256"]: entry["index"] for entry in manifest}
    rows = _read_csv(out / "actions.csv")
    assert len(rows) == 3
    split_row = _action_row(rows, symbol="SPLITA")
    ids = sorted([indices[sha_a], indices[sha_b], indices[sha_c]])
    expected_ids_10 = ",".join(
        str(index) for index in sorted([indices[sha_a], indices[sha_c]])
    )
    assert split_row["source_snapshot_indices"] == ",".join(str(i) for i in ids)
    assert split_row["face_value_observations"] == (
        f"10:{expected_ids_10};2:{indices[sha_b]}"
    )
    assert split_row["face_value_observation_count"] == "2"
    assert split_row["conflict_flag"] == "false"
    assert split_row["status"] == "RETROSPECTIVE_UNIT_FACTOR_ADMITTED"
    assert summary["unit_factors"]["unit_factor_face_value_observation_counts"] == {
        "missing": 0,
        "contains_differing_snapshot_current_face_value": 1,
        "all_observations_match_parsed_new_face_value": 0,
    }
    conflict_rows = [row for row in rows if row["symbol"] == "CONFLICT"]
    assert len(conflict_rows) == 2
    assert {row["status"] for row in conflict_rows} == {"CONFLICT_QUARANTINED"}
    assert {row["category"] for row in conflict_rows} == {"MEETING_ONLY"}
    assert {row["conflict_flag"] for row in conflict_rows} == {"true"}
    group_ids = {row["conflict_group_id"] for row in conflict_rows}
    assert len(group_ids) == 1
    assert next(iter(group_ids))
    assert {row["conflict_variant_count"] for row in conflict_rows} == {"2"}
    assert summary["conflicts"]["action_term_conflict_group_count"] == 1
    assert summary["conflicts"]["action_term_conflict_variant_count"] == 2
    gaps = _read_json(out / "gaps.json")
    assert gaps["gap_reasons"]["ACTION_TERM_CONFLICT_GROUPS"] == 1
    assert gaps["gap_reasons"]["ACTION_TERM_CONFLICT_VARIANTS"] == 2
    assert len(gaps["action_term_conflict_groups"]) == 1
    group = gaps["action_term_conflict_groups"][0]
    assert group["conflict_group_id"] == next(iter(group_ids))
    assert group["variant_count"] == 2
    assert group["key"]["normalized_isin"] == _isin(2)
    assert group["key"]["symbol"] == "CONFLICT"
    assert group["key"]["series"] == "EQ"
    assert group["key"]["subject"] == "Extra Ordinary General Meeting"
    assert group["differing_fields"] == ["bcEndDate", "bcStartDate", "recDate"]
    assert group["source_snapshot_indices"] == sorted([indices[sha_a], indices[sha_b]])
    assert len(group["variants"]) == 2
    for variant in group["variants"]:
        assert set(variant["differing_field_values"]) == {
            "bcEndDate",
            "bcStartDate",
            "recDate",
        }
    _assert_no_private_path(
        (out / "summary.json").read_text(encoding="utf-8")
        + (out / "gaps.json").read_text(encoding="utf-8"),
        root,
        out,
    )


def test_exact_conflict_quarantines_factor_candidates_and_overlays(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "factor-conflict"
    subject = (
        "Face Value Split (Sub-Division) - From Rs 10/- Per Share To Rs 2/- Per Share"
    )
    variant_a = _event(
        symbol="SPLITC",
        isin=_isin(4),
        exDate="18-Jan-2024",
        subject=subject,
        recDate="-",
    )
    variant_b = {
        **variant_a,
        "recDate": "18-Jan-2024",
        "faceVal": "2",
    }
    clean_other_subject = _event(
        symbol="SPLITC",
        isin=_isin(4),
        exDate="18-Jan-2024",
        subject="Face Value Split From Rs 10 To Rs 2",
        recDate="-",
    )
    # Conflict variants share subject/date/security; the clean event has a
    # different subject so it is not in the exact conflict group and must not
    # be poisoned by the same-date factor grouping.
    _write_snapshot(root, 2024, [variant_a, variant_b, clean_other_subject])
    # Force a single snapshot with duplicates; distinct full-field variants are
    # still distinct canonical events. Put the variants in two snapshots to
    # retain distinct per-snapshot references.
    year_dir = root / "corporate-actions" / "source=nse" / "year=2024"
    for child in list(year_dir.iterdir()):
        child.unlink()
    payload_a = (json.dumps([variant_a, clean_other_subject]) + "\n").encode()
    payload_b = (json.dumps([variant_b]) + "\n").encode()
    digest_a = hashlib.sha256(payload_a).hexdigest()
    digest_b = hashlib.sha256(payload_b).hexdigest()
    (year_dir / f"{digest_a}.json").write_bytes(payload_a)
    (year_dir / f"{digest_b}.json").write_bytes(payload_b)
    out = tmp_path / "out"
    code, _stdout, stderr = _run(_build_args(root, out), capsys)
    assert code == 0, stderr
    summary = _read_json(out / "summary.json")
    assert summary["inputs"]["canonical_event_count"] == 3
    assert summary["conflicts"]["action_term_conflict_group_count"] == 1
    assert summary["conflicts"]["action_term_conflict_variant_count"] == 2
    assert summary["conflicts"]["same_date_unit_factor_conflict_group_count"] == 0
    assert summary["conflicts"]["same_date_unit_factor_conflict_event_count"] == 0
    assert summary["unit_factors"]["admitted_count"] == 1
    rows = _read_csv(out / "actions.csv")
    conflict_rows = [row for row in rows if row["subject"] == subject]
    assert len(conflict_rows) == 2
    for row in conflict_rows:
        assert row["category"] == "EQUITY_SPLIT_UNIT_FACTOR"
        assert row["status"] == "CONFLICT_QUARANTINED"
        assert row["conflict_flag"] == "true"
        assert row["conflict_variant_count"] == "2"
        assert row["factor_kind"] == "SPLIT"
        assert row["price_factor_numerator"] == "1"
        assert row["price_factor_denominator"] == "5"
    clean_row = _action_row(rows, subject="Face Value Split From Rs 10 To Rs 2")
    assert clean_row["status"] == "RETROSPECTIVE_UNIT_FACTOR_ADMITTED"
    factors = _read_csv(out / "unit_factors.csv")
    assert len(factors) == 1
    assert factors[0]["event_sha256"] == clean_row["event_sha256"]
    gaps = _read_json(out / "gaps.json")
    group = gaps["action_term_conflict_groups"][0]
    assert group["differing_fields"] == ["recDate"]
    assert group["source_snapshot_indices"] == sorted(
        [
            summary["inputs"]["manifest"][0]["index"],
            summary["inputs"]["manifest"][1]["index"],
        ]
    )
    assert digest_a != digest_b


def test_serial_split_chain_observations_and_faceval_buckets(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "serial-chain"
    isin = _isin(5)
    split_a = (
        "Face Value Split (Sub-Division) - From Rs 10/- Per Share To Rs 5/- Per Share"
    )
    split_b = (
        "Face Value Split (Sub-Division) - From Rs 5/- Per Share To Re 1/- Per Share"
    )
    split_match = (
        "Face Value Split (Sub-Division) - From Rs 10/- Per Share To Rs 2/- Per Share"
    )
    split_missing = "Face Value Split From Rs 10 To Rs 2"
    bonus_ok = "Bonus 1:1"
    bonus_missing = "Bonus 1:2"

    a_v1 = _event(
        symbol="CHAIN", isin=isin, exDate="15-Jan-2024", subject=split_a, faceVal="10"
    )
    a_v2 = {**a_v1, "faceVal": "5"}
    _write_snapshot(root, 2024, [a_v1, a_v2])
    # Two snapshots with the same identity but different later-snapshot faceVal
    # observations, plus a later split in a following year.
    payload_a = (json.dumps([a_v1]) + "\n").encode()
    payload_b = (json.dumps([a_v2]) + "\n").encode()
    year_dir = root / "corporate-actions" / "source=nse" / "year=2024"
    for child in list(year_dir.iterdir()):
        child.unlink()
    digest_a = hashlib.sha256(payload_a).hexdigest()
    digest_b = hashlib.sha256(payload_b).hexdigest()
    (year_dir / f"{digest_a}.json").write_bytes(payload_a)
    (year_dir / f"{digest_b}.json").write_bytes(payload_b)
    _write_snapshot(
        root,
        2025,
        [
            _event(
                symbol="CHAIN",
                isin=isin,
                exDate="15-Jan-2025",
                subject=split_b,
                faceVal="5",
            ),
            _event(
                symbol="MATCH",
                isin=_isin(6),
                exDate="16-Jan-2025",
                subject=split_match,
                faceVal="2",
            ),
            _event(
                symbol="MISS",
                isin=_isin(7),
                exDate="17-Jan-2025",
                subject=split_missing,
                faceVal=None,
            ),
            _event(
                symbol="BONUSOK",
                isin=_isin(8),
                exDate="18-Jan-2025",
                subject=bonus_ok,
                faceVal="10",
            ),
            _event(
                symbol="BONUSMISS",
                isin=_isin(9),
                exDate="19-Jan-2025",
                subject=bonus_missing,
                faceVal=None,
            ),
        ],
    )
    out = tmp_path / "out"
    code, _stdout, stderr = _run(_build_args(root, out), capsys)
    assert code == 0, stderr
    summary = _read_json(out / "summary.json")
    assert summary["unit_factors"]["admitted_count"] == 6
    assert summary["unit_factors"]["admitted_split_count"] == 4
    assert summary["unit_factors"]["admitted_bonus_count"] == 2
    assert summary["unit_factors"]["admitted_by_factor_kind"] == {
        "BONUS": 2,
        "SPLIT": 4,
    }
    assert summary["unit_factors"]["unit_factor_face_value_observation_counts"] == {
        "missing": 1,
        "contains_differing_snapshot_current_face_value": 2,
        "all_observations_match_parsed_new_face_value": 1,
    }
    assert summary["unit_factors"][
        "unit_factor_bonus_face_value_observation_counts"
    ] == {"missing": 1, "available": 1}
    rows = _read_csv(out / "actions.csv")
    chain_a = _action_row(rows, subject=split_a)
    assert chain_a["status"] == "RETROSPECTIVE_UNIT_FACTOR_ADMITTED"
    assert chain_a["price_factor_numerator"] == "1"
    assert chain_a["price_factor_denominator"] == "2"
    assert chain_a["share_multiplier_numerator"] == "2"
    assert chain_a["share_multiplier_denominator"] == "1"
    assert chain_a["face_value_observation_count"] == "2"
    chain_b = _action_row(rows, subject=split_b)
    assert chain_b["status"] == "RETROSPECTIVE_UNIT_FACTOR_ADMITTED"
    assert chain_b["price_factor_numerator"] == "1"
    assert chain_b["price_factor_denominator"] == "5"
    assert chain_b["share_multiplier_numerator"] == "5"
    assert chain_b["share_multiplier_denominator"] == "1"
    assert "5:" in chain_b["face_value_observations"]
    miss = _action_row(rows, subject=split_missing)
    assert miss["status"] == "RETROSPECTIVE_UNIT_FACTOR_ADMITTED"
    assert miss["face_value_observations"] == "UNAVAILABLE:2"
    factors = _read_csv(out / "unit_factors.csv")
    assert len(factors) == 6
    assert all(row["evidence_label"] == UNIT_LABEL for row in factors)
    assert all(row["decision_time_proven"] == "false" for row in factors)
    split_factor = _action_row(factors, subject=split_match)
    assert split_factor["parsed_old_face_value"] == "10"
    assert split_factor["parsed_new_face_value"] == "2"
    bonus_factor = _action_row(factors, subject=bonus_ok)
    assert bonus_factor["factor_kind"] == "BONUS"
    assert bonus_factor["bonus_ratio_numerator"] == "1"
    assert bonus_factor["bonus_ratio_denominator"] == "1"
    assert bonus_factor["price_factor_numerator"] == "1"
    assert bonus_factor["price_factor_denominator"] == "2"
    assert bonus_factor["share_multiplier_numerator"] == "2"
    assert bonus_factor["share_multiplier_denominator"] == "1"


def test_multi_series_identity_group_is_reported_not_a_conflict(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "multi-series"
    h1 = _event(
        symbol="IDFC",
        isin=_isin(10),
        exDate="24-Oct-2013",
        subject="Interest Payment",
        series="H1",
    )
    h3 = {**h1, "series": "H3"}
    _write_snapshot(root, 2013, [h1, h3])
    out = tmp_path / "out"
    code, _stdout, stderr = _run(_build_args(root, out), capsys)
    assert code == 0, stderr
    summary = _read_json(out / "summary.json")
    assert summary["conflicts"]["multi_series_identity_group_count"] == 1
    group = summary["conflicts"]["multi_series_identity_groups"][0]
    assert group["normalized_isin"] == _isin(10)
    assert group["symbol"] == "IDFC"
    assert group["subject"] == "Interest Payment"
    assert group["series"] == ["H1", "H3"]
    assert group["series_count"] == 2
    assert len(group["event_sha256s"]) == 2
    assert summary["conflicts"]["action_term_conflict_group_count"] == 0
    rows = _read_csv(out / "actions.csv")
    assert len(rows) == 2
    assert {row["category"] for row in rows} == {"NON_EQUITY_SERIES_OUT_OF_SCOPE"}
    assert {row["status"] for row in rows} == {"NON_EQUITY_SERIES_OUT_OF_SCOPE"}
    assert summary["series_counts"]["H1"] == 1
    assert summary["series_counts"]["H3"] == 1
    gaps = _read_json(out / "gaps.json")
    assert gaps["series_coverage"]["out_of_scope_canonical_event_count"] == 2
    assert gaps["series_coverage"]["observed_series"] == ["H1", "H3"]


# ---------------------------------------------------------------------------
# Classification, splits, bonuses and unit factors
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    (
        "subject",
        "old_text",
        "new_text",
        "price_num",
        "price_den",
        "mult_num",
        "mult_den",
    ),
    [
        ("Face Value Split Rs 10 To Rs 2", "10", "2", "1", "5", "5", "1"),
        ("Fv Splt Frm Rs 10 To Rs 2", "10", "2", "1", "5", "5", "1"),
        (
            "Face Value Split (Sub-Division) - From Rs.10/- To Rs.2/-",
            "10",
            "2",
            "1",
            "5",
            "5",
            "1",
        ),
        (
            "Face Valus Split (Sub-Division) - From Rs 10/- Per Share To Rs 2/- Per Share",
            "10",
            "2",
            "1",
            "5",
            "5",
            "1",
        ),
        (
            "Face Value Split From Rs.10/- To Re.1/-",
            "10",
            "1",
            "1",
            "10",
            "10",
            "1",
        ),
        (
            "Sub-Division From Rs 5/- Per Share To Re 1/- Per Share",
            "5",
            "1",
            "1",
            "5",
            "5",
            "1",
        ),
        (
            "Face Value Split (Sub Division) - From Rs 10/- Per Share To Rs 5/- Per Share",
            "10",
            "5",
            "1",
            "2",
            "2",
            "1",
        ),
        (
            "Face Value Split From Rs 10 To Re 1 (Record Date Revised)",
            "10",
            "1",
            "1",
            "10",
            "10",
            "1",
        ),
        (
            "Face Value Split Rs.10/- To Re.1/- Per Share",
            "10",
            "1",
            "1",
            "10",
            "10",
            "1",
        ),
        (
            "Face Value Split From Rs 10.5/- To Rs 5.25/-",
            "10.5",
            "5.25",
            "1",
            "2",
            "2",
            "1",
        ),
    ],
)
def test_standalone_split_variants_parse_exact_rationals(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    subject: str,
    old_text: str,
    new_text: str,
    price_num: str,
    price_den: str,
    mult_num: str,
    mult_den: str,
) -> None:
    root = tmp_path / "split"
    _write_snapshot(
        root,
        2024,
        [
            _event(
                symbol="SPLITX",
                isin=_isin(11),
                exDate="15-Jan-2024",
                subject=subject,
                faceVal="10",
            )
        ],
    )
    out = tmp_path / "out"
    code, _stdout, stderr = _run(_build_args(root, out), capsys)
    assert code == 0, stderr
    rows = _read_csv(out / "actions.csv")
    assert len(rows) == 1
    row = rows[0]
    assert row["category"] == "EQUITY_SPLIT_UNIT_FACTOR"
    assert row["status"] == "RETROSPECTIVE_UNIT_FACTOR_ADMITTED"
    assert row["factor_kind"] == "SPLIT"
    assert row["price_factor_numerator"] == price_num
    assert row["price_factor_denominator"] == price_den
    assert row["share_multiplier_numerator"] == mult_num
    assert row["share_multiplier_denominator"] == mult_den
    assert row["evidence_label"] == ACTION_LABEL
    assert row["decision_time_proven"] == "false"
    factors = _read_csv(out / "unit_factors.csv")
    assert len(factors) == 1
    assert factors[0]["factor_kind"] == "SPLIT"
    assert factors[0]["parsed_old_face_value"] == old_text
    assert factors[0]["parsed_new_face_value"] == new_text


@pytest.mark.parametrize(
    (
        "subject",
        "ratio_num",
        "ratio_den",
        "price_num",
        "price_den",
        "mult_num",
        "mult_den",
    ),
    [
        ("Bonus 1:1", "1", "1", "1", "2", "2", "1"),
        ("Bonus Issue 1 : 1", "1", "1", "1", "2", "2", "1"),
        (" Bonus 1 : 2 ", "1", "2", "2", "3", "3", "2"),
        ("Bonus 2:1", "2", "1", "1", "3", "3", "1"),
        ("Bonus- 3:2", "3", "2", "2", "5", "5", "2"),
        ("Bonus 4:1", "4", "1", "1", "5", "5", "1"),
    ],
)
def test_bonus_variants_parse_exact_rationals(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    subject: str,
    ratio_num: str,
    ratio_den: str,
    price_num: str,
    price_den: str,
    mult_num: str,
    mult_den: str,
) -> None:
    root = tmp_path / "bonus"
    _write_snapshot(
        root,
        2024,
        [
            _event(
                symbol="BONUSX",
                isin=_isin(12),
                exDate="15-Jan-2024",
                subject=subject,
                faceVal="10",
            )
        ],
    )
    out = tmp_path / "out"
    code, _stdout, stderr = _run(_build_args(root, out), capsys)
    assert code == 0, stderr
    rows = _read_csv(out / "actions.csv")
    assert len(rows) == 1
    row = rows[0]
    assert row["category"] == "EQUITY_BONUS_UNIT_FACTOR"
    assert row["status"] == "RETROSPECTIVE_UNIT_FACTOR_ADMITTED"
    assert row["factor_kind"] == "BONUS"
    assert row["price_factor_numerator"] == price_num
    assert row["price_factor_denominator"] == price_den
    assert row["share_multiplier_numerator"] == mult_num
    assert row["share_multiplier_denominator"] == mult_den
    factors = _read_csv(out / "unit_factors.csv")
    assert len(factors) == 1
    factor = factors[0]
    assert factor["bonus_ratio_numerator"] == ratio_num
    assert factor["bonus_ratio_denominator"] == ratio_den
    assert factor["evidence_label"] == UNIT_LABEL
    assert factor["decision_time_proven"] == "false"


def test_compound_unit_actions_are_quarantined(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    subjects = [
        "Bonus 1:1 / Face Value Split (Sub-Division) - From Rs 10/- Per Share To Rs 2/- Per Share",
        "Annual General Meeting / Dividend - Rs 2/- Per Share / Bonus 1:1",
        "Bonus 1:1 And Face Value Split From Rs.10/- To Rs.2/-",
        "Extra Ordinary General Meeting / Face Value Split From Rs 10 To Rs 2",
        "Bonus 1:1/Dividend- Rs 5 Per Share",
        "Rights 1:1 / Bonus 1:1",
        "Scheme Of Arrangement - Bonus 1:1",
        "Face Value Split From Rs 10 To Rs 2 / Buy Back",
        "Bonus 1:1 / Interest Payment",
        "Bonus 1:1 / Distribution - Rs 2 Per Share",
    ]
    events = [
        _event(
            symbol=f"COMP{i}",
            isin=_isin(20 + i),
            exDate=f"{i + 1:02d}-Jan-2024",
            subject=subject,
        )
        for i, subject in enumerate(subjects)
    ]
    root = tmp_path / "compound"
    _write_snapshot(root, 2024, events)
    out = tmp_path / "out"
    code, _stdout, stderr = _run(_build_args(root, out), capsys)
    assert code == 0, stderr
    rows = _read_csv(out / "actions.csv")
    assert len(rows) == len(subjects)
    for row in rows:
        assert row["category"] == "UNSUPPORTED_COMPOUND_ACTION"
        assert row["status"] == "UNSUPPORTED_COMPOUND_ACTION"
        assert row["factor_kind"] == ""
        assert row["price_factor_numerator"] == ""
    assert _read_csv(out / "unit_factors.csv") == []
    summary = _read_json(out / "summary.json")
    assert summary["unit_factors"]["admitted_count"] == 0
    gaps = _read_json(out / "gaps.json")
    assert gaps["gap_reasons"]["UNSUPPORTED_COMPOUND_ACTION"] == len(subjects)


def test_non_equity_unit_wording_is_unsupported_non_equity(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    subjects = [
        "Bonus Preference Shares 21:1",
        "Bonus Debentures 1:1",
        "Bonus Ncrps 4:1",
        "Scheme Of Arrangement - Bonus Ncrps 3:1",
        "Scheme Of Arrangement - Bonus Debentures 1:1",
        "Scheme Of Arangement- Bonus - 1 Debenture For 1 Equity Share Held",
        "Bonus Bonds 1:2",
        "Bonus Units 1:1",
        "Scheme Of Arrangement - Issue Of Bonus Debentures",
    ]
    events = [
        _event(
            symbol=f"NONX{i}",
            isin=_isin(30 + i),
            exDate=f"{i + 1:02d}-Feb-2024",
            subject=subject,
        )
        for i, subject in enumerate(subjects)
    ]
    root = tmp_path / "non-equity"
    _write_snapshot(root, 2024, events)
    out = tmp_path / "out"
    code, _stdout, stderr = _run(_build_args(root, out), capsys)
    assert code == 0, stderr
    rows = _read_csv(out / "actions.csv")
    for row in rows:
        assert row["category"] == "UNSUPPORTED_NON_EQUITY_UNIT_ACTION"
        assert row["status"] == "UNSUPPORTED_NON_EQUITY_UNIT_ACTION"
        assert row["factor_kind"] == ""
    assert _read_csv(out / "unit_factors.csv") == []
    gaps = _read_json(out / "gaps.json")
    assert gaps["gap_reasons"]["UNSUPPORTED_NON_EQUITY_UNIT_ACTION"] == len(subjects)


def test_invalid_unit_factor_terms_are_preserved_as_invalid(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    subjects = [
        "Bonus",
        "Bonus 1:0",
        "Bonus 0:1",
        "Bonus 1.5:1",
        "Bonus 1:2 extra",
        "Bonus 1:1 Bonus 1:2",
        "Bonus -1:1",
        "Face Value Split",
        "Face Value Split From Rs 2 To Rs 5",
        "Face Value Split From Rs 2 To Rs 2",
        "Face Value Split From Rs 0 To Rs 1",
        "Face Value Split From Rs 10 To Rs 2 To Rs 1",
        "Face Value Split -10 To -2",
        "Stock Split 1:2",
        "Face Value Split From Rs 10 To Rs 2 / Something Else",
        "Face Value Split From Rs 10 To Rs -2",
    ]
    events = [
        _event(
            symbol=f"INV{i}",
            isin=_isin(40 + i),
            exDate=f"{i + 1:02d}-Mar-2024",
            subject=subject,
        )
        for i, subject in enumerate(subjects)
    ]
    root = tmp_path / "invalid"
    _write_snapshot(root, 2024, events)
    out = tmp_path / "out"
    code, _stdout, stderr = _run(_build_args(root, out), capsys)
    assert code == 0, stderr
    rows = _read_csv(out / "actions.csv")
    assert len(rows) == len(subjects)
    for row in rows:
        assert row["category"] == "INVALID_UNIT_FACTOR_TERMS"
        assert row["status"] == "INVALID_UNIT_FACTOR_TERMS"
        assert row["factor_kind"] == ""
    assert _read_csv(out / "unit_factors.csv") == []
    gaps = _read_json(out / "gaps.json")
    assert gaps["gap_reasons"]["INVALID_UNIT_FACTOR_TERMS"] == len(subjects)


def test_capital_reconstruction_and_reverse_split_are_unsupported(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    subjects = [
        "Consolidation Of Equity Shares From Re 1 Per Share To Rs 10 Per Share",
        "Capital Reduction",
        "Capital Reduction -  From Rs 10/- To Rs 4/- Per Share",
        "Capital Reduction Pursuant To Nclt Order",
        "Reverse Split 1:10",
        "Face Value Split - Reverse Split From Rs 10 To Rs 100",
    ]
    events = [
        _event(
            symbol=f"CAP{i}",
            isin=_isin(60 + i),
            exDate=f"{i + 1:02d}-Apr-2024",
            subject=subject,
        )
        for i, subject in enumerate(subjects)
    ]
    root = tmp_path / "capital"
    _write_snapshot(root, 2024, events)
    out = tmp_path / "out"
    code, _stdout, stderr = _run(_build_args(root, out), capsys)
    assert code == 0, stderr
    rows = _read_csv(out / "actions.csv")
    for row in rows:
        assert row["category"] == "CAPITAL_RECONSTRUCTION"
        assert row["status"] == "UNSUPPORTED_TERMS"
    assert _read_csv(out / "unit_factors.csv") == []
    gaps = _read_json(out / "gaps.json")
    assert gaps["gap_reasons"]["CAPITAL_RECONSTRUCTION_UNSUPPORTED"] == len(subjects)


def test_split_and_bonus_with_capital_reconstruction_are_capital_not_compound(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cases = [
        (
            "CAPSPLIT",
            "Face Value Split From Rs 10 To Rs 2 / Capital Reduction",
        ),
        ("CAPBONUS", "Bonus 1:1 / Consolidation"),
        ("CAPRECON", "Bonus 1:1 / Capital Reconstruction"),
    ]
    events = [
        _event(
            symbol=symbol,
            isin=_isin(170 + index),
            exDate=f"{index + 1:02d}-Jun-2024",
            subject=subject,
        )
        for index, (symbol, subject) in enumerate(cases)
    ]
    root = tmp_path / "capital-precedence"
    _write_snapshot(root, 2024, events)
    out = tmp_path / "out"
    code, _stdout, stderr = _run(_build_args(root, out), capsys)
    assert code == 0, stderr
    rows = _read_csv(out / "actions.csv")
    assert len(rows) == len(cases)
    for row in rows:
        assert row["category"] == "CAPITAL_RECONSTRUCTION"
        assert row["status"] == "UNSUPPORTED_TERMS"
        assert row["factor_kind"] == ""
        assert row["price_factor_numerator"] == ""
    assert _read_csv(out / "unit_factors.csv") == []
    summary = _read_json(out / "summary.json")
    assert summary["category_counts"]["CAPITAL_RECONSTRUCTION"] == len(cases)
    assert summary["status_counts"]["UNSUPPORTED_TERMS"] == len(cases)
    assert summary["category_counts"]["UNSUPPORTED_COMPOUND_ACTION"] == 0
    gaps = _read_json(out / "gaps.json")
    assert gaps["gap_reasons"]["CAPITAL_RECONSTRUCTION_UNSUPPORTED"] == len(cases)
    assert gaps["gap_reasons"]["UNSUPPORTED_COMPOUND_ACTION"] == 0


def test_terminal_marker_scan_includes_non_equity_series_events(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "terminal-all-series"
    events = [
        _event(
            symbol="EODEL",
            isin=_isin(180),
            exDate="15-Jan-2024",
            series="EQ",
            subject="Delisting Of Equity Shares",
        ),
        _event(
            symbol="GSDEL",
            isin=_isin(181),
            exDate="16-Jan-2024",
            series="GS",
            subject="Delisting Of Preference Shares",
        ),
    ]
    _write_snapshot(root, 2024, events)
    out = tmp_path / "out"
    code, _stdout, stderr = _run(_build_args(root, out), capsys)
    assert code == 0, stderr
    rows = _read_csv(out / "actions.csv")
    eq_row = _action_row(rows, symbol="EODEL")
    assert eq_row["category"] == "TERMINAL_OR_SUSPENSION_EVENT"
    assert eq_row["status"] == "TERMINAL_PROCEEDS_UNAVAILABLE"
    gs_row = _action_row(rows, symbol="GSDEL")
    assert gs_row["category"] == "NON_EQUITY_SERIES_OUT_OF_SCOPE"
    assert gs_row["status"] == "NON_EQUITY_SERIES_OUT_OF_SCOPE"
    summary = _read_json(out / "summary.json")
    assert summary["terminal_scan"]["scanned_event_count"] == 2
    assert summary["terminal_scan"]["observed_terminal_event_count"] == 2
    assert summary["terminal_scan"]["admitted_terminal_proceeds_count"] == 0
    assert summary["terminal_scan"]["terminal_proceeds_available"] is False
    gaps = _read_json(out / "gaps.json")
    assert (
        gaps["gap_reasons"]["DELISTING_SUSPENSION_TERMINAL_EVIDENCE_UNAVAILABLE"] == 1
    )
    assert gaps["gap_reasons"]["LAST_PRICE_NOT_TERMINAL_PROCEEDS"] == 1
    assert gaps["terminal_event_count"] == 2
    assert gaps["terminal_proceeds"] == {
        "observed_terminal_event_count": 2,
        "admitted_terminal_proceeds_count": 0,
        "terminal_proceeds_available": False,
        "last_price_not_terminal_proceeds": True,
    }
    by_symbol = {event["symbol"]: event for event in gaps["terminal_events"]}
    assert set(by_symbol) == {"EODEL", "GSDEL"}
    assert by_symbol["GSDEL"]["series"] == "GS"
    assert by_symbol["GSDEL"]["subject"] == "Delisting Of Preference Shares"
    assert by_symbol["GSDEL"]["category"] == "NON_EQUITY_SERIES_OUT_OF_SCOPE"
    assert by_symbol["GSDEL"]["status"] == "NON_EQUITY_SERIES_OUT_OF_SCOPE"
    assert by_symbol["GSDEL"]["markers"] == ["delisting"]
    assert by_symbol["GSDEL"]["event_sha256"] == gs_row["event_sha256"]
    assert by_symbol["EODEL"]["category"] == "TERMINAL_OR_SUSPENSION_EVENT"
    assert by_symbol["EODEL"]["status"] == "TERMINAL_PROCEEDS_UNAVAILABLE"
    assert by_symbol["EODEL"]["markers"] == ["delisting"]
    assert [event["event_sha256"] for event in gaps["terminal_events"]] == sorted(
        row["event_sha256"] for row in rows
    )


def test_every_non_factor_category_and_status_is_preserved(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cases = [
        (
            "Dividend - Rs 2 Per Share",
            "CASH_DIVIDEND_OR_DISTRIBUTION",
            "ENTITLEMENT_NOT_ADMITTED_RETROSPECTIVE_ONLY",
        ),
        (
            "Interim Dividend - Re 1 Per Share",
            "CASH_DIVIDEND_OR_DISTRIBUTION",
            "ENTITLEMENT_NOT_ADMITTED_RETROSPECTIVE_ONLY",
        ),
        (
            "Distribution - Rs 1.50 Per Unit As Interest",
            "CASH_DIVIDEND_OR_DISTRIBUTION",
            "ENTITLEMENT_NOT_ADMITTED_RETROSPECTIVE_ONLY",
        ),
        (
            "Rights 1:1 @ Premium Rs 10/-",
            "RIGHTS_OFFER",
            "ENTITLEMENT_NOT_ADMITTED_TERMS_UNVERIFIED",
        ),
        (
            "Right Issue 1:15 @ Premium Of Rs 333 Per Share",
            "RIGHTS_OFFER",
            "ENTITLEMENT_NOT_ADMITTED_TERMS_UNVERIFIED",
        ),
        ("Buy Back", "BUYBACK", "NO_MANDATORY_HOLDING_ENTITLEMENT"),
        ("Buyback- Tender Offer", "BUYBACK", "NO_MANDATORY_HOLDING_ENTITLEMENT"),
        ("Demerger", "RESTRUCTURING_SCHEME", "TERMS_AND_SUCCESSORS_UNRESOLVED"),
        (
            "Scheme Of Arrangement",
            "RESTRUCTURING_SCHEME",
            "TERMS_AND_SUCCESSORS_UNRESOLVED",
        ),
        (
            "Merger / Demerger",
            "RESTRUCTURING_SCHEME",
            "TERMS_AND_SUCCESSORS_UNRESOLVED",
        ),
        (
            "Capital Reduction",
            "CAPITAL_RECONSTRUCTION",
            "UNSUPPORTED_TERMS",
        ),
        ("Annual General Meeting", "MEETING_ONLY", "NO_ECONOMIC_ENTITLEMENT"),
        ("E-Voting", "MEETING_ONLY", "NO_ECONOMIC_ENTITLEMENT"),
        (
            "Annual General Meeting/Dividend - Rs 2 Per Share",
            "CASH_DIVIDEND_OR_DISTRIBUTION",
            "ENTITLEMENT_NOT_ADMITTED_RETROSPECTIVE_ONLY",
        ),
        ("Annual Book Closure", "UNCLASSIFIED_ACTION", "REQUIRES_REVIEW"),
        ("Cash-Out", "UNCLASSIFIED_ACTION", "REQUIRES_REVIEW"),
    ]
    events = [
        _event(
            symbol=f"NONF{i}",
            isin=_isin(70 + i),
            exDate=f"{i + 1:02d}-May-2024",
            subject=subject,
            faceVal="10",
        )
        for i, (subject, _category, _status) in enumerate(cases)
    ]
    root = tmp_path / "nonfactor"
    _write_snapshot(root, 2024, events)
    out = tmp_path / "out"
    code, _stdout, stderr = _run(_build_args(root, out), capsys)
    assert code == 0, stderr
    rows = _read_csv(out / "actions.csv")
    by_subject = {row["subject"]: row for row in rows}
    for subject, category, status in cases:
        row = by_subject[subject]
        assert row["category"] == category
        assert row["status"] == status
        assert row["factor_kind"] == ""
        assert row["evidence_label"] == ACTION_LABEL
        assert row["decision_time_proven"] == "false"
    summary = _read_json(out / "summary.json")
    assert summary["category_counts"]["CASH_DIVIDEND_OR_DISTRIBUTION"] == 4
    assert summary["category_counts"]["RIGHTS_OFFER"] == 2
    assert summary["category_counts"]["BUYBACK"] == 2
    assert summary["category_counts"]["RESTRUCTURING_SCHEME"] == 3
    assert summary["category_counts"]["CAPITAL_RECONSTRUCTION"] == 1
    assert summary["category_counts"]["MEETING_ONLY"] == 2
    assert summary["category_counts"]["UNCLASSIFIED_ACTION"] == 2
    gaps = _read_json(out / "gaps.json")
    assert gaps["gap_reasons"]["CASH_DIVIDEND_ENTITLEMENT_NOT_ADMITTED"] == 4
    assert gaps["gap_reasons"]["RIGHTS_ENTITLEMENT_NOT_ADMITTED"] == 2
    assert gaps["gap_reasons"]["RESTRUCTURING_TERMS_AND_SUCCESSORS_UNRESOLVED"] == 3
    assert gaps["gap_reasons"]["CAPITAL_RECONSTRUCTION_UNSUPPORTED"] == 1
    assert gaps["gap_reasons"]["UNCLASSIFIED_ACTION_REQUIRES_REVIEW"] == 2


def test_be_series_is_in_scope_and_non_equity_series_are_excluded(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "series"
    _write_snapshot(
        root,
        2024,
        [
            _event(
                symbol="BESP",
                isin=_isin(90),
                series="BE",
                subject="Face Value Split Rs 10 To Rs 2",
                exDate="15-Jan-2024",
            ),
            _event(
                symbol="GSSP",
                isin=_isin(91),
                series="GS",
                subject="Face Value Split Rs 10 To Rs 2",
                exDate="15-Jan-2024",
            ),
            _event(
                symbol="IVDIV",
                isin=_isin(92),
                series="IV",
                subject="Dividend - Rs 2 Per Share",
                exDate="16-Jan-2024",
            ),
        ],
    )
    out = tmp_path / "out"
    code, _stdout, stderr = _run(_build_args(root, out), capsys)
    assert code == 0, stderr
    rows = _read_csv(out / "actions.csv")
    be = _action_row(rows, symbol="BESP")
    assert be["status"] == "RETROSPECTIVE_UNIT_FACTOR_ADMITTED"
    gs = _action_row(rows, symbol="GSSP")
    assert gs["category"] == "NON_EQUITY_SERIES_OUT_OF_SCOPE"
    assert gs["status"] == "NON_EQUITY_SERIES_OUT_OF_SCOPE"
    iv = _action_row(rows, symbol="IVDIV")
    assert iv["category"] == "NON_EQUITY_SERIES_OUT_OF_SCOPE"
    assert iv["status"] == "NON_EQUITY_SERIES_OUT_OF_SCOPE"
    factors = _read_csv(out / "unit_factors.csv")
    assert [row["symbol"] for row in factors] == ["BESP"]
    summary = _read_json(out / "summary.json")
    assert summary["category_counts"]["NON_EQUITY_SERIES_OUT_OF_SCOPE"] == 2
    assert summary["unit_factors"]["admitted_count"] == 1
    assert summary["series_counts"] == {"BE": 1, "EQ": 0, "GS": 1, "IV": 1} or (
        summary["series_counts"]["BE"] == 1
        and summary["series_counts"]["GS"] == 1
        and summary["series_counts"]["IV"] == 1
    )


def test_same_date_same_kind_conflict_vs_split_bonus_composition(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # Conflict scenario: two split candidates and two bonus candidates sharing
    # security/ex-date/series/kind but different subject wording.
    root = tmp_path / "same-date-conflict"
    split_a = _event(
        symbol="SAME",
        isin=_isin(95),
        exDate="20-Jan-2024",
        subject="Face Value Split From Rs 10 To Rs 2",
        faceVal="10",
    )
    split_b = _event(
        symbol="SAME",
        isin=_isin(95),
        exDate="20-Jan-2024",
        subject="Face Value Split From Rs 10 To Rs 5",
        faceVal="10",
    )
    bonus_a = _event(
        symbol="SAMEB",
        isin=_isin(96),
        exDate="20-Jan-2024",
        subject="Bonus 1:1",
        faceVal="10",
    )
    bonus_b = _event(
        symbol="SAMEB",
        isin=_isin(96),
        exDate="20-Jan-2024",
        subject="Bonus 1:2",
        faceVal="10",
    )
    _write_snapshot(root, 2024, [split_a, split_b, bonus_a, bonus_b])
    out = tmp_path / "out-conflict"
    code, _stdout, stderr = _run(_build_args(root, out), capsys)
    assert code == 0, stderr
    summary = _read_json(out / "summary.json")
    assert summary["unit_factors"]["admitted_count"] == 0
    assert summary["unit_factors"]["quarantined_same_date_conflict_count"] == 4
    assert summary["conflicts"]["same_date_unit_factor_conflict_group_count"] == 2
    assert summary["conflicts"]["same_date_unit_factor_conflict_event_count"] == 4
    rows = _read_csv(out / "actions.csv")
    split_rows = [row for row in rows if row["symbol"] == "SAME"]
    assert len(split_rows) == 2
    assert {row["status"] for row in split_rows} == {"SAME_DATE_UNIT_FACTOR_CONFLICT"}
    assert {row["category"] for row in split_rows} == {"EQUITY_SPLIT_UNIT_FACTOR"}
    assert {row["factor_kind"] for row in split_rows} == {"SPLIT"}
    assert {row["same_date_factor_conflict_flag"] for row in split_rows} == {"true"}
    assert {row["same_date_factor_conflict_peer_count"] for row in split_rows} == {"2"}
    split_groups = {row["same_date_factor_conflict_group_id"] for row in split_rows}
    assert len(split_groups) == 1
    bonus_rows = [row for row in rows if row["symbol"] == "SAMEB"]
    assert {row["status"] for row in bonus_rows} == {"SAME_DATE_UNIT_FACTOR_CONFLICT"}
    assert {row["category"] for row in bonus_rows} == {"EQUITY_BONUS_UNIT_FACTOR"}
    assert {row["factor_kind"] for row in bonus_rows} == {"BONUS"}
    bonus_groups = {row["same_date_factor_conflict_group_id"] for row in bonus_rows}
    assert len(bonus_groups) == 1
    assert split_groups != bonus_groups
    assert _read_csv(out / "unit_factors.csv") == []
    gaps = _read_json(out / "gaps.json")
    assert gaps["gap_reasons"]["SAME_DATE_UNIT_FACTOR_CONFLICTS"] == 2
    assert gaps["gap_reasons"]["SAME_DATE_UNIT_FACTOR_CONFLICT_EVENTS"] == 4
    assert len(gaps["same_date_unit_factor_conflict_groups"]) == 2
    for group in gaps["same_date_unit_factor_conflict_groups"]:
        assert group["event_count"] == 2
        assert group["peer_count"] == 2
        assert len(group["event_sha256s"]) == 2
        assert len(group["source_snapshot_indices"]) == 1

    # Legitimate same-date split+bonus pair: both admitted separately and their
    # rational factors compose multiplicatively.
    root2 = tmp_path / "same-date-pair"
    pair_split = _event(
        symbol="PAIR",
        isin=_isin(97),
        exDate="21-Jan-2024",
        subject="Face Value Split From Rs 10 To Rs 2",
        faceVal="10",
    )
    pair_bonus = _event(
        symbol="PAIR",
        isin=_isin(97),
        exDate="21-Jan-2024",
        subject="Bonus 1:1",
        faceVal="10",
    )
    _write_snapshot(root2, 2024, [pair_split, pair_bonus])
    out2 = tmp_path / "out-pair"
    code, _stdout, stderr = _run(_build_args(root2, out2), capsys)
    assert code == 0, stderr
    summary2 = _read_json(out2 / "summary.json")
    assert summary2["unit_factors"]["admitted_count"] == 2
    assert summary2["conflicts"]["same_date_unit_factor_conflict_group_count"] == 0
    factors = _read_csv(out2 / "unit_factors.csv")
    assert len(factors) == 2
    by_kind = {row["factor_kind"]: row for row in factors}
    assert by_kind["SPLIT"]["price_factor_numerator"] == "1"
    assert by_kind["SPLIT"]["price_factor_denominator"] == "5"
    assert by_kind["SPLIT"]["share_multiplier_numerator"] == "5"
    assert by_kind["SPLIT"]["share_multiplier_denominator"] == "1"
    assert by_kind["BONUS"]["price_factor_numerator"] == "1"
    assert by_kind["BONUS"]["price_factor_denominator"] == "2"
    assert by_kind["BONUS"]["share_multiplier_numerator"] == "2"
    assert by_kind["BONUS"]["share_multiplier_denominator"] == "1"
    composed_price = (
        int(by_kind["SPLIT"]["price_factor_numerator"])
        * int(by_kind["BONUS"]["price_factor_numerator"])
    ) / (
        int(by_kind["SPLIT"]["price_factor_denominator"])
        * int(by_kind["BONUS"]["price_factor_denominator"])
    )
    composed_mult = (
        int(by_kind["SPLIT"]["share_multiplier_numerator"])
        * int(by_kind["BONUS"]["share_multiplier_numerator"])
    ) / (
        int(by_kind["SPLIT"]["share_multiplier_denominator"])
        * int(by_kind["BONUS"]["share_multiplier_denominator"])
    )
    assert composed_price == 1 / 10
    assert composed_mult == 10


def test_missing_isin_nonfactor_gap_and_factor_quarantine(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "missing-isin"
    events = [
        _event(
            symbol="MISSNONF",
            isin="-",
            subject="Annual General Meeting",
            exDate="15-Jan-2024",
        ),
        _event(
            symbol="MISSBLANK",
            isin="",
            subject="Dividend - Rs 2 Per Share",
            exDate="16-Jan-2024",
        ),
        _event(
            symbol="MISSFACT",
            isin="-",
            subject="Face Value Split Rs 10 To Rs 2",
            exDate="17-Jan-2024",
            faceVal="10",
        ),
    ]
    _write_snapshot(root, 2024, events)
    out = tmp_path / "out"
    code, _stdout, stderr = _run(_build_args(root, out), capsys)
    assert code == 0, stderr
    summary = _read_json(out / "summary.json")
    assert summary["missing_isin"] == {
        "canonical_event_count": 3,
        "raw_event_count": 3,
        "factor_candidate_event_count": 1,
        "factor_quarantined_event_count": 1,
        "nonfactor_event_count": 2,
    }
    rows = _read_csv(out / "actions.csv")
    nonf = _action_row(rows, symbol="MISSNONF")
    assert nonf["category"] == "MEETING_ONLY"
    assert nonf["status"] == "NO_ECONOMIC_ENTITLEMENT"
    assert nonf["isin"] == "-"
    blank = _action_row(rows, symbol="MISSBLANK")
    assert blank["category"] == "CASH_DIVIDEND_OR_DISTRIBUTION"
    assert blank["status"] == "ENTITLEMENT_NOT_ADMITTED_RETROSPECTIVE_ONLY"
    assert blank["isin"] == ""
    factor = _action_row(rows, symbol="MISSFACT")
    assert factor["category"] == "EQUITY_SPLIT_UNIT_FACTOR"
    assert factor["status"] == "ISIN_UNAVAILABLE_QUARANTINED"
    assert factor["factor_kind"] == "SPLIT"
    assert factor["isin_available"] == "false"
    assert factor["isin_normalized"] == "UNAVAILABLE"
    assert _read_csv(out / "unit_factors.csv") == []
    gaps = _read_json(out / "gaps.json")
    assert gaps["gap_reasons"]["MISSING_ISIN"] == 3
    assert gaps["missing_isin"] == summary["missing_isin"]


# ---------------------------------------------------------------------------
# Terminal markers, publication timestamps and gaps
# ---------------------------------------------------------------------------


def test_terminal_suspension_markers_emit_no_proceeds_and_scan_all_events(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "terminal"
    events = [
        _event(
            symbol="DELIST",
            isin=_isin(101),
            exDate="15-Jan-2024",
            subject="Delisting Of Equity Shares",
        ),
        _event(
            symbol="SUSP",
            isin=_isin(102),
            exDate="16-Jan-2024",
            subject="Suspension Of Trading",
        ),
        _event(
            symbol="SUSP2",
            isin=_isin(103),
            exDate="17-Jan-2024",
            subject="Trading Suspended",
        ),
        _event(
            symbol="STRUCK",
            isin=_isin(104),
            exDate="18-Jan-2024",
            subject="Annual General Meeting",
            comp="Struck Off Company Limited",
        ),
        _event(
            symbol="WIND",
            isin=_isin(105),
            exDate="19-Jan-2024",
            subject="Winding Up Petition",
        ),
        _event(
            symbol="LIQ",
            isin=_isin(106),
            exDate="20-Jan-2024",
            subject="Liquidation Proceedings",
        ),
        _event(
            symbol="DISS",
            isin=_isin(107),
            exDate="21-Jan-2024",
            subject="Dissolution Of Company",
        ),
        _event(
            symbol="TERMFACT",
            isin=_isin(108),
            exDate="22-Jan-2024",
            subject="Delisting Bonus 1:1",
        ),
        _event(
            symbol="BENIGN",
            isin=_isin(109),
            exDate="23-Jan-2024",
            subject="Interest Payment",
            comp="Solidity Industries Limited",
        ),
        _event(
            symbol="BENIGN2",
            isin=_isin(110),
            exDate="24-Jan-2024",
            subject="Dividend - Re 1 Per Share",
            comp="Delistech Industries Limited",
        ),
    ]
    _write_snapshot(root, 2024, events)
    out = tmp_path / "out"
    code, _stdout, stderr = _run(_build_args(root, out), capsys)
    assert code == 0, stderr
    rows = _read_csv(out / "actions.csv")
    terminal_rows = [
        row for row in rows if row["category"] == "TERMINAL_OR_SUSPENSION_EVENT"
    ]
    assert len(terminal_rows) == 8
    for row in terminal_rows:
        assert row["status"] == "TERMINAL_PROCEEDS_UNAVAILABLE"
    assert _action_row(rows, symbol="TERMFACT")["factor_kind"] == ""
    assert _action_row(rows, symbol="BENIGN")["category"] == (
        "CASH_DIVIDEND_OR_DISTRIBUTION"
    )
    assert _action_row(rows, symbol="BENIGN2")["category"] == (
        "CASH_DIVIDEND_OR_DISTRIBUTION"
    )
    summary = _read_json(out / "summary.json")
    assert summary["terminal_scan"]["scanned_event_count"] == len(events)
    assert summary["terminal_scan"]["observed_terminal_event_count"] == 8
    assert summary["terminal_scan"]["admitted_terminal_proceeds_count"] == 0
    assert summary["terminal_scan"]["terminal_proceeds_available"] is False
    gaps = _read_json(out / "gaps.json")
    assert (
        gaps["gap_reasons"]["DELISTING_SUSPENSION_TERMINAL_EVIDENCE_UNAVAILABLE"] == 1
    )
    assert gaps["gap_reasons"]["LAST_PRICE_NOT_TERMINAL_PROCEEDS"] == 1
    assert gaps["terminal_event_count"] == 8
    assert len(gaps["terminal_events"]) == 8
    assert gaps["terminal_proceeds"] == {
        "observed_terminal_event_count": 8,
        "admitted_terminal_proceeds_count": 0,
        "terminal_proceeds_available": False,
        "last_price_not_terminal_proceeds": True,
    }
    expected_shas = sorted(row["event_sha256"] for row in terminal_rows)
    assert [event["event_sha256"] for event in gaps["terminal_events"]] == expected_shas


def test_publication_timestamps_null_and_present_are_counted_and_gapped(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "timestamps"
    events = [
        _event(
            symbol="TSNULL",
            isin=_isin(120),
            exDate="15-Jan-2024",
            caBroadcastDate=None,
        ),
        _event(
            symbol="TSTZ",
            isin=_isin(121),
            exDate="16-Jan-2024",
            caBroadcastDate="2024-01-10T10:30:00+05:30",
        ),
        _event(
            symbol="TSZ",
            isin=_isin(122),
            exDate="17-Jan-2024",
            caBroadcastDate="2024-01-10T05:00:00Z",
        ),
    ]
    _write_snapshot(root, 2024, events)
    out = tmp_path / "out"
    code, _stdout, stderr = _run(_build_args(root, out), capsys)
    assert code == 0, stderr
    summary = _read_json(out / "summary.json")
    assert summary["publication_timestamps"] == {
        "canonical_event_count": 3,
        "events_with_timestamp": 2,
        "events_without_timestamp": 1,
        "all_null": False,
    }
    rows = _read_csv(out / "actions.csv")
    assert _action_row(rows, symbol="TSNULL")["ca_broadcast_date"] == ""
    assert (
        _action_row(rows, symbol="TSTZ")["ca_broadcast_date"]
        == "2024-01-10T10:30:00+05:30"
    )
    assert _action_row(rows, symbol="TSZ")["ca_broadcast_date"] == (
        "2024-01-10T05:00:00Z"
    )
    gaps = _read_json(out / "gaps.json")
    assert gaps["gap_reasons"]["RETROSPECTIVE_ONLY_NO_PUBLICATION_TIMESTAMPS"] == 1
    assert gaps["publication_timestamps"]["events_with_timestamp"] == 2
    assert gaps["publication_timestamps"]["events_without_timestamp"] == 1
    assert gaps["publication_timestamps"]["gap_reason"] == (
        "RETROSPECTIVE_ONLY_NO_PUBLICATION_TIMESTAMPS"
    )


def test_gaps_report_all_reason_keys_pre2013_and_series_notes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "gaps"
    _write_snapshot(
        root,
        2024,
        [
            _event(symbol="DIV", isin=_isin(130), exDate="15-Jan-2024"),
            _event(
                symbol="GS",
                isin=_isin(131),
                exDate="16-Jan-2024",
                series="GS",
                subject="Bonus 1:1",
            ),
        ],
    )
    out = tmp_path / "out"
    code, _stdout, stderr = _run(_build_args(root, out), capsys)
    assert code == 0, stderr
    gaps = _read_json(out / "gaps.json")
    assert gaps["schema"] == GAPS_SCHEMA
    assert gaps["schema_version"] == 1
    assert gaps["evidence"]["decision_time_proven"] is False
    assert gaps["evidence"]["unit_factor_label"] == UNIT_LABEL
    assert set(gaps["gap_reasons"]) == GAP_REASON_KEYS
    for key, value in gaps["gap_reasons"].items():
        assert isinstance(value, int), key
    assert gaps["gap_reasons"]["UNAVAILABLE_PRE_2013_CORPORATE_ACTIONS"] == 1
    assert (
        gaps["gap_reasons"]["DELISTING_SUSPENSION_TERMINAL_EVIDENCE_UNAVAILABLE"] == 1
    )
    assert gaps["gap_reasons"]["LAST_PRICE_NOT_TERMINAL_PROCEEDS"] == 1
    assert gaps["gap_reasons"]["RETROSPECTIVE_ONLY_NO_PUBLICATION_TIMESTAMPS"] == 2
    assert gaps["gap_reasons"]["ACTION_TERM_CONFLICT_GROUPS"] == 0
    assert gaps["gap_reasons"]["ACTION_TERM_CONFLICT_VARIANTS"] == 0
    assert gaps["gap_reasons"]["SAME_DATE_UNIT_FACTOR_CONFLICTS"] == 0
    assert gaps["gap_reasons"]["SAME_DATE_UNIT_FACTOR_CONFLICT_EVENTS"] == 0
    assert gaps["gap_reasons"]["MISSING_ISIN"] == 0
    assert gaps["pre2013_corporate_actions"]["reason"] == (
        "UNAVAILABLE_PRE_2013_CORPORATE_ACTIONS"
    )
    assert gaps["pre2013_corporate_actions"]["pre2013_snapshot_count"] == 0
    assert gaps["pre2013_corporate_actions"]["pre2013_canonical_event_count"] == 0
    assert gaps["pre2013_corporate_actions"]["earliest_retained_year"] == 2024
    assert gaps["pre2013_corporate_actions"]["earliest_retained_ex_date"] == (
        "2024-01-15"
    )
    assert gaps["series_coverage"]["in_scope_series"] == ["BE", "EQ"]
    assert gaps["series_coverage"]["observed_series"] == ["EQ", "GS"]
    assert gaps["series_coverage"]["out_of_scope_series"] == ["GS"]
    assert gaps["series_coverage"]["out_of_scope_canonical_event_count"] == 1
    assert "note" in gaps["series_coverage"]
    assert "note" in gaps["pre2013_corporate_actions"]
    assert gaps["terminal_events"] == []
    assert gaps["action_term_conflict_groups"] == []
    assert gaps["same_date_unit_factor_conflict_groups"] == []


# ---------------------------------------------------------------------------
# Determinism, artifacts, containment and immutability
# ---------------------------------------------------------------------------


def test_outputs_are_byte_identical_sorted_sanitized_and_lf_terminated(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "determinism"
    events = [
        _event(
            symbol="ZETA",
            isin=_isin(140),
            exDate="20-Jan-2024",
            subject="Face Value Split Rs 10 To Rs 2",
            comp="Zeta Company Limited",
            faceVal="2",
        ),
        _event(
            symbol="ALPHA",
            isin=_isin(141),
            exDate="15-Jan-2024",
            subject="Dividend - Rs 2 Per Share",
            comp="Alpha Company Limited",
        ),
        _event(
            symbol="BETA",
            isin=_isin(142),
            exDate="16-Jan-2024",
            subject="Bonus Issue 1 : 1",
            comp="Beta Company Limited",
            faceVal="10",
        ),
    ]
    _write_snapshot(root, 2024, events)
    out1 = tmp_path / "out-one"
    out2 = tmp_path / "out-two"
    code1, stdout1, stderr1 = _run(_build_args(root, out1), capsys)
    code2, stdout2, stderr2 = _run(_build_args(root, out2), capsys)
    assert code1 == 0, stderr1
    assert code2 == 0, stderr2
    assert stderr1 == stderr2 == ""
    assert stdout1 == stdout2
    assert len(stdout1.splitlines()) == 1
    assert "status=ok" in stdout1
    assert f"schema={SCHEMA}" in stdout1
    assert "summary_sha256=" in stdout1
    _assert_no_private_path(stdout1, root, out1, out2)
    for name in ("summary.json", "actions.csv", "unit_factors.csv", "gaps.json"):
        left = (out1 / name).read_bytes()
        right = (out2 / name).read_bytes()
        assert left == right
        assert left.endswith(b"\n")
        assert b"\r\n" not in left
        assert b"\t" not in left
        assert "None" not in left.decode("utf-8")
        _assert_no_private_path(left.decode("utf-8"), root, out1, out2)
        assert stat.S_IMODE((out1 / name).stat().st_mode) == 0o644
        assert stat.S_IMODE((out2 / name).stat().st_mode) == 0o644
        if name.endswith(".json"):
            text = left.decode("utf-8")
            assert all(ord(char) < 128 for char in text)
            canonical = (
                json.dumps(
                    json.loads(text),
                    sort_keys=True,
                    indent=2,
                    ensure_ascii=True,
                )
                + "\n"
            )
            assert text == canonical
    summary = _read_json(out1 / "summary.json")
    assert summary["schema"] == SCHEMA
    assert summary["schema_version"] == 1
    assert summary["evidence"] == {
        "action_label": ACTION_LABEL,
        "unit_factor_label": UNIT_LABEL,
        "decision_time_proven": False,
        "retrospective_only": True,
    }
    assert summary["inputs"]["read_only"] is True
    assert summary["inputs"]["network_access"] is False
    assert (
        summary["artifacts"]["actions_sha256"]
        == hashlib.sha256((out1 / "actions.csv").read_bytes()).hexdigest()
    )
    assert (
        summary["artifacts"]["unit_factors_sha256"]
        == hashlib.sha256((out1 / "unit_factors.csv").read_bytes()).hexdigest()
    )
    assert (
        summary["artifacts"]["gaps_sha256"]
        == hashlib.sha256((out1 / "gaps.json").read_bytes()).hexdigest()
    )
    assert summary["gaps"]["report_sha256"] == summary["artifacts"]["gaps_sha256"]
    assert summary["gaps"]["reason_count"] == len(GAP_REASON_KEYS)
    for digest_key in (
        "manifest_sha256",
        "raw_events_sha256",
        "full_field_records_sha256",
        "canonical_events_sha256",
    ):
        digest = summary["inputs"]["digests"][digest_key]
        assert len(digest) == 64
        int(digest, 16)
    rows = _read_csv(out1 / "actions.csv")
    assert [row["symbol"] for row in rows] == ["ALPHA", "BETA", "ZETA"]
    assert [row["ex_date"] for row in rows] == [
        "15-Jan-2024",
        "16-Jan-2024",
        "20-Jan-2024",
    ]
    assert all(row["evidence_label"] == ACTION_LABEL for row in rows)
    assert all(row["decision_time_proven"] == "false" for row in rows)
    header = _csv_header(out1 / "actions.csv")
    assert header[0] == "event_sha256"
    assert "face_value_observations" in header
    assert "decision_time_proven" in header
    factor_header = _csv_header(out1 / "unit_factors.csv")
    assert "parsed_old_face_value" in factor_header
    assert "decision_time_proven" in factor_header
    # Summary/gaps carry no raw snapshot company submissions or source paths.
    summary_text = (out1 / "summary.json").read_text(encoding="utf-8")
    assert "Alpha Company Limited" not in summary_text
    assert "Alpha Industries Limited" not in summary_text
    assert "retrieved_at" not in summary_text
    assert "2026-12-25T" not in summary_text


def test_optional_outputs_absent_have_null_hashes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "optional"
    _write_snapshot(root, 2024, [_event()])
    only_out = tmp_path / "only-json"
    code, stdout, stderr = _run(_build_args(root, only_out, outputs=("json",)), capsys)
    assert code == 0, stderr
    assert sorted(path.name for path in only_out.iterdir()) == ["summary.json"]
    summary = _read_json(only_out / "summary.json")
    assert summary["artifacts"] == {
        "actions_sha256": None,
        "unit_factors_sha256": None,
        "gaps_sha256": None,
    }
    assert summary["gaps"]["report_sha256"] is None
    assert summary["gaps"]["reason_count"] == len(GAP_REASON_KEYS)
    _assert_no_private_path(stdout, root, only_out)

    subset_out = tmp_path / "subset"
    code, stdout, stderr = _run(
        _build_args(root, subset_out, outputs=("json", "actions")), capsys
    )
    assert code == 0, stderr
    assert sorted(path.name for path in subset_out.iterdir()) == [
        "actions.csv",
        "summary.json",
    ]
    summary2 = _read_json(subset_out / "summary.json")
    assert summary2["artifacts"]["actions_sha256"] is not None
    assert summary2["artifacts"]["unit_factors_sha256"] is None
    assert summary2["artifacts"]["gaps_sha256"] is None
    assert summary2["gaps"]["report_sha256"] is None


def test_output_containment_overwrite_symlink_and_input_immutability(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "containment"
    snapshot_path, _digest, _payload = _write_snapshot(root, 2024, [_event()])
    out = tmp_path / "out"
    out.mkdir()

    # Output inside data root rejected, including directly over a snapshot.
    for target in (root / "summary.json", snapshot_path):
        code, _stdout, stderr = _run(
            [
                "build",
                "--data-root",
                str(root),
                "--output-json",
                str(target),
            ],
            capsys,
        )
        assert code == 2
        assert stderr.startswith("error: ")
        _assert_no_private_path(stderr, root, out)
        assert not (root / "summary.json").exists()
    assert snapshot_path.read_bytes() == _payload

    # Duplicate output paths rejected.
    same = out / "same.json"
    code, _stdout, stderr = _run(
        [
            "build",
            "--data-root",
            str(root),
            "--output-json",
            str(same),
            "--output-actions",
            str(same),
        ],
        capsys,
    )
    assert code == 2
    assert not same.exists()

    # Existing output symlink rejected and target untouched.
    target = out / "target.json"
    link = out / "link.json"
    link.symlink_to(target)
    code, _stdout, stderr = _run(
        [
            "build",
            "--data-root",
            str(root),
            "--output-json",
            str(link),
        ],
        capsys,
    )
    assert code == 2
    assert not target.exists()
    assert link.is_symlink()

    # Existing output directory rejected.
    directory_target = out / "dir"
    directory_target.mkdir()
    code, _stdout, stderr = _run(
        [
            "build",
            "--data-root",
            str(root),
            "--output-json",
            str(directory_target),
        ],
        capsys,
    )
    assert code == 2

    # Existing hardlink outside the data root that aliases an input snapshot
    # is rejected as an input overwrite.
    hardlink = out / "hardlink.json"
    os.link(snapshot_path, hardlink)
    code, _stdout, stderr = _run(
        [
            "build",
            "--data-root",
            str(root),
            "--output-json",
            str(hardlink),
        ],
        capsys,
    )
    assert code == 2
    assert hardlink.read_bytes() == _payload

    # Successful run leaves the whole data root byte/mtime/mode identical.
    before_root = _tree(root)
    out_ok = tmp_path / "out-ok"
    code, _stdout, stderr = _run(_build_args(root, out_ok), capsys)
    assert code == 0, stderr
    assert _tree(root) == before_root
    for path in _output_paths(out_ok).values():
        assert stat.S_IMODE(path.stat().st_mode) == 0o644

    # Existing regular output files can be atomically overwritten.
    previous = (out_ok / "summary.json").read_bytes()
    (out_ok / "summary.json").chmod(0o600)
    code, _stdout, stderr = _run(_build_args(root, out_ok), capsys)
    assert code == 0, stderr
    assert (out_ok / "summary.json").read_bytes() == previous
    assert stat.S_IMODE((out_ok / "summary.json").stat().st_mode) == 0o644


def test_cli_sanitized_status_errors_and_invalid_arguments(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "cli"
    _write_snapshot(root, 2024, [_event()])
    out = tmp_path / "out"
    for bad_args in (
        [],
        ["wrong"],
        ["build", "--data-root", str(root)],
        [
            "build",
            "--data-root",
            str(tmp_path / "missing-root"),
            "--output-json",
            str(out / "summary.json"),
        ],
        [
            "build",
            "--data-root",
            str(root),
            "--output-json",
            str(out / "summary.json"),
            "--unknown-flag",
        ],
    ):
        code, stdout, stderr = _run(bad_args, capsys)
        assert code == 2
        assert stdout == ""
        assert stderr.startswith("error: ")
        assert stderr.count("\n") == 1
        _assert_no_private_path(stdout + stderr, root, out)
    code, stdout, stderr = _run(_build_args(root, out), capsys)
    assert code == 0, stderr
    assert stderr == ""
    assert stdout.count("\n") == 1
    _assert_no_private_path(stdout, root, out)


def test_year_counts_category_status_and_manifest_consistency(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "consistency"
    _write_snapshot(
        root,
        2024,
        [
            _event(symbol="A1", isin=_isin(150), exDate="15-Jan-2024"),
            _event(
                symbol="A2",
                isin=_isin(151),
                exDate="16-Jan-2024",
                subject="Face Value Split Rs 10 To Rs 2",
            ),
            _event(
                symbol="A3",
                isin=_isin(152),
                exDate="17-Jan-2024",
                series="GS",
                subject="Dividend - Rs 2 Per Share",
            ),
        ],
    )
    _write_snapshot(
        root,
        2025,
        [
            _event(
                symbol="B1",
                isin=_isin(153),
                exDate="15-Jan-2025",
                subject="Bonus 1:2",
            ),
            _event(
                symbol="B2",
                isin=_isin(154),
                exDate="16-Jan-2025",
                subject="Face Value Split Rs 10 To Rs 5",
            ),
        ],
    )
    out = tmp_path / "out"
    code, _stdout, stderr = _run(_build_args(root, out), capsys)
    assert code == 0, stderr
    summary = _read_json(out / "summary.json")
    assert summary["inputs"]["snapshot_count"] == 2
    assert summary["inputs"]["year_count"] == 2
    assert summary["inputs"]["years"] == [2024, 2025]
    assert summary["inputs"]["raw_event_count"] == 5
    assert summary["inputs"]["full_field_record_count"] == 5
    assert summary["inputs"]["canonical_event_count"] == 5
    assert summary["coverage"]["min_ex_date"] == "2024-01-15"
    assert summary["coverage"]["max_ex_date"] == "2025-01-16"
    year_2024 = summary["year_counts"]["2024"]
    assert year_2024["snapshot_count"] == 1
    assert year_2024["raw_event_count"] == 3
    assert year_2024["canonical_event_count"] == 3
    assert year_2024["series_counts"] == {"EQ": 2, "GS": 1}
    assert year_2024["category_counts"]["CASH_DIVIDEND_OR_DISTRIBUTION"] == 1
    assert year_2024["category_counts"]["NON_EQUITY_SERIES_OUT_OF_SCOPE"] == 1
    assert year_2024["category_counts"]["EQUITY_SPLIT_UNIT_FACTOR"] == 1
    year_2025 = summary["year_counts"]["2025"]
    assert year_2025["raw_event_count"] == 2
    assert year_2025["category_counts"]["EQUITY_BONUS_UNIT_FACTOR"] == 1
    assert year_2025["category_counts"]["EQUITY_SPLIT_UNIT_FACTOR"] == 1
    assert summary["category_counts"]["EQUITY_SPLIT_UNIT_FACTOR"] == 2
    assert summary["category_counts"]["EQUITY_BONUS_UNIT_FACTOR"] == 1
    assert summary["status_counts"]["RETROSPECTIVE_UNIT_FACTOR_ADMITTED"] == 3
    assert summary["status_counts"]["CONFLICT_QUARANTINED"] == 0
    assert summary["status_counts"]["ISIN_UNAVAILABLE_QUARANTINED"] == 0
    assert summary["status_counts"]["SAME_DATE_UNIT_FACTOR_CONFLICT"] == 0
    assert summary["category_counts"]["MEETING_ONLY"] == 0
    for entry in summary["inputs"]["manifest"]:
        assert set(entry) == {
            "index",
            "year",
            "sha256",
            "bytes",
            "raw_event_count",
            "full_field_record_count",
            "canonical_event_count",
        }
        assert entry["raw_event_count"] >= entry["canonical_event_count"] >= 1
        assert entry["full_field_record_count"] >= entry["canonical_event_count"]
