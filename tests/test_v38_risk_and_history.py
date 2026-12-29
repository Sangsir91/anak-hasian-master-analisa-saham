from datetime import date
from pathlib import Path
import importlib.util

import pandas as pd

ENGINE_PATH = Path(__file__).resolve().parents[1] / "phase2_engine.py"
spec = importlib.util.spec_from_file_location("phase2_engine_v38_test", ENGINE_PATH)
engine = importlib.util.module_from_spec(spec)
spec.loader.exec_module(engine)


def sample_history(periods=240):
    dates = pd.bdate_range("2025-01-01", periods=periods)
    close = pd.Series([100 + i * 0.15 + (i % 11) * 0.3 for i in range(periods)])
    return pd.DataFrame({
        "symbol": "TEST",
        "trade_date": dates,
        "open": close - 0.25,
        "high": close + 1.0,
        "low": close - 1.0,
        "close": close,
        "volume": [150_000 + (i % 5) * 1_000 for i in range(periods)],
    })


def test_snapshot_outputs_daily_and_swing_tp2_levels():
    result = engine.calculate_snapshot(sample_history())
    assert len(result) == 1
    row = result.iloc[0]
    assert row["daily_entry"] > row["daily_stop_loss"] > 0
    assert row["daily_tp2"] > row["daily_tp1"] > row["daily_entry"]
    assert row["swing_entry"] > row["swing_stop_loss"] > 0
    assert row["swing_tp2"] > row["swing_tp1"] > row["swing_entry"]

    daily_rr = (row["daily_tp1"] - row["daily_entry"]) / (row["daily_entry"] - row["daily_stop_loss"])
    swing_rr = (row["swing_tp1"] - row["swing_entry"]) / (row["swing_entry"] - row["swing_stop_loss"])
    assert round(daily_rr, 6) == 2.0
    assert round(swing_rr, 6) == 2.0


def test_snapshot_history_catchup_returns_only_rows_after_symbol_cutoff():
    bars = sample_history(240)
    cutoff = bars.trade_date.iloc[-4].date()
    result = engine.calculate_snapshot(
        bars,
        after_dates={"TEST": cutoff},
        max_rows_per_symbol=20,
    )
    assert len(result) == 3
    assert min(result.trade_date) > cutoff
    assert max(result.trade_date) == bars.trade_date.iloc[-1].date()


def test_snapshot_history_catchup_respects_per_symbol_cap():
    bars = sample_history(240)
    result = engine.calculate_snapshot(
        bars,
        after_dates={"TEST": date(2025, 1, 1)},
        max_rows_per_symbol=5,
    )
    assert len(result) == 5
    assert result.trade_date.is_monotonic_increasing
