-- MASTER ANALISA SAHAM Phase 2.2.0 additive migration
-- This migration adds new backtest feature/results tables only.
-- It does NOT drop, truncate, or delete stock_eod_history or Phase 2.1 snapshots.
ALTER TABLE public.stock_technical_snapshot
    ADD COLUMN IF NOT EXISTS breakout_reference NUMERIC(20,6);

CREATE TABLE IF NOT EXISTS stock_technical_history (
    symbol TEXT NOT NULL,
    trade_date DATE NOT NULL,
    open NUMERIC(20,6), high NUMERIC(20,6), low NUMERIC(20,6), close NUMERIC(20,6),
    volume BIGINT,
    ma20 NUMERIC(20,6), ma50 NUMERIC(20,6), ma200 NUMERIC(20,6),
    rsi14 NUMERIC(12,6), macd NUMERIC(20,6), macd_signal NUMERIC(20,6),
    bb_upper NUMERIC(20,6), bb_middle NUMERIC(20,6), bb_lower NUMERIC(20,6),
    atr14 NUMERIC(20,6), avg_value20 NUMERIC(24,2), volume_ratio NUMERIC(16,6),
    breakout_reference NUMERIC(20,6),
    trend_score NUMERIC(8,2), momentum_score NUMERIC(8,2), volume_score NUMERIC(8,2),
    breakout_score NUMERIC(8,2), risk_score NUMERIC(8,2), technical_score NUMERIC(8,2),
    candidate_label TEXT, data_quality TEXT, trend TEXT,
    daily_signal TEXT, swing_signal TEXT,
    liquidity_rank INTEGER, is_dynamic_top150 BOOLEAN NOT NULL DEFAULT FALSE,
    model_version TEXT NOT NULL DEFAULT '2.2.0',
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY(symbol, trade_date)
);
CREATE INDEX IF NOT EXISTS ix_technical_history_date ON stock_technical_history(trade_date);
CREATE INDEX IF NOT EXISTS ix_technical_history_symbol_date ON stock_technical_history(symbol, trade_date);
CREATE INDEX IF NOT EXISTS ix_technical_history_dynamic ON stock_technical_history(trade_date, is_dynamic_top150);
CREATE TABLE IF NOT EXISTS backtest_runs (
    run_id TEXT PRIMARY KEY,
    started_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    completed_at TIMESTAMPTZ,
    model_version TEXT NOT NULL,
    strategy TEXT NOT NULL,
    start_date DATE NOT NULL,
    end_date DATE NOT NULL,
    buy_fee_bps NUMERIC(10,4) NOT NULL,
    sell_fee_bps NUMERIC(10,4) NOT NULL,
    slippage_bps NUMERIC(10,4) NOT NULL,
    max_holding_sessions INTEGER NOT NULL,
    signal_count INTEGER NOT NULL DEFAULT 0,
    trade_count INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'RUNNING',
    metrics_json TEXT,
    notes TEXT
);
CREATE TABLE IF NOT EXISTS backtest_trades (
    id BIGSERIAL PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES backtest_runs(run_id),
    strategy TEXT NOT NULL,
    symbol TEXT NOT NULL,
    signal_date DATE NOT NULL,
    entry_date DATE NOT NULL,
    entry_price NUMERIC(20,6) NOT NULL,
    stop_loss NUMERIC(20,6) NOT NULL,
    take_profit NUMERIC(20,6) NOT NULL,
    exit_date DATE NOT NULL,
    exit_price NUMERIC(20,6) NOT NULL,
    holding_sessions INTEGER NOT NULL,
    exit_reason TEXT NOT NULL,
    gross_return_pct NUMERIC(12,6) NOT NULL,
    net_return_pct NUMERIC(12,6) NOT NULL,
    signal_score NUMERIC(8,2),
    candidate_label TEXT,
    max_favorable_excursion_pct NUMERIC(12,6),
    max_adverse_excursion_pct NUMERIC(12,6)
);
CREATE INDEX IF NOT EXISTS ix_backtest_trades_run ON backtest_trades(run_id);
CREATE TABLE IF NOT EXISTS backtest_forward_returns (
    id BIGSERIAL PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES backtest_runs(run_id),
    strategy TEXT NOT NULL,
    symbol TEXT NOT NULL,
    signal_date DATE NOT NULL,
    entry_date DATE NOT NULL,
    horizon_sessions INTEGER NOT NULL,
    exit_date DATE NOT NULL,
    entry_price NUMERIC(20,6) NOT NULL,
    exit_price NUMERIC(20,6) NOT NULL,
    gross_return_pct NUMERIC(12,6) NOT NULL,
    net_return_pct NUMERIC(12,6) NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_backtest_forward_run ON backtest_forward_returns(run_id, horizon_sessions);
