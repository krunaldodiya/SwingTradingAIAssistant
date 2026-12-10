"""Source-at-rest identities for the automated Nifty 100 scan policy."""

from typing import Final

SIGNAL_DECISIONS_SCAN_RUNTIME_SOURCE_SHA256_V3: Final[dict[str, str]] = {
    "src/swing_trading_ai_assistant/market_data/signal_decisions_scan_v3.py": "9cbe5040905479cf3d5ada9ab182c1f79e3f85510b8e0e6bcae05dfd3905ed6d",
    "src/swing_trading_ai_assistant/market_data/historical_nifty_universe.py": "a296e7631262cf6ece772770518c6154c8b8bb272387ca0a5666720a06226c2b",
    "src/swing_trading_ai_assistant/market_data/stock_eligibility_v3.py": "92c1f7b5e57e3d9cd4d52dbfdcc79ac7d57ff92078624d895bb8abe8928c481d",
    "src/swing_trading_ai_assistant/market_data/signal_decisions_v3.py": "7633109181c30fddbba64996c898274a855d0218798ec2f909fffabe30d99fcb",
    "src/swing_trading_ai_assistant/market_data/scanner_observation_pair_state_v1.py": "fcf1bc0f2b370a73baa3e1f7d0dd5fc8c826b0f84dc2104211201ec4285ebcdb",
    "src/swing_trading_ai_assistant/market_data/stock_observations.py": "dde64fa0447083acbdbffac15965ee4067879b96e377c5d6f98a706e2f15525d",
    "src/swing_trading_ai_assistant/market_data/current_stock_research_v2.py": "809421d12b54c90b025fb7208d16cfcdafa497f63dadd3ec0a3a9642acb77b19",
    "src/swing_trading_ai_assistant/market_data/runtime_source_verifier.py": "834fb3261a269b35e582d91b7c497be276bd102078bb9d71816fe2f77a4c721a",
    "src/swing_trading_ai_assistant/market_data/nse_capture.py": "3f0081b931a1822e1ec26b8a090f2e0ae052c9670a05ec2628b511aa4c3a7a14",
    "src/swing_trading_ai_assistant/market_data/nse_bhavcopy.py": "38219ad83fe27ef457310099acb244d25071e747804b89e1c834ec53478fbf81",
    "src/swing_trading_ai_assistant/market_data/daily_candle_provider.py": "a3ad0a7dddf55e34d2a37337183d5c9f1b0c925be1ab087d34bf9b332db71925",
}
