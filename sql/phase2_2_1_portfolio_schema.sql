-- Phase 2.2.1 additive portfolio-backtesting migration.
-- Safe for existing Phase 2.2.0 databases; no source data or prior runs are deleted.
CREATE TABLE IF NOT EXISTS backtest_portfolio_daily (
    run_id TEXT NOT NULL REFERENCES backtest_runs(run_id),
    trade_date DATE NOT NULL,
    cash NUMERIC(22,2) NOT NULL,
    market_value NUMERIC(22,2) NOT NULL,
    equity NUMERIC(22,2) NOT NULL,
    gross_exposure NUMERIC(22,2) NOT NULL,
    positions_count INTEGER NOT NULL,
    daily_return_pct NUMERIC(14,6),
    drawdown_pct NUMERIC(14,6),
    PRIMARY KEY(run_id, trade_date)
);
CREATE INDEX IF NOT EXISTS ix_backtest_portfolio_daily_run
    ON backtest_portfolio_daily(run_id, trade_date);
ALTER TABLE backtest_runs ADD COLUMN IF NOT EXISTS backtest_mode TEXT NOT NULL DEFAULT 'SIGNAL_LEVEL';
ALTER TABLE backtest_runs ADD COLUMN IF NOT EXISTS initial_capital NUMERIC(22,2);
ALTER TABLE backtest_runs ADD COLUMN IF NOT EXISTS risk_per_trade_pct NUMERIC(8,4);
ALTER TABLE backtest_runs ADD COLUMN IF NOT EXISTS max_concurrent_positions INTEGER;
ALTER TABLE backtest_runs ADD COLUMN IF NOT EXISTS max_position_pct NUMERIC(8,4);
ALTER TABLE backtest_runs ADD COLUMN IF NOT EXISTS max_gross_exposure_pct NUMERIC(8,4);
ALTER TABLE backtest_runs ADD COLUMN IF NOT EXISTS lot_size INTEGER;
ALTER TABLE backtest_trades ADD COLUMN IF NOT EXISTS shares BIGINT;
ALTER TABLE backtest_trades ADD COLUMN IF NOT EXISTS entry_notional NUMERIC(22,2);
ALTER TABLE backtest_trades ADD COLUMN IF NOT EXISTS entry_risk_budget NUMERIC(22,2);
ALTER TABLE backtest_trades ADD COLUMN IF NOT EXISTS allocation_pct NUMERIC(10,4);
ALTER TABLE backtest_trades ADD COLUMN IF NOT EXISTS estimated_costs NUMERIC(22,2);
