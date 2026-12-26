import unittest
from datetime import date
import numpy as np
import pandas as pd

from backtest_engine import build_historical_features, run_backtest


class BacktestEngineTests(unittest.TestCase):
    def test_breakout_reference_uses_previous_twenty_highs_only(self):
        dates = pd.bdate_range('2025-01-01', periods=240)
        close = np.linspace(100, 180, len(dates))
        high = close + 2
        low = close - 2
        raw = pd.DataFrame({
            'symbol': 'TEST', 'trade_date': dates, 'open': close - 0.5,
            'high': high, 'low': low, 'close': close, 'volume': 100_000,
        })
        features = build_historical_features(raw)
        row = features.loc[features['trade_date'] == dates[220].date()].iloc[0]
        expected = float(np.max(high[200:220]))
        self.assertAlmostEqual(float(row['breakout_reference']), expected, places=6)
        self.assertTrue(bool(row['is_dynamic_top150']))

    def test_next_session_open_is_entry_and_returns_have_5_10_20_horizons(self):
        dates = pd.bdate_range('2025-01-01', periods=50)
        rows = []
        for i, dt in enumerate(dates):
            px = 100 + i * 0.25
            rows.append({
                'symbol': 'TEST', 'trade_date': dt, 'open': px,
                'high': px + 0.3, 'low': px - 0.3, 'close': px + 0.1,
                'volume': 100_000, 'atr14': 2.0, 'technical_score': 90.0,
                'candidate_label': 'STRONG CANDIDATE', 'data_quality': 'OK',
                'daily_signal': 'STRONG CANDIDATE', 'swing_signal': 'STRONG CANDIDATE',
                'is_dynamic_top150': True,
            })
        frame = pd.DataFrame(rows)
        start, end = dates[5].date(), dates[20].date()
        result = run_backtest(frame, 'DAILY', start, end, 0, 0, 0)
        self.assertGreater(result['signals_count'], 0)
        self.assertGreater(result['trades_count'], 0)
        self.assertEqual({r['horizon_sessions'] for r in result['forward_returns']}, {5, 10, 20})
        first_signal = result['trades'][0]
        self.assertGreater(first_signal['entry_date'], first_signal['signal_date'])
        self.assertIn(first_signal['exit_reason'], {'STOP_GAP','TARGET_GAP','STOP_BOTH_HIT_CONSERVATIVE','STOP_LOSS','TAKE_PROFIT','TIME_EXIT'})

    def test_no_lookahead_signal_entry_date_after_signal_date(self):
        dates = pd.bdate_range('2025-01-01', periods=40)
        rows = []
        for i, dt in enumerate(dates):
            px = 100 + i * 0.1
            rows.append({
                'symbol': 'ABC', 'trade_date': dt, 'open': px, 'high': px + .2,
                'low': px - .2, 'close': px, 'volume': 100_000, 'atr14': 1.0,
                'technical_score': 80, 'candidate_label': 'BUY CANDIDATE',
                'data_quality': 'OK', 'daily_signal': 'BUY CANDIDATE',
                'swing_signal': 'BUY CANDIDATE', 'is_dynamic_top150': True,
            })
        result = run_backtest(pd.DataFrame(rows), 'DAILY', dates[2].date(), dates[10].date(), 0, 0, 0)
        self.assertTrue(all(t['entry_date'] > t['signal_date'] for t in result['trades']))

    def test_same_day_stop_and_target_uses_conservative_stop(self):
        dates = pd.bdate_range('2025-01-01', periods=12)
        rows = []
        for i, dt in enumerate(dates):
            px = 100.0
            high, low = px + 0.5, px - 0.5
            if i == 1:
                high, low = 106.0, 94.0  # both target (+4) and stop (-3) touched
            rows.append({
                'symbol': 'XYZ', 'trade_date': dt, 'open': px, 'high': high,
                'low': low, 'close': px, 'volume': 100_000, 'atr14': 2.0,
                'technical_score': 90, 'candidate_label': 'STRONG CANDIDATE',
                'data_quality': 'OK', 'daily_signal': 'STRONG CANDIDATE',
                'swing_signal': 'STRONG CANDIDATE', 'is_dynamic_top150': True,
            })
        result = run_backtest(pd.DataFrame(rows), 'DAILY', dates[0].date(), dates[0].date(), 0, 0, 0)
        self.assertEqual(result['trades_count'], 1)
        self.assertEqual(result['trades'][0]['exit_reason'], 'STOP_BOTH_HIT_CONSERVATIVE')
        self.assertLess(result['trades'][0]['net_return_pct'], 0)

    def test_non_top150_symbols_are_not_traded(self):
        dates = pd.bdate_range('2025-01-01', periods=15)
        rows = []
        for i, dt in enumerate(dates):
            px = 100.0 + i * .1
            rows.append({
                'symbol': 'OUTSIDE', 'trade_date': dt, 'open': px, 'high': px + .2,
                'low': px - .2, 'close': px, 'volume': 100_000, 'atr14': 1.0,
                'technical_score': 95, 'candidate_label': 'STRONG CANDIDATE',
                'data_quality': 'OK', 'daily_signal': 'STRONG CANDIDATE',
                'swing_signal': 'STRONG CANDIDATE', 'is_dynamic_top150': False,
            })
        result = run_backtest(pd.DataFrame(rows), 'DAILY', dates[0].date(), dates[2].date(), 0, 0, 0)
        self.assertEqual(result['signals_count'], 0)
        self.assertEqual(result['trades_count'], 0)


if __name__ == '__main__':
    unittest.main()
