import csv
import io
from datetime import date

import pytest
from daily_delivery_fee_evidence import delivery_fill_csv, retain_delivery_fill_csv


def test_private_delivery_ledger_has_stable_identity_original_value_and_owner_access(
    tmp_path,
):
    day = date(2026, 12, 14)
    fills = [(day, "OPEN", "A", "BUY", 2, 100, 0.25, "5")]
    content = delivery_fill_csv(fills, {"A": "INE002A01018"}, 25)
    assert list(csv.DictReader(io.StringIO(content))) == [
        {
            "date": str(day),
            "side": "BUY",
            "security_id": "INE002A01018",
            "allocation": "5",
            "shares": "2",
            "traded_value_inr": "200",
            "original_fee_inr": "0.25",
        }
    ]
    (tmp_path / "reports").mkdir()
    output = retain_delivery_fill_csv(tmp_path, content, 25)
    assert output.stat().st_mode & 0o777 == 0o600
    assert output.parent.stat().st_mode & 0o777 == 0o700
    assert retain_delivery_fill_csv(tmp_path, content, 25) == output
    with pytest.raises(ValueError, match="differs or is unsafe"):
        retain_delivery_fill_csv(tmp_path, content + "\n", 25)
    with pytest.raises(ValueError, match="stable security"):
        delivery_fill_csv(fills, {}, 25)
    with pytest.raises(ValueError, match="original fee"):
        delivery_fill_csv(fills, {"A": "INE002A01018"}, 50)

    with pytest.raises(ValueError, match="quantity"):
        delivery_fill_csv(
            [(day, "OPEN", "A", "BUY", 0.5, 100, 0.0625, "5")],
            {"A": "INE002A01018"},
            25,
        )
