from types import SimpleNamespace

import delivery_schedule_bridge as bridge
import pytest


def test_schedule_guard():
    book = SimpleNamespace(fills=[], planner=lambda p: p, executor=lambda x: x)
    engine = SimpleNamespace(precommitted=SimpleNamespace(execute=1))
    args = (
        engine,
        book,
        [1, 2],
        0,
        book,
        0,
        "breadth_buffer",
        book.fills,
        None,
        [1, 2],
    )
    assert bridge.five_execution(*args) == (0, 1)
    for index, value in [(5, 25), (6, "other"), (7, []), (8, {}), (9, [1])]:
        wrong = list(args)
        wrong[index] = value
        with pytest.raises(ValueError):
            bridge.five_execution(*wrong)


def test_attestation():
    row = {"valid": True, "fills_sha256": "a", "nav_sha256": "b"}
    bridge.match(row, row)
    for key in row:
        with pytest.raises(ValueError):
            bridge.match(row, {**row, key: False})
