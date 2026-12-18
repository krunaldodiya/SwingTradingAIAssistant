from types import SimpleNamespace

from delivery_window_gaps import unresolved


def test_missing_date_repeats_across_windows_but_has_one_key():
    series = {"A": SimpleNamespace(date_to_idx={1: 0, 3: 1, 4: 2})}
    inputs = [{} for _ in range(10)]
    gaps = [
        d for w in ((1, 2, 3), (2, 3, 4)) for d in unresolved("A", series, w, inputs)
    ]
    assert gaps == [2, 2]
    assert set(gaps) == {2}
    inputs[3][2] = {"A": 42}
    inputs[9][2] = {"A": 41}
    assert list(unresolved("A", series, (1, 2, 3), inputs)) == [2]
    inputs[9][2] = {"A": 42}
    assert not list(unresolved("A", series, (1, 2, 3), inputs))
