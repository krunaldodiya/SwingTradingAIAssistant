from __future__ import annotations

from pathlib import Path

from swing_trading_ai_assistant.historical_evaluation import (
    research_profiles as profiles,
)

profiles._ensure_repo_imports()

import selective_universe_report as report  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
RESEARCH = ROOT / "research" / "rotation_challenger"
GENERATED_CSV = (
    "selective_sizing_pooled_comparison_v1_summary.csv",
    "selective_sizing_pooled_comparison_v1_monthly.csv",
    "selective_sizing_pooled_comparison_v1_annual.csv",
    "selective_universe_comparison_v1.csv",
)


def test_pooled_comparison_csv_artifacts_use_lf_line_endings() -> None:
    for name in GENERATED_CSV:
        raw = (RESEARCH / name).read_bytes()
        assert b"\r" not in raw, name
        assert raw.endswith(b"\n"), name


def test_report_csv_writer_uses_lf_line_endings(tmp_path: Path) -> None:
    target = tmp_path / "sample.csv"
    report._write_csv(target, [{"a": 1, "b": "two"}])
    assert target.read_bytes() == b"a,b\n1,two\n"
