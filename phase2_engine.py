from __future__ import annotations
import json
import pandas as pd
try:
    import streamlit as st
except ModuleNotFoundError:  # Keep calculation helpers importable in worker/test environments.
    st = None
from sqlalchemy import text

MODEL_VERSION = "3.8.0"

PHASE21_DDL = """
CREATE TABLE IF NOT EXISTS stock_technical_snapshot (
 symbol TEXT NOT NULL, trade_date DATE NOT NULL, close NUMERIC(20,6),
 ma20 NUMERIC(20,6), ma50 NUMERIC(20,6), ma200 NUMERIC(20,6),
 rsi14 NUMERIC(12,6), macd NUMERIC(20,6), macd_signal NUMERIC(20,6),
 bb_upper NUMERIC(20,6), bb_middle NUMERIC(20,6), bb_lower NUMERIC(20,6),
 breakout_reference NUMERIC(20,6),
 atr14 NUMERIC(20,6), avg_value20 NUMERIC(24,2), volume_ratio NUMERIC(16,6),
 trend TEXT, daily_signal TEXT, swing_signal TEXT, updated_at TIMESTAMPTZ DEFAULT NOW(),
 technical_score NUMERIC(8,2), trend_score NUMERIC(8,2), momentum_score NUMERIC(8,2),
 volume_score NUMERIC(8,2), breakout_score NUMERIC(8,2), risk_score NUMERIC(8,2),
 candidate_label TEXT, data_quality TEXT,
 daily_entry NUMERIC(20,6), daily_stop_loss NUMERIC(20,6), daily_tp1 NUMERIC(20,6),
 swing_entry NUMERIC(20,6), swing_stop_loss NUMERIC(20,6), swing_tp1 NUMERIC(20,6),
 daily_tp2 NUMERIC(20,6), swing_tp2 NUMERIC(20,6),
 support1 NUMERIC(20,6), support2 NUMERIC(20,6), resistance1 NUMERIC(20,6), resistance2 NUMERIC(20,6),
 model_version TEXT NOT NULL DEFAULT 'V3.8.0',
 PRIMARY KEY(symbol, trade_date)
);
ALTER TABLE stock_technical_snapshot ADD COLUMN IF NOT EXISTS technical_score NUMERIC(8,2);
ALTER TABLE stock_technical_snapshot ADD COLUMN IF NOT EXISTS trend_score NUMERIC(8,2);
ALTER TABLE stock_technical_snapshot ADD COLUMN IF NOT EXISTS momentum_score NUMERIC(8,2);
ALTER TABLE stock_technical_snapshot ADD COLUMN IF NOT EXISTS volume_score NUMERIC(8,2);
ALTER TABLE stock_technical_snapshot ADD COLUMN IF NOT EXISTS breakout_score NUMERIC(8,2);
ALTER TABLE stock_technical_snapshot ADD COLUMN IF NOT EXISTS risk_score NUMERIC(8,2);
ALTER TABLE stock_technical_snapshot ADD COLUMN IF NOT EXISTS breakout_reference NUMERIC(20,6);
ALTER TABLE stock_technical_snapshot ADD COLUMN IF NOT EXISTS candidate_label TEXT;
ALTER TABLE stock_technical_snapshot ADD COLUMN IF NOT EXISTS data_quality TEXT;
ALTER TABLE stock_technical_snapshot ADD COLUMN IF NOT EXISTS daily_entry NUMERIC(20,6);
ALTER TABLE stock_technical_snapshot ADD COLUMN IF NOT EXISTS daily_stop_loss NUMERIC(20,6);
ALTER TABLE stock_technical_snapshot ADD COLUMN IF NOT EXISTS daily_tp1 NUMERIC(20,6);
ALTER TABLE stock_technical_snapshot ADD COLUMN IF NOT EXISTS swing_entry NUMERIC(20,6);
ALTER TABLE stock_technical_snapshot ADD COLUMN IF NOT EXISTS swing_stop_loss NUMERIC(20,6);
ALTER TABLE stock_technical_snapshot ADD COLUMN IF NOT EXISTS swing_tp1 NUMERIC(20,6);
ALTER TABLE stock_technical_snapshot ADD COLUMN IF NOT EXISTS daily_tp2 NUMERIC(20,6);
ALTER TABLE stock_technical_snapshot ADD COLUMN IF NOT EXISTS swing_tp2 NUMERIC(20,6);
ALTER TABLE stock_technical_snapshot ADD COLUMN IF NOT EXISTS support1 NUMERIC(20,6);
ALTER TABLE stock_technical_snapshot ADD COLUMN IF NOT EXISTS support2 NUMERIC(20,6);
ALTER TABLE stock_technical_snapshot ADD COLUMN IF NOT EXISTS resistance1 NUMERIC(20,6);
ALTER TABLE stock_technical_snapshot ADD COLUMN IF NOT EXISTS resistance2 NUMERIC(20,6);
ALTER TABLE stock_technical_snapshot ADD COLUMN IF NOT EXISTS model_version TEXT DEFAULT 'V3.8.0';
CREATE TABLE IF NOT EXISTS stock_dynamic_universe (
 as_of_date DATE NOT NULL, symbol TEXT NOT NULL, liquidity_rank INTEGER NOT NULL,
 avg_value20 NUMERIC(24,2), close NUMERIC(20,6), trend TEXT,
 updated_at TIMESTAMPTZ DEFAULT NOW(), PRIMARY KEY(as_of_date,symbol)
);
"""
WEIGHTS = {'trend': .25, 'momentum': .20, 'volume': .20, 'breakout': .20, 'risk': .15}

def ensure_phase2_tables(engine):
    with engine.begin() as conn:
        for statement in PHASE21_DDL.split(';'):
            if statement.strip(): conn.execute(text(statement))

def _rsi(series, period=14):
    delta=series.diff(); gain=delta.clip(lower=0).ewm(alpha=1/period,adjust=False,min_periods=period).mean()
    loss=(-delta.clip(upper=0)).ewm(alpha=1/period,adjust=False,min_periods=period).mean()
    rs=gain/loss.replace(0,float('nan')); out=100-(100/(1+rs))
    return out.where(loss.ne(0),100)

def _clip(v):
    return max(0.0,min(100.0,float(v))) if pd.notna(v) else None

def _score_row(c,m20,m50,m200,r,macd,signal,bb_up,bb_mid,bb_low,atr,volr,avgval,breakout_ref):
    # Scoring rubric is an initial screening model; thresholds require out-of-sample validation.
    if any(pd.isna(x) for x in [c,m20,m50,m200,r,macd,signal,bb_up,bb_mid,bb_low,atr,volr,avgval,breakout_ref]) or c<=0:
        return None, (None,)*5, 'DATA INSUFFICIENT'
    trend = 100 if c>m20>m50>m200 else 80 if c>m20 and m20>m50 else 60 if c>m50 and m50>m200 else 35 if c>m200 else 10
    rsi_score = 100 if 55<=r<=68 else 80 if 50<=r<55 or 68<r<=72 else 55 if 45<=r<50 or 72<r<=78 else 20
    macd_score = 100 if macd>signal and macd>0 else 75 if macd>signal else 40 if macd<=signal and macd>0 else 10
    momentum = .55*rsi_score + .45*macd_score
    volume = 100 if volr>=2 and avgval>=1_000_000_000 else 85 if volr>=1.5 else 70 if volr>=1.2 else 45 if volr>=0.8 else 20
    # Breakout uses the prior 20-session high (excluding today's bar) to avoid confusing MA20 position with a true breakout.
    breakout = 100 if c>breakout_ref and volr>=1.5 else 90 if c>breakout_ref else 80 if c>bb_up else 70 if c>=breakout_ref*0.98 else 60 if c>bb_mid else 35 if c>=bb_low else 10
    atr_pct=atr/c*100
    risk = 100 if 1<=atr_pct<=3.5 else 80 if .5<=atr_pct<1 or 3.5<atr_pct<=5 else 55 if atr_pct<=7 else 20
    parts=(_clip(trend),_clip(momentum),_clip(volume),_clip(breakout),_clip(risk))
    score=round(sum(v*w for v,w in zip(parts,WEIGHTS.values())),2)
    label='STRONG CANDIDATE' if score>=85 else 'BUY CANDIDATE' if score>=75 else 'WATCHLIST' if score>=60 else 'AVOID'
    return score,parts,label

def _support_resistance(high: pd.Series, low: pd.Series, close_value: float,
                        lookback: int = 120, atr_value: float | None = None):
    """Return nearest support/resistance levels using confirmed pivots first.

    Fallback order:
      1) confirmed 5-bar swing pivots (two bars on each side),
      2) recent 20/60/120-session extrema from completed history,
      3) ATR-projected reference zones when one side has no historical level.

    ATR fallback is a volatility reference, not a confirmed historical price zone.
    """
    h = pd.to_numeric(high, errors="coerce").reset_index(drop=True)
    l = pd.to_numeric(low, errors="coerce").reset_index(drop=True)
    try:
        close_value = float(close_value)
    except (TypeError, ValueError):
        return (None, None, None, None)
    if len(h) < 7 or pd.isna(close_value) or close_value <= 0:
        return (None, None, None, None)

    start = max(0, len(h) - int(lookback))
    # Confirmed five-session pivots; the candidate is two bars behind the
    # current observation, so the two right-side bars are already complete.
    pivot_high = h.shift(2).where(h.shift(2).eq(h.rolling(5, min_periods=5).max()))
    pivot_low = l.shift(2).where(l.shift(2).eq(l.rolling(5, min_periods=5).min()))

    support_candidates = [float(v) for v in pivot_low.iloc[start:].dropna()
                          if 0 < float(v) < close_value]
    resistance_candidates = [float(v) for v in pivot_high.iloc[start:].dropna()
                              if float(v) > close_value]

    # Secondary source: recent completed-window extrema. Exclude the latest
    # candle so an intraday/current-bar extreme cannot become its own level.
    hist_h = h.iloc[start:-1] if len(h) > 1 else h.iloc[0:0]
    hist_l = l.iloc[start:-1] if len(l) > 1 else l.iloc[0:0]
    for window in (20, 60, 120):
        hh = hist_h.tail(window).max() if not hist_h.empty else float("nan")
        ll = hist_l.tail(window).min() if not hist_l.empty else float("nan")
        if pd.notna(ll) and 0 < float(ll) < close_value:
            support_candidates.append(float(ll))
        if pd.notna(hh) and float(hh) > close_value:
            resistance_candidates.append(float(hh))

    def nearest_distinct(values, reverse=False):
        # Collapse nearly identical levels (within 0.15%) to avoid duplicate
        # S1/S2 or R1/R2 cards for the same price zone.
        ordered = sorted(values, reverse=reverse)
        chosen = []
        for value in ordered:
            if all(abs(value - prior) / max(abs(prior), 1e-9) > 0.0015 for prior in chosen):
                chosen.append(round(value, 4))
            if len(chosen) == 2:
                break
        return chosen

    supports = nearest_distinct(support_candidates, reverse=True)
    resistances = nearest_distinct(resistance_candidates)

    # Last-resort volatility references. These are explicitly described in
    # the UI as ATR-derived estimates, not observed swing pivots.
    try:
        atr = float(atr_value) if atr_value is not None and pd.notna(atr_value) else None
    except (TypeError, ValueError):
        atr = None
    if atr is not None and atr > 0:
        if len(supports) < 2:
            for multiple in (1.0, 2.0):
                candidate = round(close_value - multiple * atr, 4)
                if candidate > 0 and all(abs(candidate - x) / x > 0.0015 for x in supports):
                    supports.append(candidate)
                if len(supports) == 2:
                    break
        if len(resistances) < 2:
            for multiple in (1.0, 2.0):
                candidate = round(close_value + multiple * atr, 4)
                if all(abs(candidate - x) / x > 0.0015 for x in resistances):
                    resistances.append(candidate)
                if len(resistances) == 2:
                    break

    return (supports[0] if len(supports) > 0 else None,
            supports[1] if len(supports) > 1 else None,
            resistances[0] if len(resistances) > 0 else None,
            resistances[1] if len(resistances) > 1 else None)

def calculate_snapshot(
    history: pd.DataFrame,
    *,
    after_dates: dict[str, object] | None = None,
    max_rows_per_symbol: int | None = None,
) -> pd.DataFrame:
    '''Calculate the latest snapshot, or missing recent history rows.

    With ``after_dates`` supplied, only rows newer than each symbol's stored
    technical-history date are returned. ``max_rows_per_symbol`` bounds
    catch-up work while indicators are still calculated from the full input
    window (normally the latest 260 EOD bars).
    '''
    if history.empty:
        return pd.DataFrame()

    history = history.copy()
    history["trade_date"] = pd.to_datetime(history["trade_date"], errors="coerce")
    history = history.dropna(subset=["symbol", "trade_date"])
    results = []

    for symbol, group in history.groupby("symbol", sort=False):
        group = group.sort_values("trade_date").drop_duplicates("trade_date").copy()
        if len(group) < 20:
            continue

        close = pd.to_numeric(group["close"], errors="coerce")
        high = pd.to_numeric(group["high"], errors="coerce")
        low = pd.to_numeric(group["low"], errors="coerce")
        volume = pd.to_numeric(group["volume"], errors="coerce").fillna(0)
        value = close * volume

        ma20 = close.rolling(20, min_periods=20).mean()
        ma50 = close.rolling(50, min_periods=50).mean()
        ma200 = close.rolling(200, min_periods=200).mean()
        rsi = _rsi(close)
        ema12 = close.ewm(span=12, adjust=False).mean()
        ema26 = close.ewm(span=26, adjust=False).mean()
        macd = ema12 - ema26
        macd_signal = macd.ewm(span=9, adjust=False).mean()
        bb_middle = ma20
        bb_std = close.rolling(20, min_periods=20).std()
        bb_upper = bb_middle + 2 * bb_std
        bb_lower = bb_middle - 2 * bb_std
        previous_close = close.shift(1)
        true_range = pd.concat(
            [(high - low), (high - previous_close).abs(), (low - previous_close).abs()],
            axis=1,
        ).max(axis=1)
        atr = true_range.rolling(14, min_periods=14).mean()
        avg_value20 = value.rolling(20, min_periods=20).mean()
        avg_volume20 = volume.rolling(20, min_periods=20).mean()
        volume_ratio = volume / avg_volume20.replace(0, float("nan"))
        breakout_reference = high.shift(1).rolling(20, min_periods=20).max()

        if after_dates is None:
            indices = [len(group) - 1]
        else:
            cutoff = after_dates.get(str(symbol))
            if cutoff is None or pd.isna(cutoff):
                indices = list(range(len(group)))
            else:
                cutoff_ts = pd.to_datetime(cutoff, errors="coerce")
                indices = [i for i, d in enumerate(group["trade_date"]) if d > cutoff_ts]
            if max_rows_per_symbol is not None:
                indices = indices[-max(1, int(max_rows_per_symbol)):]

        for i in indices:
            c = close.iloc[i]
            m20, m50, m200 = ma20.iloc[i], ma50.iloc[i], ma200.iloc[i]
            r = rsi.iloc[i]
            atr_value = atr.iloc[i]
            avg_value = avg_value20.iloc[i]
            vol_ratio = volume_ratio.iloc[i]
            if pd.isna(c) or c <= 0 or pd.isna(avg_value):
                continue

            support1, support2, resistance1, resistance2 = _support_resistance(
                high.iloc[:i + 1], low.iloc[:i + 1], c, atr_value=atr_value
            )
            trend = (
                "DATA INSUFFICIENT" if pd.isna(m200)
                else "BULLISH" if c > m20 > m50 > m200
                else "BEARISH" if c < m20 < m50 < m200
                else "SIDEWAYS"
            )
            score, parts, label = _score_row(
                c, m20, m50, m200, r, macd.iloc[i], macd_signal.iloc[i],
                bb_upper.iloc[i], bb_middle.iloc[i], bb_lower.iloc[i],
                atr_value, vol_ratio, avg_value, breakout_reference.iloc[i],
            )
            quality = "OK" if score is not None else "DATA INSUFFICIENT"
            daily = (
                "STRONG CANDIDATE" if score is not None and score >= 85 and c > m20
                and macd.iloc[i] > macd_signal.iloc[i] and vol_ratio >= 1.5
                else "BUY CANDIDATE" if score is not None and score >= 75 and c > m20
                and macd.iloc[i] > macd_signal.iloc[i] and vol_ratio >= 1.2
                else "WATCHLIST" if score is not None and score >= 60 else "—"
            )
            swing = (
                "STRONG CANDIDATE" if score is not None and score >= 85 and c > m20 > m50 > m200
                and macd.iloc[i] > macd_signal.iloc[i]
                else "BUY CANDIDATE" if score is not None and score >= 75 and c > m20 > m50 > m200
                else "WATCHLIST" if score is not None and score >= 60 and c > m200 else "—"
            )

            # Initial plan targets 2R at TP1 and 3R at TP2.
            # These are EOD research references, not guaranteed execution prices.
            daily_stop = float(c - 1.0 * atr_value) if score is not None and pd.notna(atr_value) else None
            daily_tp1 = float(c + 2.0 * atr_value) if score is not None and pd.notna(atr_value) else None
            daily_tp2 = float(c + 3.0 * atr_value) if score is not None and pd.notna(atr_value) else None
            swing_stop = float(c - 1.5 * atr_value) if score is not None and pd.notna(atr_value) else None
            swing_tp1 = float(c + 3.0 * atr_value) if score is not None and pd.notna(atr_value) else None
            swing_tp2 = float(c + 4.0 * atr_value) if score is not None and pd.notna(atr_value) else None
            if daily_stop is not None and daily_stop <= 0:
                daily_stop = None
            if swing_stop is not None and swing_stop <= 0:
                swing_stop = None

            results.append({
                "symbol": str(symbol),
                "trade_date": group.trade_date.iloc[i].date(),
                "close": c,
                "ma20": m20, "ma50": m50, "ma200": m200,
                "rsi14": r, "macd": macd.iloc[i], "macd_signal": macd_signal.iloc[i],
                "bb_upper": bb_upper.iloc[i], "bb_middle": bb_middle.iloc[i], "bb_lower": bb_lower.iloc[i],
                "breakout_reference": breakout_reference.iloc[i], "atr14": atr_value,
                "avg_value20": avg_value, "volume_ratio": vol_ratio,
                "trend": trend, "daily_signal": daily, "swing_signal": swing,
                "technical_score": score, "trend_score": parts[0], "momentum_score": parts[1],
                "volume_score": parts[2], "breakout_score": parts[3], "risk_score": parts[4],
                "candidate_label": label, "data_quality": quality,
                "daily_entry": c if score is not None else None,
                "daily_stop_loss": daily_stop, "daily_tp1": daily_tp1, "daily_tp2": daily_tp2,
                "swing_entry": c if score is not None else None,
                "swing_stop_loss": swing_stop, "swing_tp1": swing_tp1, "swing_tp2": swing_tp2,
                "support1": support1, "support2": support2,
                "resistance1": resistance1, "resistance2": resistance2,
            })

    return pd.DataFrame(results)


def _nullable_int_series(values, index=None) -> pd.Series:
    """Build an object-backed Series of Python ints/None for SQL INTEGER fields."""
    normalized = [None if value is None or pd.isna(value) else int(value) for value in values]
    return pd.Series(normalized, index=index, dtype=object)


def _records_for_db(frame: pd.DataFrame) -> list[dict]:
    """Convert a DataFrame into DB-safe Python records.

    Pandas preserves float NaN when ``where(..., None)`` is applied to a
    float64 column. That is unsafe for nullable PostgreSQL INTEGER columns
    such as ``stock_technical_history.liquidity_rank``. Convert every scalar
    missing value to Python None and NumPy scalars to native Python values.
    """
    records: list[dict] = []
    for record in frame.to_dict("records"):
        clean_record = {}
        for key, value in record.items():
            try:
                missing = pd.isna(value)
            except (TypeError, ValueError):
                missing = False
            if isinstance(missing, bool) and missing:
                clean_record[key] = None
                continue
            # numpy.bool_ and other scalar boolean results are not always
            # instances of bool, so normalize the scalar result carefully.
            if not isinstance(missing, (list, tuple, dict)):
                try:
                    if bool(missing):
                        clean_record[key] = None
                        continue
                except (TypeError, ValueError):
                    pass
            if hasattr(value, "item"):
                try:
                    value = value.item()
                except (TypeError, ValueError):
                    pass
            clean_record[key] = value
        records.append(clean_record)
    return records


def _table_exists(engine, table_name: str) -> bool:
    query = text("SELECT EXISTS (SELECT 1 FROM information_schema.tables WHERE table_schema='public' AND table_name=:table_name)")
    with engine.connect() as conn:
        return bool(conn.execute(query, {"table_name": table_name}).scalar())


def refresh_phase2(engine):
    'Refresh latest snapshots, Dynamic Top 150, and missing technical-history rows.'
    ensure_phase2_tables(engine)
    query = '''
        SELECT symbol,trade_date,open,high,low,close,volume
        FROM (
            SELECT symbol,trade_date,open,high,low,close,volume,
                   ROW_NUMBER() OVER(PARTITION BY symbol ORDER BY trade_date DESC) rn
            FROM stock_eod_history
        ) q
        WHERE rn<=260
        ORDER BY symbol,trade_date
    '''
    with engine.connect() as conn:
        history = pd.read_sql(text(query), conn)
    snapshot = calculate_snapshot(history)
    if snapshot.empty:
        return 0, 0

    asof = max(snapshot.trade_date)
    ranked = (
        snapshot[snapshot.trade_date == asof]
        .sort_values(["avg_value20", "symbol"], ascending=[False, True])
        .head(150).copy()
    )
    ranked["liquidity_rank"] = range(1, len(ranked) + 1)
    ranked_symbols = set(ranked.symbol.astype(str))
    rank_map = dict(zip(ranked.symbol.astype(str), ranked.liquidity_rank.astype(int)))

    history_features = pd.DataFrame()
    if _table_exists(engine, "stock_technical_history"):
        with engine.connect() as conn:
            existing = pd.read_sql(text("SELECT symbol, MAX(trade_date) AS latest_history_date FROM stock_technical_history GROUP BY symbol"), conn)
        after_dates = {
            str(row.symbol): row.latest_history_date
            for row in existing.itertuples(index=False)
        }
        history_features = calculate_snapshot(
            history, after_dates=after_dates, max_rows_per_symbol=20
        )
        if not history_features.empty:
            bars = history[["symbol", "trade_date", "open", "high", "low", "volume"]].copy()
            bars["trade_date"] = pd.to_datetime(bars.trade_date).dt.date
            history_features = history_features.merge(
                bars, on=["symbol", "trade_date"], how="left", validate="one_to_one"
            )
            min_history_date = min(history_features.trade_date)
            max_history_date = max(history_features.trade_date)
            with engine.connect() as conn:
                past_members = pd.read_sql(text("""
                    SELECT as_of_date, symbol, liquidity_rank
                    FROM stock_dynamic_universe
                    WHERE as_of_date BETWEEN :start_date AND :end_date
                """), conn, params={"start_date": min_history_date, "end_date": max_history_date})
            rank_by_date_symbol = {
                (row.as_of_date, str(row.symbol)): int(row.liquidity_rank)
                for row in past_members.itertuples(index=False)
            }
            # The just-computed ranking supersedes any previous membership for as-of date.
            for symbol, rank in rank_map.items():
                rank_by_date_symbol[(asof, symbol)] = rank
            history_keys = [
                (trade_date, str(symbol))
                for trade_date, symbol in zip(history_features.trade_date, history_features.symbol)
            ]
            rank_values = [rank_by_date_symbol.get(key) for key in history_keys]
            # Keep missing historical universe membership as actual None, not
            # float NaN: liquidity_rank is PostgreSQL INTEGER.
            history_features["liquidity_rank"] = _nullable_int_series(
                rank_values, index=history_features.index
            )
            history_features["is_dynamic_top150"] = [key in rank_by_date_symbol for key in history_keys]
            history_features["model_version"] = MODEL_VERSION

    snapshot = snapshot.copy()
    snapshot["model_version"] = MODEL_VERSION
    snapshot_records = _records_for_db(snapshot)
    snapshot_insert = text('''
        INSERT INTO stock_technical_snapshot
        (symbol,trade_date,close,ma20,ma50,ma200,rsi14,macd,macd_signal,bb_upper,bb_middle,bb_lower,
         breakout_reference,atr14,avg_value20,volume_ratio,trend,daily_signal,swing_signal,
         technical_score,trend_score,momentum_score,volume_score,breakout_score,risk_score,
         candidate_label,data_quality,daily_entry,daily_stop_loss,daily_tp1,daily_tp2,
         swing_entry,swing_stop_loss,swing_tp1,swing_tp2,support1,support2,resistance1,resistance2,model_version)
        VALUES
        (:symbol,:trade_date,:close,:ma20,:ma50,:ma200,:rsi14,:macd,:macd_signal,:bb_upper,:bb_middle,:bb_lower,
         :breakout_reference,:atr14,:avg_value20,:volume_ratio,:trend,:daily_signal,:swing_signal,
         :technical_score,:trend_score,:momentum_score,:volume_score,:breakout_score,:risk_score,
         :candidate_label,:data_quality,:daily_entry,:daily_stop_loss,:daily_tp1,:daily_tp2,
         :swing_entry,:swing_stop_loss,:swing_tp1,:swing_tp2,:support1,:support2,:resistance1,:resistance2,:model_version)
        ON CONFLICT(symbol,trade_date) DO UPDATE SET
         close=EXCLUDED.close,ma20=EXCLUDED.ma20,ma50=EXCLUDED.ma50,ma200=EXCLUDED.ma200,
         rsi14=EXCLUDED.rsi14,macd=EXCLUDED.macd,macd_signal=EXCLUDED.macd_signal,
         bb_upper=EXCLUDED.bb_upper,bb_middle=EXCLUDED.bb_middle,bb_lower=EXCLUDED.bb_lower,
         breakout_reference=EXCLUDED.breakout_reference,atr14=EXCLUDED.atr14,
         avg_value20=EXCLUDED.avg_value20,volume_ratio=EXCLUDED.volume_ratio,trend=EXCLUDED.trend,
         daily_signal=EXCLUDED.daily_signal,swing_signal=EXCLUDED.swing_signal,
         technical_score=EXCLUDED.technical_score,trend_score=EXCLUDED.trend_score,
         momentum_score=EXCLUDED.momentum_score,volume_score=EXCLUDED.volume_score,
         breakout_score=EXCLUDED.breakout_score,risk_score=EXCLUDED.risk_score,
         candidate_label=EXCLUDED.candidate_label,data_quality=EXCLUDED.data_quality,
         daily_entry=EXCLUDED.daily_entry,daily_stop_loss=EXCLUDED.daily_stop_loss,
         daily_tp1=EXCLUDED.daily_tp1,daily_tp2=EXCLUDED.daily_tp2,
         swing_entry=EXCLUDED.swing_entry,swing_stop_loss=EXCLUDED.swing_stop_loss,
         swing_tp1=EXCLUDED.swing_tp1,swing_tp2=EXCLUDED.swing_tp2,
         support1=EXCLUDED.support1,support2=EXCLUDED.support2,
         resistance1=EXCLUDED.resistance1,resistance2=EXCLUDED.resistance2,
         model_version=EXCLUDED.model_version,updated_at=NOW()
    ''')
    rank_records = _records_for_db(
        ranked[["symbol", "liquidity_rank", "avg_value20", "close", "trend"]]
    )
    rank_insert = text('''
        INSERT INTO stock_dynamic_universe
        (as_of_date,symbol,liquidity_rank,avg_value20,close,trend)
        VALUES(:asof,:symbol,:liquidity_rank,:avg_value20,:close,:trend)
        ON CONFLICT(as_of_date,symbol) DO UPDATE SET
         liquidity_rank=EXCLUDED.liquidity_rank,avg_value20=EXCLUDED.avg_value20,
         close=EXCLUDED.close,trend=EXCLUDED.trend,updated_at=NOW()
    ''')

    with engine.begin() as conn:
        conn.execute(snapshot_insert, snapshot_records)
        # Remove stale rows only for the snapshot date being rebuilt. Older
        # snapshot history and the complete Master Registry are untouched.
        snapshot_symbols = set(snapshot.symbol.astype(str))
        existing_snapshot_symbols = conn.execute(
            text("SELECT symbol FROM stock_technical_snapshot WHERE trade_date=:d"), {"d": asof}
        ).scalars().all()
        stale_snapshot_symbols = [s for s in existing_snapshot_symbols if str(s) not in snapshot_symbols]
        if stale_snapshot_symbols:
            conn.execute(
                text("DELETE FROM stock_technical_snapshot WHERE trade_date=:d AND symbol=:s"),
                [{"d": asof, "s": s} for s in stale_snapshot_symbols],
            )

        if ranked_symbols:
            existing_members = conn.execute(
                text("SELECT symbol FROM stock_dynamic_universe WHERE as_of_date=:d"), {"d": asof}
            ).scalars().all()
            stale_members = [s for s in existing_members if str(s) not in ranked_symbols]
            if stale_members:
                conn.execute(
                    text("DELETE FROM stock_dynamic_universe WHERE as_of_date=:d AND symbol=:s"),
                    [{"d": asof, "s": s} for s in stale_members],
                )
        conn.execute(rank_insert, [dict(row, asof=asof) for row in rank_records])

        if not history_features.empty:
            history_columns = [
                "symbol", "trade_date", "open", "high", "low", "close", "volume",
                "ma20", "ma50", "ma200", "rsi14", "macd", "macd_signal",
                "bb_upper", "bb_middle", "bb_lower", "atr14", "avg_value20", "volume_ratio",
                "breakout_reference", "trend_score", "momentum_score", "volume_score",
                "breakout_score", "risk_score", "technical_score", "candidate_label",
                "data_quality", "trend", "daily_signal", "swing_signal", "liquidity_rank",
                "is_dynamic_top150", "model_version",
            ]
            history_records = _records_for_db(history_features[history_columns])
            history_insert = text('''
                INSERT INTO stock_technical_history
                (symbol,trade_date,open,high,low,close,volume,ma20,ma50,ma200,rsi14,macd,macd_signal,
                 bb_upper,bb_middle,bb_lower,atr14,avg_value20,volume_ratio,breakout_reference,
                 trend_score,momentum_score,volume_score,breakout_score,risk_score,technical_score,
                 candidate_label,data_quality,trend,daily_signal,swing_signal,liquidity_rank,
                 is_dynamic_top150,model_version,updated_at)
                VALUES
                (:symbol,:trade_date,:open,:high,:low,:close,:volume,:ma20,:ma50,:ma200,:rsi14,:macd,:macd_signal,
                 :bb_upper,:bb_middle,:bb_lower,:atr14,:avg_value20,:volume_ratio,:breakout_reference,
                 :trend_score,:momentum_score,:volume_score,:breakout_score,:risk_score,:technical_score,
                 :candidate_label,:data_quality,:trend,:daily_signal,:swing_signal,:liquidity_rank,
                 :is_dynamic_top150,:model_version,NOW())
                ON CONFLICT(symbol,trade_date) DO UPDATE SET
                 open=EXCLUDED.open,high=EXCLUDED.high,low=EXCLUDED.low,close=EXCLUDED.close,
                 volume=EXCLUDED.volume,ma20=EXCLUDED.ma20,ma50=EXCLUDED.ma50,ma200=EXCLUDED.ma200,
                 rsi14=EXCLUDED.rsi14,macd=EXCLUDED.macd,macd_signal=EXCLUDED.macd_signal,
                 bb_upper=EXCLUDED.bb_upper,bb_middle=EXCLUDED.bb_middle,bb_lower=EXCLUDED.bb_lower,
                 atr14=EXCLUDED.atr14,avg_value20=EXCLUDED.avg_value20,volume_ratio=EXCLUDED.volume_ratio,
                 breakout_reference=EXCLUDED.breakout_reference,trend_score=EXCLUDED.trend_score,
                 momentum_score=EXCLUDED.momentum_score,volume_score=EXCLUDED.volume_score,
                 breakout_score=EXCLUDED.breakout_score,risk_score=EXCLUDED.risk_score,
                 technical_score=EXCLUDED.technical_score,candidate_label=EXCLUDED.candidate_label,
                 data_quality=EXCLUDED.data_quality,trend=EXCLUDED.trend,daily_signal=EXCLUDED.daily_signal,
                 swing_signal=EXCLUDED.swing_signal,liquidity_rank=EXCLUDED.liquidity_rank,
                 is_dynamic_top150=EXCLUDED.is_dynamic_top150,model_version=EXCLUDED.model_version,updated_at=NOW()
            ''')
            conn.execute(history_insert, history_records)

    return len(snapshot), len(ranked)

def render_phase2(engine):
    if st is None:
        raise RuntimeError("Streamlit is required to render the Strategy Lab UI.")
    ensure_phase2_tables(engine)
    st.subheader('V3.8.0 — Technical Scoring, Trading Plan & Backtesting')
    st.caption('BUILD V3.8.0 | Dynamic Top 150, Technical Score, Risk Gate 1:2, TP1/TP2, support/resistance, dan portfolio backtest.')
    if st.button('Jalankan / Perbarui Analisis — V3.8.0',type='primary'):
        with st.spinner('Menghitung indikator, skor, dan rencana transaksi...'):
            n,topn=refresh_phase2(engine)
        if n==0: st.warning('Belum ada data historis yang memenuhi minimal 20 sesi.')
        else: st.success(f'Analisis V3.8.0 diperbarui: {n:,} saham; Dynamic Top {topn} diperbarui.')
    latest=pd.read_sql(text('SELECT MAX(trade_date) d FROM stock_technical_snapshot'),engine); asof=latest.iloc[0]['d']
    if pd.isna(asof): st.info('Klik tombol analisis untuk membangun snapshot pertama.'); return
    st.caption(f'Tanggal data analisis: {asof}')
    params={'d':asof}
    counts=pd.read_sql(text("SELECT COUNT(*) total,COUNT(*) FILTER(WHERE daily_signal<>'—') daily,COUNT(*) FILTER(WHERE swing_signal<>'—') swing,COUNT(*) FILTER(WHERE candidate_label='STRONG CANDIDATE') strong FROM stock_technical_snapshot WHERE trade_date=:d"),engine,params=params).iloc[0]
    a,b,c,d=st.columns(4); a.metric('Saham dianalisis',f"{int(counts.total):,}"); b.metric('Daily aktif',f"{int(counts.daily):,}"); c.metric('Swing aktif',f"{int(counts.swing):,}"); d.metric('Strong Candidate',f"{int(counts.strong):,}")
    tabs=st.tabs(['Dynamic Top 150','Daily Trading','Weekly Swing','Skor & Metodologi','Backtest Readiness'])
    base='symbol,close,technical_score,candidate_label,trend,ma20,ma50,ma200,rsi14,macd,macd_signal,volume_ratio,avg_value20,atr14,breakout_reference,support1,support2,resistance1,resistance2,breakout_score,data_quality,model_version'
    with tabs[0]:
        df=pd.read_sql(text(f'''SELECT u.liquidity_rank,s.symbol,s.close,s.technical_score,s.candidate_label,s.trend,s.ma20,s.ma50,s.ma200,s.support1,s.support2,s.resistance1,s.resistance2,s.rsi14,s.macd,s.macd_signal,s.volume_ratio,s.avg_value20,s.atr14,s.data_quality FROM stock_dynamic_universe u JOIN stock_technical_snapshot s ON s.symbol=u.symbol AND s.trade_date=u.as_of_date WHERE u.as_of_date=:d ORDER BY u.liquidity_rank'''),engine,params=params)
        st.dataframe(df,use_container_width=True,hide_index=True); st.download_button('Unduh Dynamic Top 150 CSV',df.to_csv(index=False).encode('utf-8-sig'),'dynamic_top150_phase2_1_1.csv','text/csv')
    with tabs[1]:
        cols=base+',daily_signal,daily_entry,daily_stop_loss,daily_tp1,daily_tp2'
        df=pd.read_sql(text(f"SELECT {cols} FROM stock_technical_snapshot WHERE trade_date=:d AND daily_signal<>'—' ORDER BY technical_score DESC NULLS LAST,avg_value20 DESC"),engine,params=params)
        st.dataframe(df,use_container_width=True,hide_index=True); st.download_button('Unduh Daily Trading CSV',df.to_csv(index=False).encode('utf-8-sig'),'daily_trading_phase2_1_1.csv','text/csv')
    with tabs[2]:
        cols=base+',swing_signal,swing_entry,swing_stop_loss,swing_tp1,swing_tp2'
        df=pd.read_sql(text(f"SELECT {cols} FROM stock_technical_snapshot WHERE trade_date=:d AND swing_signal<>'—' ORDER BY technical_score DESC NULLS LAST,avg_value20 DESC"),engine,params=params)
        st.dataframe(df,use_container_width=True,hide_index=True); st.download_button('Unduh Weekly Swing CSV',df.to_csv(index=False).encode('utf-8-sig'),'weekly_swing_phase2_1_1.csv','text/csv')
    with tabs[3]:
        st.markdown('**Bobot Technical Score awal**')
        st.dataframe(pd.DataFrame([{'Komponen':'Tren MA20/50/200','Bobot':'25%'},{'Komponen':'Momentum RSI & MACD','Bobot':'20%'},{'Komponen':'Volume & likuiditas','Bobot':'20%'},{'Komponen':'Breakout & Bollinger Bands','Bobot':'20%'},{'Komponen':'Risiko & ATR','Bobot':'15%'}]),hide_index=True,use_container_width=True)
        st.markdown('**Kategori kandidat**'); st.write('85–100: STRONG CANDIDATE · 75–84,99: BUY CANDIDATE · 60–74,99: WATCHLIST · di bawah 60: AVOID.')
        st.markdown('**Support & Resistance**'); st.write('Support 1/2 dan Resistance 1/2 memakai pivot swing high/low lima sesi yang telah terkonfirmasi, dalam lookback maksimum 120 sesi. Level terdekat di bawah harga menjadi support; level terdekat di atas harga menjadi resistance. Level dapat kosong jika belum ada pivot yang memenuhi syarat.')
        st.markdown('**Definisi Breakout**'); st.write('Breakout reference = high tertinggi dari 20 sesi sebelumnya (tanpa memasukkan candle hari ini). Skor tertinggi diberikan saat close menembus resistance tersebut dan volume_ratio minimal 1,5.')
        st.markdown('**Rencana berbasis ATR (harga indikatif)**')
        st.write('Daily: Entry referensi = harga penutupan, Stop Loss = Entry − 1 × ATR, TP1 = Entry + 2 × ATR (2R), TP2 = Entry + 3 × ATR (3R). Weekly Swing: Entry referensi = harga penutupan, Stop Loss = Entry − 1,5 × ATR, TP1 = Entry + 3 × ATR (2R), TP2 = Entry + 4 × ATR (±2,67R).')
        st.warning('Entry adalah harga referensi penutupan, bukan order otomatis atau jaminan eksekusi. Rencana ATR V3.8.0 adalah baseline riset dan wajib diuji dengan backtest out-of-sample sebelum digunakan untuk keputusan transaksi.')
    with tabs[4]:
        from backtest_engine import (ensure_backtest_tables, get_history_coverage,
            load_ohlcv_history, build_historical_features, persist_historical_features,
            load_features_for_backtest)
        from portfolio_engine import (ensure_portfolio_tables, run_portfolio_backtest,
            save_portfolio_result)
        ensure_backtest_tables(engine)
        ensure_portfolio_tables(engine)
        st.subheader('Phase 2.2.1 — Portfolio Backtesting & Risk Management')
        st.write('Fitur 2.2.1 menambahkan simulasi portofolio dengan kas, ukuran posisi berbasis risiko, batas posisi bersamaan, pembulatan lot, dan kurva ekuitas harian. Data OHLCV dan snapshot historis lama tidak dihapus.')
        coverage = get_history_coverage(engine)
        h = coverage['ohlcv']; f = coverage['features']
        c1,c2,c3,c4 = st.columns(4)
        c1.metric('Baris OHLCV', f"{int(h['rows'] or 0):,}")
        c2.metric('Simbol OHLCV', f"{int(h['symbols'] or 0):,}")
        c3.metric('Tanggal perdagangan OHLCV', f"{int(h['trading_dates'] or 0):,}")
        c4.metric('Tanggal fitur historis', f"{int(f['dates'] or 0):,}")
        st.caption(f"Rentang OHLCV: {h['first_date']} sampai {h['last_date']} | Fitur Phase 2.2.1: {f['rows']:,} baris, {f['scored_rows']:,} baris memiliki skor.")

        if st.button('1. Bangun / Perbarui Snapshot Historis Phase 2.2.1', type='primary'):
            try:
                with st.spinner('Membaca OHLCV dan menghitung indikator historis per saham/per tanggal...'):
                    raw_history = load_ohlcv_history(engine)
                    historical_features = build_historical_features(raw_history, top_n=150)
                    stored = persist_historical_features(engine, historical_features)
                st.success(f"Snapshot historis dibangun: {stored:,} baris fitur; tanggal perdagangan {historical_features['trade_date'].nunique():,}; skor valid {int(historical_features['technical_score'].notna().sum()):,}.")
            except Exception as exc:
                st.error(f'Gagal membangun snapshot historis: {exc}')

        st.divider()
        st.markdown('**2. Konfigurasi backtest**')
        coverage = get_history_coverage(engine)
        f = coverage['features']; h = coverage['ohlcv']
        if not f['rows'] or not f['scored_rows']:
            st.info('Bangun snapshot historis terlebih dahulu dengan tombol di atas.')
        else:
            scored_dates = pd.read_sql(text('SELECT MIN(trade_date) first_scored, MAX(trade_date) last_scored FROM stock_technical_history WHERE technical_score IS NOT NULL'),engine).iloc[0]
            first_scored, last_scored = scored_dates['first_scored'], scored_dates['last_scored']
            if pd.isna(first_scored) or pd.isna(last_scored):
                st.warning('Belum ada rentang tanggal yang memiliki indikator lengkap.')
            else:
                left,right = st.columns(2)
                strategy_label = left.selectbox('Strategi yang diuji', ['Daily Trading','Weekly Swing'])
                strategy_code = 'DAILY' if strategy_label == 'Daily Trading' else 'WEEKLY'
                date_range = right.date_input('Rentang tanggal sinyal', value=(first_scored,last_scored), min_value=first_scored, max_value=last_scored)
                fee1,fee2,slip = st.columns(3)
                buy_fee = fee1.number_input('Biaya beli (bps)', min_value=0.0, max_value=500.0, value=15.0, step=1.0, help='Nilai awal contoh; sesuaikan dengan tarif broker Anda.')
                sell_fee = fee2.number_input('Biaya jual (bps)', min_value=0.0, max_value=500.0, value=25.0, step=1.0, help='Nilai awal contoh; sesuaikan dengan tarif broker Anda.')
                slippage = slip.number_input('Slippage per sisi (bps)', min_value=0.0, max_value=500.0, value=10.0, step=1.0, help='Asumsi simulasi, bukan data slippage aktual.')
                st.markdown('**Pengaturan modal dan risiko portofolio**')
                p1,p2,p3 = st.columns(3)
                initial_capital = p1.number_input('Modal awal (Rp)', min_value=1_000_000, max_value=10_000_000_000, value=50_000_000, step=5_000_000, help='Default Rp50 juta; dapat disesuaikan dengan modal uji.')
                risk_per_trade = p2.number_input('Risiko maksimum per transaksi (%)', min_value=0.1, max_value=5.0, value=1.0, step=0.1, help='Anggaran risiko berdasarkan jarak entry ke stop; gap dapat menyebabkan kerugian lebih besar.')
                max_positions = p3.number_input('Maksimum posisi bersamaan', min_value=1, max_value=30, value=5, step=1)
                p4,p5,p6 = st.columns(3)
                max_position_pct = p4.number_input('Batas alokasi per posisi (%)', min_value=1.0, max_value=100.0, value=20.0, step=1.0)
                max_exposure_pct = p5.number_input('Batas total eksposur (%)', min_value=1.0, max_value=100.0, value=100.0, step=5.0)
                lot_size = p6.number_input('Ukuran lot (saham)', min_value=1, max_value=10000, value=100, step=100, help='Default 100 saham per lot untuk saham BEI.')
                st.caption('Sinyal diketahui pada penutupan; entry pada OPEN sesi berikutnya. Satu posisi aktif per saham; tidak ada pyramiding. Gap exit diproses pada OPEN sebelum entry baru. Jika SL dan TP tersentuh pada candle yang sama, SL diasumsikan terjadi lebih dahulu. Posisi tersisa dilikuidasi pada harga penutupan data terakhir.')
                st.warning('Biaya 15/25 bps dan slippage 10 bps adalah asumsi contoh. Ukuran posisi memakai risiko 1% dari ekuitas, batas alokasi 20%, maksimum 5 posisi, eksposur 100%, dan lot 100. Ini simulasi riset; gap, likuiditas, corporate action, survivorship bias, dan benchmark IHSG masih perlu validasi.')
                if st.button('3. Jalankan Portfolio Backtest — Phase 2.2.1', type='primary'):
                    if not isinstance(date_range,(tuple,list)) or len(date_range) != 2:
                        st.error('Pilih tanggal mulai dan tanggal akhir.')
                    else:
                        start_dt,end_dt = date_range
                        try:
                            with st.spinner('Mensimulasikan kas, entry/exit simultan, ukuran lot, posisi, dan ekuitas harian...'):
                                all_features = load_features_for_backtest(engine,start_dt,h['last_date'])
                                result = run_portfolio_backtest(
                                    all_features, strategy_code, start_dt, end_dt,
                                    buy_fee_bps=buy_fee, sell_fee_bps=sell_fee, slippage_bps=slippage,
                                    initial_capital=float(initial_capital), risk_per_trade_pct=float(risk_per_trade),
                                    max_concurrent_positions=int(max_positions), max_position_pct=float(max_position_pct),
                                    max_gross_exposure_pct=float(max_exposure_pct), lot_size=int(lot_size),
                                )
                                save_portfolio_result(engine,result,start_dt,end_dt,buy_fee,sell_fee,slippage)
                            st.success(f"Portfolio backtest selesai. Run ID: {result['run_id']} | Trade selesai: {result['trades_count']:,} dari {result['signals_count']:,} sinyal.")
                            m = result['metrics']
                            a1,a2,a3,a4 = st.columns(4)
                            a1.metric('Ekuitas akhir', f"Rp {m['final_equity']:,.0f}")
                            a2.metric('Total return portofolio', f"{m['total_return_pct']:.2f}%")
                            a3.metric('Maximum drawdown portofolio', f"{m['max_drawdown_pct']:.2f}%")
                            a4.metric('Trade selesai', f"{m['trades_completed']:,}")
                            b1,b2,b3,b4 = st.columns(4)
                            b1.metric('Win rate net', '—' if m['win_rate_pct'] is None else f"{m['win_rate_pct']:.2f}%")
                            b2.metric('Rata-rata return/trade net', '—' if m['average_net_return_pct'] is None else f"{m['average_net_return_pct']:.3f}%")
                            b3.metric('Profit factor', '—' if m['profit_factor'] is None else str(m['profit_factor']))
                            b4.metric('Eksposur rata-rata', f"{m['avg_gross_exposure_pct']:.1f}%")
                            st.markdown('**Kurva ekuitas portofolio harian**')
                            equity_df = pd.DataFrame(result['portfolio_daily'])
                            if not equity_df.empty:
                                equity_df['trade_date'] = pd.to_datetime(equity_df['trade_date'])
                                st.line_chart(equity_df.set_index('trade_date')['equity'])
                                st.dataframe(equity_df.tail(30),use_container_width=True,hide_index=True)
                                st.download_button('Unduh kurva ekuitas CSV',equity_df.to_csv(index=False).encode('utf-8-sig'),'phase2_2_1_portfolio_equity.csv','text/csv')
                            st.markdown('**Alasan exit**')
                            st.dataframe(pd.DataFrame([{'exit_reason':k,'jumlah':v} for k,v in result['exit_reasons'].items()]),use_container_width=True,hide_index=True)
                            st.markdown('**Entry yang dilewati karena batas portofolio**')
                            st.dataframe(pd.DataFrame([{'alasan':k,'jumlah':v} for k,v in m['skipped_entries'].items()]),use_container_width=True,hide_index=True)
                            trades_df = pd.DataFrame(result['trades'])
                            if not trades_df.empty:
                                st.markdown('**Rincian trade portofolio (maksimal 100 baris pertama)**')
                                st.dataframe(trades_df.head(100),use_container_width=True,hide_index=True)
                                st.download_button('Unduh detail trade portofolio CSV',trades_df.to_csv(index=False).encode('utf-8-sig'),'phase2_2_1_portfolio_trades.csv','text/csv')
                            st.caption(f"Konfigurasi: modal Rp{initial_capital:,.0f}; risiko {risk_per_trade:.2f}%/trade; maksimum {max_positions} posisi; lot {lot_size}. Maksimum posisi aktual: {m['max_concurrent_positions_seen']}. Drawdown dihitung dari kurva ekuitas portofolio harian mark-to-market, bukan urutan return transaksi.")
                        except Exception as exc:
                            st.error(f'Portfolio backtest gagal dijalankan: {exc}')

        st.divider()
        st.markdown('**Riwayat backtest tersimpan (run lama SIGNAL_LEVEL tetap dipertahankan)**')
        runs = pd.read_sql(text("SELECT run_id,strategy,COALESCE(backtest_mode,'SIGNAL_LEVEL') AS backtest_mode,start_date,end_date,signal_count,trade_count,status,completed_at FROM backtest_runs ORDER BY completed_at DESC LIMIT 20"),engine)
        st.dataframe(runs,use_container_width=True,hide_index=True)
        if not runs.empty:
            selected_run = st.selectbox('Buka hasil Run ID', runs['run_id'].tolist(), key='phase22_selected_run')
            saved = pd.read_sql(text('SELECT metrics_json FROM backtest_runs WHERE run_id=:r'),engine,params={'r':selected_run})
            if not saved.empty and saved.iloc[0]['metrics_json']:
                saved_metrics = json.loads(saved.iloc[0]['metrics_json'])
                st.markdown('**Ringkasan run tersimpan**')
                q1,q2,q3,q4 = st.columns(4)
                if saved_metrics.get('backtest_mode') == 'PORTFOLIO':
                    q1.metric('Total return portofolio', '—' if saved_metrics.get('total_return_pct') is None else f"{saved_metrics['total_return_pct']:.2f}%")
                    q2.metric('Maximum drawdown', '—' if saved_metrics.get('max_drawdown_pct') is None else f"{saved_metrics['max_drawdown_pct']:.2f}%")
                    q3.metric('Ekuitas akhir', '—' if saved_metrics.get('final_equity') is None else f"Rp {saved_metrics['final_equity']:,.0f}")
                    q4.metric('Trade selesai', f"{saved_metrics.get('trades_completed',0):,}")
                else:
                    q1.metric('Trade selesai', f"{saved_metrics.get('trades_completed',0):,}")
                    q2.metric('Win rate net', '—' if saved_metrics.get('win_rate_pct') is None else f"{saved_metrics['win_rate_pct']:.2f}%")
                    q3.metric('Rata-rata net', '—' if saved_metrics.get('average_net_return_pct') is None else f"{saved_metrics['average_net_return_pct']:.3f}%")
                    q4.metric('Profit factor', '—' if saved_metrics.get('profit_factor') is None else str(saved_metrics.get('profit_factor')))
                saved_trades = pd.read_sql(text('SELECT symbol,signal_date,entry_date,entry_price,stop_loss,take_profit,exit_date,exit_price,holding_sessions,exit_reason,gross_return_pct,net_return_pct,shares,entry_notional,allocation_pct FROM backtest_trades WHERE run_id=:r ORDER BY exit_date,symbol'),engine,params={'r':selected_run})
                if not saved_trades.empty:
                    st.dataframe(saved_trades.head(100),use_container_width=True,hide_index=True)
                    st.download_button('Unduh trade run tersimpan CSV',saved_trades.to_csv(index=False).encode('utf-8-sig'),f'{selected_run}_trades.csv','text/csv')
                saved_curve = pd.read_sql(text('SELECT trade_date,equity,cash,market_value,gross_exposure,positions_count,daily_return_pct,drawdown_pct FROM backtest_portfolio_daily WHERE run_id=:r ORDER BY trade_date'),engine,params={'r':selected_run})
                if not saved_curve.empty:
                    st.markdown('**Kurva ekuitas run tersimpan**')
                    saved_curve['trade_date'] = pd.to_datetime(saved_curve['trade_date'])
                    st.line_chart(saved_curve.set_index('trade_date')['equity'])
                    st.download_button('Unduh kurva ekuitas run tersimpan CSV',saved_curve.to_csv(index=False).encode('utf-8-sig'),f'{selected_run}_equity.csv','text/csv')
        st.info('Keterbatasan riset: OHLC mentah masih dipakai; corporate action adjustment, benchmark IHSG, dan cakupan saham delisting belum tervalidasi penuh. Drawdown portofolio Phase 2.2.1 memakai kurva ekuitas harian mark-to-market, tetapi belum mencakup spread/order-book dan batas likuiditas aktual.')
