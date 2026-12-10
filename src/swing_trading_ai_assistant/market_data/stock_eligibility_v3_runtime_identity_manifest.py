"""Source-at-rest identities for the automated stock eligibility policy."""

from typing import Final

STOCK_ELIGIBILITY_RUNTIME_SOURCE_SHA256_V3: Final[dict[str, str]] = {
    "src/swing_trading_ai_assistant/market_data/stock_eligibility_v3.py": "ce5186ff3564de2cfeae938faa9beded6845f48bb051af9793c27fc3c9a1f143",
    "src/swing_trading_ai_assistant/market_data/bharatstock.py": "65c55ba3de3d492c9663742e2f7021f9e87d19156413f851aef69722c80abba3",
    "src/swing_trading_ai_assistant/market_data/bharatstock_capture.py": "7b14ace434012d19bd2de5b3bc5ce89d87bf03c23f3bc618f7a84e1a41440e43",
    "src/swing_trading_ai_assistant/market_data/corporate_actions.py": "65507d4b4dc08f33a871716c77b5b04fbfdc01fbc08ef1d224a620991c4973fb",
    "src/swing_trading_ai_assistant/market_data/credentials.py": "bc6b8847a2c57647071d636a43bcb82b3521bfe435944ce289822fbf583b675b",
    "src/swing_trading_ai_assistant/market_data/http.py": "ef5becb9960502f2808c3353099fc285de4d908d2eae7da65816266e2d02cd6e",
    "src/swing_trading_ai_assistant/market_data/runtime_source_verifier.py": "834fb3261a269b35e582d91b7c497be276bd102078bb9d71816fe2f77a4c721a",
    "src/swing_trading_ai_assistant/market_data/schedule_evidence.py": "2894a34356c7d12c71cf2a9cb133d0a5d7aaa83a83d7ac43549a13e7b9081801",
    "src/swing_trading_ai_assistant/market_data/stock_observations.py": "dde64fa0447083acbdbffac15965ee4067879b96e377c5d6f98a706e2f15525d",
    "src/swing_trading_ai_assistant/market_data/storage_root_lease.py": "f93eac4f668dbdb0e236a3a54452a8d022c5700e91452536acafb1300b22f6ff",
    "src/swing_trading_ai_assistant/market_data/upstox_full_quote_v3.py": "bb0c4311777d2d23ab184f33f6cebf187b1dbb50f309b8ea1b501c3d12656578",
}
