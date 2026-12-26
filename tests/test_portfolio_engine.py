import unittest
from datetime import date

import numpy as np
import pandas as pd

from portfolio_engine import run_portfolio_backtest


def make_features(symbols=('AAA',), periods=35):
    dates = pd.bdate_range('2025-01-01', periods=periods)
    rows = []
    for sym_idx, symbol in enumerate(symbols):
        for i, dt in enumerate(dates):
            px = 100.0 + sym_idx * 10
            rows.append({
                'symbol': symbol, 'trade_date': dt,
                'open': px, 'high': px + 1.0, 'low': px - 1.0,
                'close': px, 'volume': 100_000,
                'atr14': 10.0, 'technical_score': 90.0,
                'candidate_label': 'STRONG CANDIDATE', 'data_quality': 'OK',
                'daily_signal': 'STRONG CANDIDATE', 'swing_signal': 'STRONG CANDIDATE',
                'is_dynamic_top150': True, 'liquidity_rank': sym_idx + 1,
            })
    return pd.DataFrame(rows), dates


class PortfolioBacktestTests(unittest.TestCase):
    def test_one_position_per_symbol_no_overlapping_trades(self):
        frame, dates = make_features(('AAA',), 35)
        result = run_portfolio_backtest(
            frame, 'DAILY', dates[0].date(), dates[25].date(),
            buy_fee_bps=0, sell_fee_bps=0, slippage_bps=0,
            initial_capital=50_000_000, risk_per_trade_pct=1,
            max_concurrent_positions=5, max_position_pct=20,
        )
        trades = sorted(result['trades'], key=lambda x: x['entry_date'])
        self.assertGreaterEqual(len(trades), 2)
        for previous, current in zip(trades, trades[1:]):
            self.assertGreater(current['entry_date'], previous['exit_date'])

    def test_position_limit_and_lot_rounding(self):
        frame, dates = make_features(('AAA', 'BBB', 'CCC', 'DDD', 'EEE'), 30)
        result = run_portfolio_backtest(
            frame, 'DAILY', dates[0].date(), dates[20].date(),
            buy_fee_bps=0, sell_fee_bps=0, slippage_bps=0,
            initial_capital=50_000_000, risk_per_trade_pct=1,
            max_concurrent_positions=2, max_position_pct=20,
        )
        self.assertLessEqual(result['metrics']['max_concurrent_positions_seen'], 2)
        self.assertTrue(result['trades'])
        self.assertTrue(all(t['shares'] % 100 == 0 for t in result['trades']))
        self.assertGreater(result['metrics']['skipped_entries']['MAX_CONCURRENT_POSITIONS'], 0)

    def test_equity_curve_drawdown_is_portfolio_level(self):
        frame, dates = make_features(('AAA', 'BBB'), 25)
        result = run_portfolio_backtest(
            frame, 'DAILY', dates[0].date(), dates[15].date(),
            buy_fee_bps=15, sell_fee_bps=25, slippage_bps=10,
            initial_capital=50_000_000, risk_per_trade_pct=1,
            max_concurrent_positions=2, max_position_pct=20,
        )
        curve = pd.DataFrame(result['portfolio_daily'])
        self.assertEqual(len(curve), result['metrics']['equity_curve_rows'])
        self.assertAlmostEqual(float(curve.iloc[0]['equity']), 50_000_000, delta=100_000)
        self.assertTrue((curve['drawdown_pct'] <= 0.000001).all())
        self.assertGreater(float(curve['drawdown_pct'].min()), -100.0)
        self.assertIn('max_drawdown_pct', result['metrics'])

    def test_cash_and_gross_exposure_limits(self):
        frame, dates = make_features(('AAA', 'BBB', 'CCC', 'DDD'), 25)
        result = run_portfolio_backtest(
            frame, 'DAILY', dates[0].date(), dates[15].date(),
            buy_fee_bps=15, sell_fee_bps=25, slippage_bps=10,
            initial_capital=10_000_000, risk_per_trade_pct=1,
            max_concurrent_positions=10, max_position_pct=15,
            max_gross_exposure_pct=50,
        )
        curve = pd.DataFrame(result['portfolio_daily'])
        self.assertTrue((curve['cash'] >= -0.01).all())
        self.assertTrue((curve['gross_exposure'] <= curve['equity'] * 0.51).all())


if __name__ == '__main__':
    unittest.main()
