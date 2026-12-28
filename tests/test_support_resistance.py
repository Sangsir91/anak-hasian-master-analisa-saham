import importlib.util
from pathlib import Path

import pandas as pd

ENGINE_PATH = Path(__file__).resolve().parents[1] / "phase2_engine.py"
spec = importlib.util.spec_from_file_location("phase2_engine_test", ENGINE_PATH)
engine = importlib.util.module_from_spec(spec)
spec.loader.exec_module(engine)


def test_support_resistance_returns_nearest_confirmed_levels():
    # Two local troughs and two local peaks, each confirmed by two bars to the right.
    low = pd.Series([11, 10, 9, 10, 11, 12, 13, 12, 11, 12, 13, 14, 13, 12, 13])
    high = pd.Series([13, 14, 15, 14, 13, 12, 11, 12, 13, 14, 15, 14, 13, 12, 13])
    levels = engine._support_resistance(high, low, 12.5, lookback=120)
    assert levels[0] is not None and levels[0] < 12.5
    assert levels[2] is not None and levels[2] > 12.5


def test_calculate_snapshot_includes_ma_and_support_resistance_fields():
    dates = pd.bdate_range("2025-01-01", periods=230)
    close = pd.Series([100 + (i % 17) * 0.7 + i * 0.08 for i in range(len(dates))])
    frame = pd.DataFrame({
        "symbol": "TEST", "trade_date": dates, "open": close - 0.3,
        "high": close + 1.0, "low": close - 1.0, "close": close,
        "volume": 100000 + (pd.Series(range(len(dates))) % 9) * 1000,
    })
    result = engine.calculate_snapshot(frame)
    assert not result.empty
    for column in ("ma20", "ma50", "ma200", "support1", "support2", "resistance1", "resistance2"):
        assert column in result.columns
    assert pd.notna(result.iloc[0]["ma20"])
    assert pd.notna(result.iloc[0]["ma200"])
