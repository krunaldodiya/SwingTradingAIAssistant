import delivery_sale_paths as paths
import pytest


def test_truncated_or_invalid_sale_path(monkeypatch):
    monkeypatch.setattr(paths, "excluded", lambda *_: False)
    monkeypatch.setattr(paths, "quote", lambda _, d, f: 100 if d == 0 else 120)
    data = {"S": None}

    def get(n, price, capacity):
        return paths.measure(
            "S", price, 10, list(range(n)), data, None, lambda *_: capacity
        )

    assert get(20, 100, 1e9)[0] == "incomplete"
    with pytest.raises(ValueError, match="price"):
        get(21, 99, 1e9)
    assert get(21, 100, 1)[0] == "capacity"
    assert get(21, 100, 1e9) == ("measured", 120)
    monkeypatch.setattr(paths, "excluded", lambda *_: True)
    assert get(21, 100, 1e9)[0] == "event"
