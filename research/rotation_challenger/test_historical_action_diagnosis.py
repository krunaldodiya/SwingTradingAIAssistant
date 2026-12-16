from historical_action_diagnosis import classify


def test_historical_writing_keeps_unspecified_actions_unresolved():
    assert classify("Face Value Split Rs.10/- To Rs.2/-") == ("proposed_split", "0.2")
    assert classify("Annual Book Closure") == ("proposed_non_split_bonus", None)
    assert classify("Div Of Rs. 11/- Per Share") == ("proposed_non_split_bonus", None)
    assert classify("General Corporate Purposes") == ("unresolved", None)
