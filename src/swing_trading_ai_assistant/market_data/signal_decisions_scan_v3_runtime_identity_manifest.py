"""Source-at-rest identities for the automated Nifty 100 scan policy."""

from typing import Final

SIGNAL_DECISIONS_SCAN_RUNTIME_SOURCE_SHA256_V3: Final[dict[str, str]] = {
    "src/swing_trading_ai_assistant/market_data/signal_decisions_scan_v3.py": "ef60920dbc9aec4cbcda786f8c2591c2efdb20a38141b4409dfcd401af23a5f8",
    "src/swing_trading_ai_assistant/market_data/historical_nifty_universe.py": "a296e7631262cf6ece772770518c6154c8b8bb272387ca0a5666720a06226c2b",
    "src/swing_trading_ai_assistant/market_data/stock_eligibility_v3.py": "b1fd7f5ba7bf6e2be7e5d38a063c21482517f26cc74e402d4adc8d57144ff9e5",
    "src/swing_trading_ai_assistant/market_data/signal_decisions_v3.py": "d0e28b47d6dc5545bf2fbf25656cb33bf18e3fdf4c989d71b34b331e2d534e28",
    "src/swing_trading_ai_assistant/market_data/scanner_observation_pair_state_v1.py": "fcf1bc0f2b370a73baa3e1f7d0dd5fc8c826b0f84dc2104211201ec4285ebcdb",
    "src/swing_trading_ai_assistant/market_data/stock_observations.py": "dde64fa0447083acbdbffac15965ee4067879b96e377c5d6f98a706e2f15525d",
    "src/swing_trading_ai_assistant/market_data/current_stock_research_v2.py": "cd19f2279e460107f7e49d04430549a3cd4e06d502d8ad6f44f10160e71c8d17",
    "src/swing_trading_ai_assistant/market_data/runtime_source_verifier.py": "834fb3261a269b35e582d91b7c497be276bd102078bb9d71816fe2f77a4c721a",
    "src/swing_trading_ai_assistant/market_data/nse_capture.py": "3f0081b931a1822e1ec26b8a090f2e0ae052c9670a05ec2628b511aa4c3a7a14",
    "src/swing_trading_ai_assistant/market_data/nse_bhavcopy.py": "49b279a859cb7f15ee6124b3516cd01904ccacc8fbcc4797daa31c744c44d5a4",
    "src/swing_trading_ai_assistant/market_data/daily_candle_provider.py": "a3ad0a7dddf55e34d2a37337183d5c9f1b0c925be1ab087d34bf9b332db71925",
}
