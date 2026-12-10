"""Source-at-rest identities for the automated stock eligibility policy."""

from typing import Final

STOCK_ELIGIBILITY_RUNTIME_SOURCE_SHA256_V3: Final[dict[str, str]] = {
    "src/swing_trading_ai_assistant/market_data/stock_eligibility_v3.py": "92c1f7b5e57e3d9cd4d52dbfdcc79ac7d57ff92078624d895bb8abe8928c481d",
    "src/swing_trading_ai_assistant/market_data/bharatstock.py": "65c55ba3de3d492c9663742e2f7021f9e87d19156413f851aef69722c80abba3",
    "src/swing_trading_ai_assistant/market_data/bharatstock_capture.py": "e0385e3175206997df2eaceeeb5d6a0de1fd2ef255a66645b291eb9f381d677f",
    "src/swing_trading_ai_assistant/market_data/corporate_actions.py": "65507d4b4dc08f33a871716c77b5b04fbfdc01fbc08ef1d224a620991c4973fb",
    "src/swing_trading_ai_assistant/market_data/credentials.py": "bc6b8847a2c57647071d636a43bcb82b3521bfe435944ce289822fbf583b675b",
    "src/swing_trading_ai_assistant/market_data/http.py": "ef5becb9960502f2808c3353099fc285de4d908d2eae7da65816266e2d02cd6e",
    "src/swing_trading_ai_assistant/market_data/runtime_source_verifier.py": "834fb3261a269b35e582d91b7c497be276bd102078bb9d71816fe2f77a4c721a",
    "src/swing_trading_ai_assistant/market_data/schedule_evidence.py": "2894a34356c7d12c71cf2a9cb133d0a5d7aaa83a83d7ac43549a13e7b9081801",
    "src/swing_trading_ai_assistant/market_data/stock_observations.py": "dde64fa0447083acbdbffac15965ee4067879b96e377c5d6f98a706e2f15525d",
    "src/swing_trading_ai_assistant/market_data/storage_root_lease.py": "f93eac4f668dbdb0e236a3a54452a8d022c5700e91452536acafb1300b22f6ff",
    "src/swing_trading_ai_assistant/market_data/upstox_full_quote_v3.py": "bb0c4311777d2d23ab184f33f6cebf187b1dbb50f309b8ea1b501c3d12656578",
    "src/swing_trading_ai_assistant/market_data/nse_capture.py": "3f0081b931a1822e1ec26b8a090f2e0ae052c9670a05ec2628b511aa4c3a7a14",
    "src/swing_trading_ai_assistant/market_data/nse_bhavcopy.py": "38558a6feb02c243c18b8d431c43d1d7183fe1218db67444a4b2e1943c694999",
    "src/swing_trading_ai_assistant/market_data/daily_candle_provider.py": "a3ad0a7dddf55e34d2a37337183d5c9f1b0c925be1ab087d34bf9b332db71925",
}
