from types import SimpleNamespace

import pytest
from delivery_predecessor_check import read_close
from delivery_predecessor_risk import join


def test_no_early_link_and_no_double_adjustment():
    before = dict.fromkeys(range(65), 500)
    before[60] = 105
    after = {61: 106, 62: 109, 63: 110}
    assert not join(range(61), 61, before, after)
    values = join(range(1, 62), 61, before, after)
    assert len(values) == 60
    assert values[-2:] == pytest.approx((0.05, 106 / 105 - 1))
    after[62] = 2
    assert join(range(1, 62), 61, before, after) == values
    assert (
        join(range(60, 121), 61, before, dict.fromkeys(range(61, 121), 105))
        == (0,) * 60
    )
    del before[59]
    assert not join(range(1, 62), 61, before, after)


def test_archive_rejects_wrong_security_duplicate_and_tampering():
    row = SimpleNamespace(symbol="A", isin="old", series="EQ", volume=1, close=50)
    data = SimpleNamespace(session=1, sha256="digest", rows=[row], invalid_keys=set())
    assert read_close(data, 1, "digest", "A", "old") == 50
    with pytest.raises(ValueError, match="invalid quote"):
        read_close(data, 1, "digest", "A", "new")
    with pytest.raises(ValueError, match="archive mismatch"):
        read_close(data, 1, "different", "A", "old")
    data.rows.append(row)
    with pytest.raises(ValueError, match="ambiguous"):
        read_close(data, 1, "digest", "A", "old")
