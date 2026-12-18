import pytest
from delivery_protected_slots import protect


@pytest.mark.parametrize("size", range(1, 7))
def test_native_prefix_cannot_be_displaced(size):
    targets = dict.fromkeys("ABCDEF"[:size], 0.05)
    sectors = dict(
        zip(
            "ABCDEFXY",
            ["bank", "bank", "tech", "energy", "health", "health", "bank", "health"],
            strict=True,
        )
    )
    original = targets.copy()
    actual = protect({"X": 2, "Y": 1}, ["X", "Y"], targets, sectors, set())
    assert list(actual) == list("ABCDEY"[:size])
    assert set(actual.values()) == {0.05}
    assert targets == original


def test_lower_slots_respect_vetoes():
    targets = dict.fromkeys("ABCDEF", 0.1)
    sectors = dict(
        zip(
            "ABCDEFX",
            ["bank", "bank", "tech", "energy", "health", "health", "health"],
            strict=True,
        )
    )
    for name in ["F", "X"]:
        assert protect({"X": 4}, ["X"], targets, sectors, {name}) == targets
