from __future__ import annotations

import json
import uuid
from datetime import date
from typing import Any

import numpy as np
import pandas as pd
from sqlalchemy import text

MODEL_VERSION = "2.2.0"
WEIGHTS = {"trend": 0.25, "momentum": 0.20, "volume": 0.20, "breakout": 0.20, "risk": 0.15}

BACKTEST_DDL = """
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
"""


def ensure_backtest_tables(engine) -> None:
    with engine.begin() as conn:
        for stmt in BACKTEST_DDL.split(";"):
            if stmt.strip():
                conn.execute(text(stmt))


def _rsi(series: pd.Series, period: int = 14) -> pd.Series:
    delta = series.diff()
    gain = delta.clip(lower=0).ewm(alpha=1 / period, adjust=False, min_periods=period).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1 / period, adjust=False, min_periods=period).mean()
    rs = gain / loss.replace(0, np.nan)
    out = 100 - (100 / (1 + rs))
    return out.where(loss.ne(0), 100)


def _score(c, ma20, ma50, ma200, rsi, macd, macd_signal, bb_upper, bb_middle,
           bb_lower, atr, volume_ratio, avg_value20, breakout_reference):
    vals = [c, ma20, ma50, ma200, rsi, macd, macd_signal, bb_upper, bb_middle,
            bb_lower, atr, volume_ratio, avg_value20, breakout_reference]
    if not all(pd.notna(v) and np.isfinite(float(v)) for v in vals) or float(c) <= 0:
        return (None, None, None, None, None, None, "DATA INSUFFICIENT")

    trend_score = 100 if c > ma20 > ma50 > ma200 else 80 if c > ma20 and ma20 > ma50 else 60 if c > ma50 and ma50 > ma200 else 35 if c > ma200 else 10
    rsi_score = 100 if 55 <= rsi <= 68 else 80 if 50 <= rsi < 55 or 68 < rsi <= 72 else 55 if 45 <= rsi < 50 or 72 < rsi <= 78 else 20
    macd_score = 100 if macd > macd_signal and macd > 0 else 75 if macd > macd_signal else 40 if macd <= macd_signal and macd > 0 else 10
    momentum_score = 0.55 * rsi_score + 0.45 * macd_score
    volume_score = 100 if volume_ratio >= 2 and avg_value20 >= 1_000_000_000 else 85 if volume_ratio >= 1.5 else 70 if volume_ratio >= 1.2 else 45 if volume_ratio >= 0.8 else 20

    # Breakout score now uses the prior 20-session high (not today's high).
    if c > breakout_reference and volume_ratio >= 1.5:
        breakout_score = 100
    elif c > breakout_reference:
        breakout_score = 90
    elif c > bb_upper:
        breakout_score = 80
    elif c >= breakout_reference * 0.98:
        breakout_score = 70
    elif c > bb_middle:
        breakout_score = 60
    elif c >= bb_lower:
        breakout_score = 35
    else:
        breakout_score = 10

    atr_pct = atr / c * 100
    risk_score = 100 if 1 <= atr_pct <= 3.5 else 80 if 0.5 <= atr_pct < 1 or 3.5 < atr_pct <= 5 else 55 if atr_pct <= 7 else 20
    score_parts = [float(trend_score), float(momentum_score), float(volume_score), float(breakout_score), float(risk_score)]
    total = round(sum(score_parts[i] * list(WEIGHTS.values())[i] for i in range(5)), 2)
    label = "STRONG CANDIDATE" if total >= 85 else "BUY CANDIDATE" if total >= 75 else "WATCHLIST" if total >= 60 else "AVOID"
    return (*score_parts, total, label)


def build_historical_features(history: pd.DataFrame, top_n: int = 150) -> pd.DataFrame:
    """Build point-in-time indicators/scores for every historical session without future data."""
    if history.empty:
        return pd.DataFrame()
    required = {"symbol", "trade_date", "open", "high", "low", "close", "volume"}
    missing = required - set(history.columns)
    if missing:
        raise ValueError(f"Kolom OHLCV tidak lengkap: {sorted(missing)}")

    x = history.copy()
    x["trade_date"] = pd.to_datetime(x["trade_date"], errors="coerce")
    for col in ["open", "high", "low", "close", "volume"]:
        x[col] = pd.to_numeric(x[col], errors="coerce")
    x = x.dropna(subset=["symbol", "trade_date", "open", "high", "low", "close"])
    x["symbol"] = x["symbol"].astype(str).str.upper().str.replace(".JK", "", regex=False)
    x = x[(x["close"] > 0) & (x["high"] >= x["low"])].sort_values(["symbol", "trade_date"])

    frames = []
    for symbol, g in x.groupby("symbol", sort=False):
        g = g.drop_duplicates("trade_date", keep="last").copy().reset_index(drop=True)
        close = g["close"].astype(float)
        high = g["high"].astype(float)
        low = g["low"].astype(float)
        volume = g["volume"].fillna(0).astype(float)
        traded_value = close * volume
        ma20 = close.rolling(20, min_periods=20).mean()
        ma50 = close.rolling(50, min_periods=50).mean()
        ma200 = close.rolling(200, min_periods=200).mean()
        rsi = _rsi(close)
        ema12 = close.ewm(span=12, adjust=False).mean()
        ema26 = close.ewm(span=26, adjust=False).mean()
        macd = ema12 - ema26
        macd_signal = macd.ewm(span=9, adjust=False).mean()
        bb_std = close.rolling(20, min_periods=20).std()
        bb_upper = ma20 + 2 * bb_std
        bb_lower = ma20 - 2 * bb_std
        prev_close = close.shift(1)
        true_range = pd.concat([(high - low), (high - prev_close).abs(), (low - prev_close).abs()], axis=1).max(axis=1)
        atr = true_range.rolling(14, min_periods=14).mean()
        avg_value20 = traded_value.rolling(20, min_periods=20).mean()
        avg_volume20 = volume.rolling(20, min_periods=20).mean()
        volume_ratio = volume / avg_volume20.replace(0, np.nan)
        breakout_reference = high.shift(1).rolling(20, min_periods=20).max()

        out = pd.DataFrame({
            "symbol": symbol, "trade_date": g["trade_date"].dt.date,
            "open": g["open"], "high": g["high"], "low": g["low"],
            "close": g["close"], "volume": g["volume"],
            "ma20": ma20, "ma50": ma50, "ma200": ma200, "rsi14": rsi,
            "macd": macd, "macd_signal": macd_signal,
            "bb_upper": bb_upper, "bb_middle": ma20, "bb_lower": bb_lower,
            "atr14": atr, "avg_value20": avg_value20,
            "volume_ratio": volume_ratio, "breakout_reference": breakout_reference,
        })

        score_rows = []
        for row in out.itertuples(index=False):
            parts = _score(row.close, row.ma20, row.ma50, row.ma200, row.rsi14,
                           row.macd, row.macd_signal, row.bb_upper, row.bb_middle,
                           row.bb_lower, row.atr14, row.volume_ratio, row.avg_value20,
                           row.breakout_reference)
            trend_score, momentum_score, volume_score, breakout_score, risk_score, total, label = parts
            quality = "OK" if total is not None else "DATA INSUFFICIENT"
            if pd.isna(row.ma200):
                trend = "DATA INSUFFICIENT"
            elif row.close > row.ma20 > row.ma50 > row.ma200:
                trend = "BULLISH"
            elif row.close < row.ma20 < row.ma50 < row.ma200:
                trend = "BEARISH"
            else:
                trend = "SIDEWAYS"
            if total is not None and total >= 85 and row.close > row.ma20 and row.macd > row.macd_signal and row.volume_ratio >= 1.5:
                daily_signal = "STRONG CANDIDATE"
            elif total is not None and total >= 75 and row.close > row.ma20 and row.macd > row.macd_signal and row.volume_ratio >= 1.2:
                daily_signal = "BUY CANDIDATE"
            elif total is not None and total >= 60:
                daily_signal = "WATCHLIST"
            else:
                daily_signal = "—"
            if total is not None and total >= 85 and row.close > row.ma20 > row.ma50 > row.ma200 and row.macd > row.macd_signal:
                swing_signal = "STRONG CANDIDATE"
            elif total is not None and total >= 75 and row.close > row.ma20 > row.ma50 > row.ma200:
                swing_signal = "BUY CANDIDATE"
            elif total is not None and total >= 60 and row.close > row.ma200:
                swing_signal = "WATCHLIST"
            else:
                swing_signal = "—"
            score_rows.append({
                "trend_score": trend_score, "momentum_score": momentum_score,
                "volume_score": volume_score, "breakout_score": breakout_score,
                "risk_score": risk_score, "technical_score": total,
                "candidate_label": label, "data_quality": quality, "trend": trend,
                "daily_signal": daily_signal, "swing_signal": swing_signal,
            })
        scores = pd.DataFrame(score_rows)
        out = pd.concat([out, scores], axis=1)
        frames.append(out)

    features = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
    if features.empty:
        return features

    # Rebuild each date's Top 150 from trailing value known on that same date.
    features["liquidity_rank"] = pd.NA
    features["is_dynamic_top150"] = False
    eligible = features[features["avg_value20"].notna()].sort_values(
        ["trade_date", "avg_value20", "symbol"], ascending=[True, False, True]
    ).copy()
    eligible["_rank"] = eligible.groupby("trade_date").cumcount() + 1
    eligible = eligible[eligible["_rank"] <= top_n]
    features.loc[eligible.index, "liquidity_rank"] = eligible["_rank"].astype(int)
    features.loc[eligible.index, "is_dynamic_top150"] = True
    features["model_version"] = MODEL_VERSION
    features = features.sort_values(["trade_date", "symbol"]).reset_index(drop=True)
    return features


FEATURE_COLUMNS = [
    "symbol", "trade_date", "open", "high", "low", "close", "volume",
    "ma20", "ma50", "ma200", "rsi14", "macd", "macd_signal",
    "bb_upper", "bb_middle", "bb_lower", "atr14", "avg_value20", "volume_ratio",
    "breakout_reference", "trend_score", "momentum_score", "volume_score",
    "breakout_score", "risk_score", "technical_score", "candidate_label",
    "data_quality", "trend", "daily_signal", "swing_signal", "liquidity_rank",
    "is_dynamic_top150", "model_version",
]


def persist_historical_features(engine, features: pd.DataFrame, batch_size: int = 3000) -> int:
    if features.empty:
        return 0
    ensure_backtest_tables(engine)
    sql = text("""
        INSERT INTO stock_technical_history (
            symbol,trade_date,open,high,low,close,volume,ma20,ma50,ma200,rsi14,macd,macd_signal,
            bb_upper,bb_middle,bb_lower,atr14,avg_value20,volume_ratio,breakout_reference,
            trend_score,momentum_score,volume_score,breakout_score,risk_score,technical_score,
            candidate_label,data_quality,trend,daily_signal,swing_signal,liquidity_rank,is_dynamic_top150,model_version
        ) VALUES (
            :symbol,:trade_date,:open,:high,:low,:close,:volume,:ma20,:ma50,:ma200,:rsi14,:macd,:macd_signal,
            :bb_upper,:bb_middle,:bb_lower,:atr14,:avg_value20,:volume_ratio,:breakout_reference,
            :trend_score,:momentum_score,:volume_score,:breakout_score,:risk_score,:technical_score,
            :candidate_label,:data_quality,:trend,:daily_signal,:swing_signal,:liquidity_rank,:is_dynamic_top150,:model_version
        ) ON CONFLICT(symbol,trade_date) DO UPDATE SET
            open=EXCLUDED.open,high=EXCLUDED.high,low=EXCLUDED.low,close=EXCLUDED.close,volume=EXCLUDED.volume,
            ma20=EXCLUDED.ma20,ma50=EXCLUDED.ma50,ma200=EXCLUDED.ma200,rsi14=EXCLUDED.rsi14,
            macd=EXCLUDED.macd,macd_signal=EXCLUDED.macd_signal,bb_upper=EXCLUDED.bb_upper,
            bb_middle=EXCLUDED.bb_middle,bb_lower=EXCLUDED.bb_lower,atr14=EXCLUDED.atr14,
            avg_value20=EXCLUDED.avg_value20,volume_ratio=EXCLUDED.volume_ratio,
            breakout_reference=EXCLUDED.breakout_reference,trend_score=EXCLUDED.trend_score,
            momentum_score=EXCLUDED.momentum_score,volume_score=EXCLUDED.volume_score,
            breakout_score=EXCLUDED.breakout_score,risk_score=EXCLUDED.risk_score,
            technical_score=EXCLUDED.technical_score,candidate_label=EXCLUDED.candidate_label,
            data_quality=EXCLUDED.data_quality,trend=EXCLUDED.trend,daily_signal=EXCLUDED.daily_signal,
            swing_signal=EXCLUDED.swing_signal,liquidity_rank=EXCLUDED.liquidity_rank,
            is_dynamic_top150=EXCLUDED.is_dynamic_top150,model_version=EXCLUDED.model_version,updated_at=NOW()
    """)
    count = 0
    records_df = features[FEATURE_COLUMNS].copy()
    records_df = records_df.astype(object).where(pd.notna(records_df), None)
    for start in range(0, len(records_df), batch_size):
        records = records_df.iloc[start:start + batch_size].to_dict("records")
        with engine.begin() as conn:
            conn.execute(sql, records)
        count += len(records)
    return count


def load_ohlcv_history(engine) -> pd.DataFrame:
    query = text("""
        SELECT symbol,trade_date,open,high,low,close,volume
        FROM stock_eod_history
        WHERE open IS NOT NULL AND high IS NOT NULL AND low IS NOT NULL AND close IS NOT NULL
        ORDER BY symbol,trade_date
    """)
    with engine.connect() as conn:
        return pd.read_sql(query, conn)


def load_features_for_backtest(engine, start_date: date, max_date: date) -> pd.DataFrame:
    query = text("""
        SELECT symbol,trade_date,open,high,low,close,volume,atr14,technical_score,candidate_label,
               data_quality,daily_signal,swing_signal,is_dynamic_top150,liquidity_rank
        FROM stock_technical_history
        WHERE trade_date >= :start_date AND trade_date <= :max_date
        ORDER BY symbol,trade_date
    """)
    with engine.connect() as conn:
        return pd.read_sql(query, conn, params={"start_date": start_date, "max_date": max_date})


def _net_return(entry_raw: float, exit_raw: float, buy_fee_bps: float,
                sell_fee_bps: float, slippage_bps: float) -> float:
    slip = slippage_bps / 10000.0
    buy_fee = buy_fee_bps / 10000.0
    sell_fee = sell_fee_bps / 10000.0
    buy_exec = entry_raw * (1 + slip)
    sell_exec = exit_raw * (1 - slip)
    return ((sell_exec * (1 - sell_fee)) / (buy_exec * (1 + buy_fee)) - 1) * 100


def _summarize_returns(returns: list[float]) -> dict[str, Any]:
    if not returns:
        return {"trades": 0, "win_rate_pct": None, "average_net_return_pct": None,
                "median_net_return_pct": None, "profit_factor": None,
                "trade_sequence_max_drawdown_pct": None}
    arr = np.asarray(returns, dtype=float)
    wins = arr[arr > 0]
    losses = arr[arr < 0]
    pf = float(wins.sum() / abs(losses.sum())) if len(losses) else (float("inf") if len(wins) else None)
    equity = np.cumprod(1 + arr / 100.0)
    peak = np.maximum.accumulate(np.concatenate(([1.0], equity)))[1:]
    dd = (equity / peak - 1) * 100
    if pf is None:
        pf_display = None
    elif np.isinf(pf):
        pf_display = "Infinity"
    else:
        pf_display = round(float(pf), 4)
    return {
        "trades": int(len(arr)),
        "win_rate_pct": round(float((arr > 0).mean() * 100), 2),
        "average_net_return_pct": round(float(arr.mean()), 4),
        "median_net_return_pct": round(float(np.median(arr)), 4),
        "profit_factor": pf_display,
        "trade_sequence_max_drawdown_pct": round(float(dd.min()), 4),
    }


def run_backtest(features: pd.DataFrame, strategy: str, start_date: date, end_date: date,
                 buy_fee_bps: float = 15, sell_fee_bps: float = 25, slippage_bps: float = 10,
                 min_score: float = 75) -> dict[str, Any]:
    strategy = strategy.upper()
    if strategy not in {"DAILY", "WEEKLY"}:
        raise ValueError("strategy harus DAILY atau WEEKLY")
    if features.empty:
        raise ValueError("Snapshot historis kosong. Bangun snapshot historis terlebih dahulu.")

    x = features.copy()
    x["trade_date"] = pd.to_datetime(x["trade_date"], errors="coerce")
    x = x.dropna(subset=["trade_date"]).sort_values(["symbol", "trade_date"])
    signal_col = "daily_signal" if strategy == "DAILY" else "swing_signal"
    max_hold = 5 if strategy == "DAILY" else 20
    stop_mult, target_mult = (1.5, 2.0) if strategy == "DAILY" else (2.0, 3.0)
    allowed = ["STRONG CANDIDATE", "BUY CANDIDATE"]

    signals = x[(x["trade_date"].dt.date >= start_date) &
                (x["trade_date"].dt.date <= end_date) &
                (x[signal_col].isin(allowed)) &
                (x["data_quality"] == "OK") &
                (x["is_dynamic_top150"] == True) &
                (pd.to_numeric(x["technical_score"], errors="coerce") >= min_score)].copy()

    by_symbol = {s: g.reset_index(drop=True) for s, g in x.groupby("symbol", sort=False)}
    date_index = {s: {pd.Timestamp(d): i for i, d in enumerate(g["trade_date"])} for s, g in by_symbol.items()}
    trades: list[dict[str, Any]] = []
    forwards: list[dict[str, Any]] = []
    skipped_no_entry = 0
    skipped_no_atr = 0
    skipped_incomplete = 0

    for sig in signals.itertuples(index=False):
        symbol = sig.symbol
        g = by_symbol[symbol]
        pos = date_index[symbol].get(pd.Timestamp(sig.trade_date))
        if pos is None or pos + 1 >= len(g):
            skipped_no_entry += 1
            continue
        atr = float(sig.atr14) if pd.notna(sig.atr14) else np.nan
        if not np.isfinite(atr) or atr <= 0:
            skipped_no_atr += 1
            continue
        entry_idx = pos + 1
        entry_bar = g.iloc[entry_idx]
        entry_open = float(entry_bar["open"])
        if not np.isfinite(entry_open) or entry_open <= 0:
            skipped_no_entry += 1
            continue

        # Forward close returns from next-session open; all outcomes are strictly after the signal date.
        for horizon in (5, 10, 20):
            exit_idx = entry_idx + horizon - 1
            if exit_idx < len(g):
                exit_bar = g.iloc[exit_idx]
                exit_close = float(exit_bar["close"])
                if np.isfinite(exit_close) and exit_close > 0:
                    forwards.append({
                        "strategy": strategy, "symbol": symbol,
                        "signal_date": pd.Timestamp(sig.trade_date).date(),
                        "entry_date": pd.Timestamp(entry_bar["trade_date"]).date(),
                        "horizon_sessions": horizon,
                        "exit_date": pd.Timestamp(exit_bar["trade_date"]).date(),
                        "entry_price": entry_open, "exit_price": exit_close,
                        "gross_return_pct": (exit_close / entry_open - 1) * 100,
                        "net_return_pct": _net_return(entry_open, exit_close, buy_fee_bps, sell_fee_bps, slippage_bps),
                    })

        # ATR levels are anchored to estimated next-session fill after buy-side slippage,
        # not to the signal-day close. Fees are applied separately in net-return calculation.
        buy_slip = slippage_bps / 10000.0
        entry_exec_reference = entry_open * (1 + buy_slip)
        stop = entry_exec_reference - stop_mult * atr
        target = entry_exec_reference + target_mult * atr
        if stop <= 0:
            skipped_no_atr += 1
            continue
        max_exit_idx = entry_idx + max_hold - 1
        if max_exit_idx >= len(g):
            skipped_incomplete += 1
            continue

        exit_price = None
        exit_reason = None
        exit_idx_actual = None
        max_high = -np.inf
        min_low = np.inf
        for j in range(entry_idx, max_exit_idx + 1):
            bar = g.iloc[j]
            o, h, l, c = [float(bar[k]) for k in ("open", "high", "low", "close")]
            max_high = max(max_high, h)
            min_low = min(min_low, l)
            if o <= stop:
                exit_price, exit_reason = o, "STOP_GAP"
            elif o >= target:
                exit_price, exit_reason = o, "TARGET_GAP"
            elif l <= stop and h >= target:
                # Conservative resolution when daily OHLC cannot reveal which level was hit first.
                exit_price, exit_reason = stop, "STOP_BOTH_HIT_CONSERVATIVE"
            elif l <= stop:
                exit_price, exit_reason = stop, "STOP_LOSS"
            elif h >= target:
                exit_price, exit_reason = target, "TAKE_PROFIT"
            elif j == max_exit_idx:
                exit_price, exit_reason = c, "TIME_EXIT"
            if exit_price is not None:
                exit_idx_actual = j
                break

        if exit_price is None or exit_idx_actual is None:
            skipped_incomplete += 1
            continue
        gross = (exit_price / entry_open - 1) * 100
        net = _net_return(entry_open, exit_price, buy_fee_bps, sell_fee_bps, slippage_bps)
        trades.append({
            "strategy": strategy, "symbol": symbol,
            "signal_date": pd.Timestamp(sig.trade_date).date(),
            "entry_date": pd.Timestamp(entry_bar["trade_date"]).date(),
            "entry_price": entry_open, "stop_loss": stop, "take_profit": target,
            "exit_date": pd.Timestamp(g.iloc[exit_idx_actual]["trade_date"]).date(),
            "exit_price": exit_price, "holding_sessions": exit_idx_actual - entry_idx + 1,
            "exit_reason": exit_reason, "gross_return_pct": gross, "net_return_pct": net,
            "signal_score": float(sig.technical_score), "candidate_label": sig.candidate_label,
            "max_favorable_excursion_pct": (max_high / entry_open - 1) * 100,
            "max_adverse_excursion_pct": (min_low / entry_open - 1) * 100,
        })

    trade_returns = [t["net_return_pct"] for t in sorted(trades, key=lambda z: (z["exit_date"], z["signal_date"], z["symbol"]))]
    overall = _summarize_returns(trade_returns)
    forward_summary = []
    for horizon in (5, 10, 20):
        vals = [r["net_return_pct"] for r in forwards if r["horizon_sessions"] == horizon]
        summary = _summarize_returns(vals)
        forward_summary.append({"horizon_sessions": horizon, **summary})

    reasons = pd.Series([t["exit_reason"] for t in trades]).value_counts().to_dict() if trades else {}
    overall.update({
        "strategy": strategy,
        "signal_count": int(len(signals)),
        "trades_completed": int(len(trades)),
        "skipped_no_entry": int(skipped_no_entry),
        "skipped_no_atr": int(skipped_no_atr),
        "skipped_incomplete_holding_window": int(skipped_incomplete),
        "exit_reasons": {str(k): int(v) for k, v in reasons.items()},
        "forward_returns": forward_summary,
        "universe": "Dynamic Top 150 per date, ranked by trailing 20-session average traded value from stored OHLCV universe",
        "entry_rule": "Next trading session OPEN after signal close",
        "same_day_stop_and_target": "Conservative: assume stop-loss is hit first",
        "drawdown_note": "Trade-sequence drawdown only; not a concurrent portfolio equity curve",
        "bias_note": "Historical symbol coverage may exclude delisted/inactive securities; survivorship bias is not fully eliminated",
        "corporate_action_note": "OHLC prices are backtested as stored; split/dividend adjustment must be validated before production use",
    })
    return {"metrics": overall, "trades": trades, "forward_returns": forwards,
            "signals_count": len(signals), "trades_count": len(trades),
            "run_id": "BT22-" + uuid.uuid4().hex[:12].upper(),
            "strategy": strategy, "max_holding_sessions": max_hold}


def save_backtest_result(engine, result: dict[str, Any], start_date: date, end_date: date,
                         buy_fee_bps: float, sell_fee_bps: float, slippage_bps: float) -> None:
    ensure_backtest_tables(engine)
    run_insert = text("""
        INSERT INTO backtest_runs(run_id,completed_at,model_version,strategy,start_date,end_date,
            buy_fee_bps,sell_fee_bps,slippage_bps,max_holding_sessions,signal_count,trade_count,status,metrics_json,notes)
        VALUES(:run_id,NOW(),:model_version,:strategy,:start_date,:end_date,:buy_fee_bps,:sell_fee_bps,
            :slippage_bps,:max_holding_sessions,:signal_count,:trade_count,'COMPLETED',:metrics_json,:notes)
    """)
    with engine.begin() as conn:
        conn.execute(run_insert, {
            "run_id": result["run_id"], "model_version": MODEL_VERSION,
            "strategy": result["strategy"], "start_date": start_date, "end_date": end_date,
            "buy_fee_bps": buy_fee_bps, "sell_fee_bps": sell_fee_bps,
            "slippage_bps": slippage_bps, "max_holding_sessions": result["max_holding_sessions"],
            "signal_count": result["signals_count"], "trade_count": result["trades_count"],
            "metrics_json": json.dumps(result["metrics"], ensure_ascii=False, default=str),
            "notes": "Initial research backtest; not a live trading performance claim.",
        })

    trade_sql = text("""
        INSERT INTO backtest_trades(run_id,strategy,symbol,signal_date,entry_date,entry_price,stop_loss,take_profit,
            exit_date,exit_price,holding_sessions,exit_reason,gross_return_pct,net_return_pct,signal_score,
            candidate_label,max_favorable_excursion_pct,max_adverse_excursion_pct)
        VALUES(:run_id,:strategy,:symbol,:signal_date,:entry_date,:entry_price,:stop_loss,:take_profit,
            :exit_date,:exit_price,:holding_sessions,:exit_reason,:gross_return_pct,:net_return_pct,:signal_score,
            :candidate_label,:max_favorable_excursion_pct,:max_adverse_excursion_pct)
    """)
    forward_sql = text("""
        INSERT INTO backtest_forward_returns(run_id,strategy,symbol,signal_date,entry_date,horizon_sessions,
            exit_date,entry_price,exit_price,gross_return_pct,net_return_pct)
        VALUES(:run_id,:strategy,:symbol,:signal_date,:entry_date,:horizon_sessions,:exit_date,:entry_price,
            :exit_price,:gross_return_pct,:net_return_pct)
    """)
    if result["trades"]:
        records = [dict(t, run_id=result["run_id"]) for t in result["trades"]]
        with engine.begin() as conn:
            conn.execute(trade_sql, records)
    if result["forward_returns"]:
        records = [dict(t, run_id=result["run_id"]) for t in result["forward_returns"]]
        for start in range(0, len(records), 5000):
            with engine.begin() as conn:
                conn.execute(forward_sql, records[start:start + 5000])


def get_history_coverage(engine) -> dict[str, Any]:
    with engine.connect() as conn:
        row = conn.execute(text("""
            SELECT COUNT(*) AS rows, COUNT(DISTINCT symbol) AS symbols,
                   COUNT(DISTINCT trade_date) AS trading_dates,
                   MIN(trade_date) AS first_date, MAX(trade_date) AS last_date
            FROM stock_eod_history
        """)).mappings().one()
        feat_exists = conn.execute(text("""
            SELECT to_regclass('public.stock_technical_history') IS NOT NULL
        """)).scalar_one()
        if feat_exists:
            f = conn.execute(text("""
                SELECT COUNT(*) AS rows, COUNT(DISTINCT trade_date) AS dates,
                       MIN(trade_date) AS first_date, MAX(trade_date) AS last_date,
                       COUNT(*) FILTER (WHERE technical_score IS NOT NULL) AS scored_rows
                FROM stock_technical_history
            """)).mappings().one()
        else:
            f = {"rows": 0, "dates": 0, "first_date": None, "last_date": None, "scored_rows": 0}
    return {"ohlcv": dict(row), "features": dict(f)}
