import json
from datetime import date
from pathlib import Path

import delivery_weekend_preview as study
import pytest

DAY = date(2026, 12, 18)


def fixture(monkeypatch):
    data = json.loads(
        Path(__file__)
        .with_name("delivery_weekend_preview_2026-12-18.json")
        .read_bytes()
    )

    def source(root, day, target):
        return data["dates"][(target - day).days - 1]

    monkeypatch.setattr(study.research, "_paper_forward_date", source)
    return data


def test_published_plan_only(monkeypatch):
    expected = fixture(monkeypatch)
    result = study.preview(None, DAY)
    assert result == expected
    assert not result["confirmed"] and not result["entry_authorized"]
    assert result["possible_open"] == "2026-12-21T03:45:00+00:00"
    assert result["dates"][-1]["target_normal_t1_settlement_number"] == 2026240


@pytest.mark.parametrize(
    "status", ["SCHEDULED_TRADING", "UNKNOWN", "UNRESOLVED_EXCEPTION", "CONFLICT"]
)
def test_weekend_must_be_checked(monkeypatch, status):
    data = fixture(monkeypatch)
    data["dates"][1]["status"] = status
    result = study.preview(None, DAY)
    assert len(result["dates"]) == 2 and result["possible_open"] is None


def test_release_conflict(monkeypatch):
    data = fixture(monkeypatch)
    data["dates"][2]["sources"][1]["sha256"] = "a" * 64
    with pytest.raises(ValueError, match="changed"):
        study.preview(None, DAY)
