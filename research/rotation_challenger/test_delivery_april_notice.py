from collections import Counter

import delivery_april_notice as audit
import pytest


def test_april_announcement_only_changes_active_stale_roster():
    keys = {
        code: name
        for _, _, old, a, new, b, _ in audit.ADDITIONAL
        for name, code in ((old, a), (new, b))
    }
    native = {"GHCL", "TATASTLBSL", "OTHER"}

    def apply(day, roster="2021-03-31"):
        row = {"day": day, "roster_day": roster, "activation": "2021-04-01"}
        return audit.original.overlay(day, row, native, keys, lambda _: True, Counter())

    with audit.supplement():
        assert apply("2021-04-28") == native
        assert apply("2021-04-29") == {"OTHER", "BURGERKING", "INFIBEAM"}
        assert apply("2021-06-02") == {"OTHER", "BURGERKING", "INFIBEAM"}
        assert apply("2021-06-04", "2021-04-30") == native
    assert apply("2021-06-02") == native


def test_nested_overlay_does_not_modify_ledger():
    before = audit.original.EVENTS
    with (
        pytest.raises(ValueError, match="unexpected original"),
        audit.supplement(),
        audit.supplement(),
    ):
        pytest.fail("nested roster change")
    assert audit.original.EVENTS is before
