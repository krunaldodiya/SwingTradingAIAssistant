import base64
import hashlib
import json
from datetime import UTC, date, datetime

import pytest

from swing_trading_ai_assistant.historical_evaluation.bounded_actions import retain


def test_bounded_response_preserves_bytes_without_claiming_completeness(tmp_path):
    start, end = date(2026, 12, 8), date(2026, 12, 15)
    raw = b'[{"symbol":"ABC", "isin":"INE002A01018", "exDate":"10-Dec-2026"}]'
    stamp = datetime(2026, 12, 16, 3, tzinfo=UTC)
    first = retain(tmp_path, start, end, raw, stamp, "Wed, 16 Dec 2026 03:00:00 GMT")
    assert (
        retain(tmp_path, start, end, raw, stamp, "Wed, 16 Dec 2026 03:00:00 GMT")[
            "identity"
        ]
        == first["identity"]
    )
    stored = json.loads(
        (
            tmp_path / "strategy-action-evidence" / f"{first['identity']}.json"
        ).read_text()
    )
    assert base64.b64decode(stored["response_base64"]) == raw
    assert stored["manifest"]["response_sha256"] == hashlib.sha256(raw).hexdigest()
    assert stored["manifest"]["completeness"].startswith("UNVERIFIED")
    changed = retain(
        tmp_path, start, end, b"[]", stamp, "Wed, 16 Dec 2026 03:00:00 GMT"
    )
    assert changed["identity"] != first["identity"]
    assert len(list((tmp_path / "strategy-action-evidence").glob("*.json"))) == 2
    with pytest.raises(ValueError, match="outside"):
        retain(
            tmp_path,
            start,
            end,
            b'[{"symbol":"ABC","exDate":"16-Dec-2026"}]',
            stamp,
            None,
        )
