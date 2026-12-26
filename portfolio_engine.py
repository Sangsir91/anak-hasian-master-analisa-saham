from __future__ import annotations

import json
import math
import uuid
from datetime import date
from typing import Any

import numpy as np
import pandas as pd
from sqlalchemy import text

from backtest_engine import _net_return

PORTFOLIO_DDL = """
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
CREATE INDEX IF NOT EXISTS ix_backtest_portfolio_daily_run ON backtest_portfolio_daily(run_id, trade_date);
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
"""


def ensure_portfolio_tables(engine) -> None:
    """Additive schema migration only; prior runs and source data are preserved."""
    with engine.begin() as conn:
        for statement in PORTFOLIO_DDL.split(";"):
            if statement.strip():
                conn.execute(text(statement))


def _lot_floor(shares: float, lot_size: int) -> int:
    if not np.isfinite(shares) or shares <= 0:
        return 0
    return int(math.floor(shares / lot_size) * lot_size)


def run_portfolio_backtest(
    features: pd.DataFrame,
    strategy: str,
    start_date: date,
    end_date: date,
    buy_fee_bps: float = 15.0,
    sell_fee_bps: float = 25.0,
    slippage_bps: float = 10.0,
    initial_capital: float = 50_000_000.0,
    risk_per_trade_pct: float = 1.0,
    max_concurrent_positions: int = 5,
    max_position_pct: float = 20.0,
    max_gross_exposure_pct: float = 100.0,
    lot_size: int = 100,
    min_score: float = 75.0,
) -> dict[str, Any]:
    """Simulate a concurrent, cash-constrained IDX portfolio with daily mark-to-market equity.

    Rules:
      * Signal is known at signal-day close; entry is next symbol trading-session OPEN.
      * At most one active position per symbol; no pyramiding.
      * Gap exits of existing holdings are processed at OPEN before new entries.
      * New entries are ranked by score desc, then liquidity rank asc, then symbol.
      * Position size is bounded by risk budget, max position allocation, portfolio exposure,
        available cash, and exchange lot size.
      * Intraday stop/target conflicts resolve conservatively as stop first.
      * Remaining holdings are liquidated at last available close (END_OF_DATA).
    """
    strategy = str(strategy).upper()
    if strategy not in {"DAILY", "WEEKLY"}:
        raise ValueError("strategy harus DAILY atau WEEKLY")
    if features is None or features.empty:
        raise ValueError("Snapshot historis kosong. Bangun snapshot historis terlebih dahulu.")
    if end_date < start_date:
        raise ValueError("Tanggal akhir tidak boleh lebih awal dari tanggal mulai.")
    if not np.isfinite(float(initial_capital)) or initial_capital <= 0:
        raise ValueError("Modal awal harus berupa angka positif.")
    if any(not np.isfinite(float(v)) or float(v) < 0 for v in (buy_fee_bps, sell_fee_bps, slippage_bps)):
        raise ValueError("Biaya beli, biaya jual, dan slippage harus berupa angka >= 0.")
    if not 0 < risk_per_trade_pct <= 10:
        raise ValueError("Risiko per transaksi harus >0 dan <=10%.")
    if max_concurrent_positions < 1 or lot_size < 1:
        raise ValueError("Jumlah posisi maksimum dan ukuran lot harus positif.")
    if not 0 < max_position_pct <= 100 or not 0 < max_gross_exposure_pct <= 100:
        raise ValueError("Batas alokasi posisi dan eksposur harus >0 sampai 100%.")

    signal_col = "daily_signal" if strategy == "DAILY" else "swing_signal"
    max_hold = 5 if strategy == "DAILY" else 20
    stop_mult, target_mult = (1.5, 2.0) if strategy == "DAILY" else (2.0, 3.0)
    required = {
        "symbol", "trade_date", "open", "high", "low", "close", "atr14",
        "technical_score", "candidate_label", "data_quality", signal_col, "is_dynamic_top150",
    }
    missing = required - set(features.columns)
    if missing:
        raise ValueError(f"Kolom fitur backtest tidak lengkap: {sorted(missing)}")

    x = features.copy()
    x["symbol"] = x["symbol"].astype(str).str.upper().str.replace(".JK", "", regex=False)
    x["trade_date"] = pd.to_datetime(x["trade_date"], errors="coerce")
    for col in ["open", "high", "low", "close", "atr14", "technical_score"]:
        x[col] = pd.to_numeric(x[col], errors="coerce")
    if "liquidity_rank" not in x.columns:
        x["liquidity_rank"] = np.nan
    else:
        x["liquidity_rank"] = pd.to_numeric(x["liquidity_rank"], errors="coerce")
    x = x.dropna(subset=["symbol", "trade_date", "open", "high", "low", "close"])
    x = x.sort_values(["trade_date", "symbol"]).reset_index(drop=True)

    signals = x[
        (x["trade_date"].dt.date >= start_date)
        & (x["trade_date"].dt.date <= end_date)
        & x[signal_col].isin(["STRONG CANDIDATE", "BUY CANDIDATE"])
        & (x["data_quality"] == "OK")
        & (x["is_dynamic_top150"] == True)
        & (x["technical_score"] >= min_score)
    ].copy()

    groups = {sym: grp.sort_values("trade_date").reset_index(drop=True)
              for sym, grp in x.groupby("symbol", sort=False)}
    idx_maps = {sym: {pd.Timestamp(d): i for i, d in enumerate(grp["trade_date"])}
                for sym, grp in groups.items()}
    rows_by_date = {
        pd.Timestamp(dt): group.set_index("symbol", drop=False)
        for dt, group in x.groupby("trade_date", sort=True)
    }

    candidates_by_entry_date: dict[pd.Timestamp, list[dict[str, Any]]] = {}
    skipped_no_entry = 0
    skipped_no_atr = 0
    for sig in signals.itertuples(index=False):
        sym = str(sig.symbol)
        group = groups[sym]
        sig_date = pd.Timestamp(sig.trade_date)
        sig_idx = idx_maps[sym].get(sig_date)
        if sig_idx is None or sig_idx + 1 >= len(group):
            skipped_no_entry += 1
            continue
        atr = float(sig.atr14) if pd.notna(sig.atr14) else np.nan
        if not np.isfinite(atr) or atr <= 0:
            skipped_no_atr += 1
            continue
        entry_bar = group.iloc[sig_idx + 1]
        entry_date = pd.Timestamp(entry_bar.trade_date)
        entry_open = float(entry_bar.open)
        if not np.isfinite(entry_open) or entry_open <= 0:
            skipped_no_entry += 1
            continue
        candidates_by_entry_date.setdefault(entry_date, []).append({
            "symbol": sym,
            "signal_date": sig_date,
            "entry_date": entry_date,
            "entry_open": entry_open,
            "atr": atr,
            "signal_score": float(sig.technical_score),
            "candidate_label": str(sig.candidate_label or ""),
            "liquidity_rank": int(sig.liquidity_rank) if pd.notna(sig.liquidity_rank) else 999999,
        })

    calendar = [dt for dt in sorted(rows_by_date) if dt.date() >= start_date]
    if not calendar:
        raise ValueError("Tidak ada tanggal perdagangan dalam rentang simulasi.")

    buy_fee = buy_fee_bps / 10_000.0
    sell_fee = sell_fee_bps / 10_000.0
    slip = slippage_bps / 10_000.0
    cash = float(initial_capital)
    positions: dict[str, dict[str, Any]] = {}
    last_marks: dict[str, float] = {}
    trades: list[dict[str, Any]] = []
    equity_rows: list[dict[str, Any]] = []
    skips = {
        "SYMBOL_ALREADY_OPEN": 0,
        "MAX_CONCURRENT_POSITIONS": 0,
        "INSUFFICIENT_CASH_OR_LOT": 0,
        "MAX_GROSS_EXPOSURE": 0,
    }
    prior_equity = float(initial_capital)
    peak_equity = float(initial_capital)
    max_positions_seen = 0
    total_buy_fees = total_sell_fees = total_buy_slippage = total_sell_slippage = 0.0

    def close_position(symbol: str, raw_exit: float, dt: pd.Timestamp, reason: str) -> None:
        nonlocal cash, total_sell_fees, total_sell_slippage
        pos = positions.pop(symbol)
        exit_exec = raw_exit * (1.0 - slip)
        exit_slippage_cost = pos["shares"] * max(raw_exit - exit_exec, 0.0)
        exit_fee_value = pos["shares"] * exit_exec * sell_fee
        proceeds = pos["shares"] * exit_exec * (1.0 - sell_fee)
        cash += proceeds
        total_sell_fees += exit_fee_value
        total_sell_slippage += exit_slippage_cost
        net_pct = _net_return(pos["entry_raw"], raw_exit, buy_fee_bps, sell_fee_bps, slippage_bps)
        gross_pct = (raw_exit / pos["entry_raw"] - 1.0) * 100.0
        est_costs = pos["entry_fee_value"] + exit_fee_value + pos["entry_slippage_cost"] + exit_slippage_cost
        trades.append({
            "strategy": strategy,
            "symbol": symbol,
            "signal_date": pos["signal_date"].date(),
            "entry_date": pos["entry_date"].date(),
            "entry_price": pos["entry_raw"],
            "stop_loss": pos["stop"],
            "take_profit": pos["target"],
            "exit_date": dt.date(),
            "exit_price": raw_exit,
            "holding_sessions": pos["holding_sessions"],
            "exit_reason": reason,
            "gross_return_pct": gross_pct,
            "net_return_pct": net_pct,
            "signal_score": pos["signal_score"],
            "candidate_label": pos["candidate_label"],
            "max_favorable_excursion_pct": (pos["max_high"] / pos["entry_raw"] - 1.0) * 100.0,
            "max_adverse_excursion_pct": (pos["min_low"] / pos["entry_raw"] - 1.0) * 100.0,
            "shares": pos["shares"],
            "entry_notional": pos["shares"] * pos["entry_raw"],
            "entry_risk_budget": pos["risk_budget"],
            "allocation_pct": pos["allocation_pct"],
            "estimated_costs": est_costs,
        })

    for dt in calendar:
        day_group = rows_by_date[dt]
        bars = {str(sym): row for sym, row in day_group.iterrows()}

        # 1) Gap exits at OPEN for positions carried from previous sessions.
        for sym in list(positions):
            bar = bars.get(sym)
            if bar is None:
                continue
            open_px = float(bar.open)
            pos = positions[sym]
            if open_px <= pos["stop"]:
                close_position(sym, open_px, dt, "STOP_GAP")
            elif open_px >= pos["target"]:
                close_position(sym, open_px, dt, "TARGET_GAP")

        # 2) Enter new eligible positions at next-session OPEN.
        candidates = sorted(
            candidates_by_entry_date.get(dt, []),
            key=lambda c: (-c["signal_score"], c["liquidity_rank"], c["symbol"]),
        )
        for candidate in candidates:
            sym = candidate["symbol"]
            if sym in positions:
                skips["SYMBOL_ALREADY_OPEN"] += 1
                continue
            if len(positions) >= max_concurrent_positions:
                skips["MAX_CONCURRENT_POSITIONS"] += 1
                continue
            raw_entry = candidate["entry_open"]
            entry_exec = raw_entry * (1.0 + slip)
            stop = entry_exec - stop_mult * candidate["atr"]
            target = entry_exec + target_mult * candidate["atr"]
            if stop <= 0 or not np.isfinite(stop):
                skipped_no_atr += 1
                continue

            existing_market = 0.0
            for held_sym, held in positions.items():
                held_bar = bars.get(held_sym)
                mark = float(held_bar.open) if held_bar is not None else last_marks.get(held_sym, held["entry_raw"])
                existing_market += held["shares"] * mark
            equity_open = max(cash + existing_market, 0.0)
            if equity_open <= 0 or cash <= 0:
                skips["INSUFFICIENT_CASH_OR_LOT"] += 1
                continue

            risk_budget = equity_open * risk_per_trade_pct / 100.0
            risk_per_share = entry_exec - stop
            qty_risk = risk_budget / risk_per_share if risk_per_share > 0 else 0.0
            qty_position = (equity_open * max_position_pct / 100.0) / entry_exec
            exposure_room = max(equity_open * max_gross_exposure_pct / 100.0 - existing_market, 0.0)
            qty_exposure = exposure_room / entry_exec
            qty_cash = cash / (entry_exec * (1.0 + buy_fee))
            proposed_qty = min(qty_risk, qty_position, qty_exposure, qty_cash)
            shares = _lot_floor(proposed_qty, lot_size)
            if shares < lot_size:
                if exposure_room < entry_exec * lot_size:
                    skips["MAX_GROSS_EXPOSURE"] += 1
                else:
                    skips["INSUFFICIENT_CASH_OR_LOT"] += 1
                continue

            entry_cost = shares * entry_exec * (1.0 + buy_fee)
            if entry_cost > cash + 0.01:
                skips["INSUFFICIENT_CASH_OR_LOT"] += 1
                continue
            cash -= entry_cost
            entry_fee_value = shares * entry_exec * buy_fee
            entry_slippage_cost = shares * (entry_exec - raw_entry)
            total_buy_fees += entry_fee_value
            total_buy_slippage += entry_slippage_cost
            positions[sym] = {
                "signal_date": candidate["signal_date"],
                "entry_date": dt,
                "entry_raw": raw_entry,
                "entry_exec": entry_exec,
                "stop": stop,
                "target": target,
                "shares": shares,
                "risk_budget": risk_budget,
                "entry_fee_value": entry_fee_value,
                "entry_slippage_cost": entry_slippage_cost,
                "allocation_pct": (shares * raw_entry / equity_open) * 100.0,
                "signal_score": candidate["signal_score"],
                "candidate_label": candidate["candidate_label"],
                "holding_sessions": 0,
                "max_high": raw_entry,
                "min_low": raw_entry,
            }
            last_marks[sym] = raw_entry
            max_positions_seen = max(max_positions_seen, len(positions))

        # 3) Intraday exit tests and time exits. Newly opened trades are tested on entry day.
        for sym in list(positions):
            bar = bars.get(sym)
            if bar is None:
                continue
            pos = positions[sym]
            high_px, low_px, close_px = float(bar.high), float(bar.low), float(bar.close)
            pos["holding_sessions"] += 1
            pos["max_high"] = max(pos["max_high"], high_px)
            pos["min_low"] = min(pos["min_low"], low_px)
            if low_px <= pos["stop"] and high_px >= pos["target"]:
                close_position(sym, pos["stop"], dt, "STOP_BOTH_HIT_CONSERVATIVE")
            elif low_px <= pos["stop"]:
                close_position(sym, pos["stop"], dt, "STOP_LOSS")
            elif high_px >= pos["target"]:
                close_position(sym, pos["target"], dt, "TAKE_PROFIT")
            elif pos["holding_sessions"] >= max_hold:
                close_position(sym, close_px, dt, "TIME_EXIT")
            else:
                last_marks[sym] = close_px

        # 4) Liquidate residual positions at final available close.
        if dt == calendar[-1] and positions:
            for sym in list(positions):
                bar = bars.get(sym)
                final_px = float(bar.close) if bar is not None else last_marks.get(sym, positions[sym]["entry_raw"])
                close_position(sym, final_px, dt, "END_OF_DATA")

        market_value = sum(pos["shares"] * last_marks.get(sym, pos["entry_raw"])
                           for sym, pos in positions.items())
        equity = cash + market_value
        peak_equity = max(peak_equity, equity)
        drawdown = (equity / peak_equity - 1.0) * 100.0 if peak_equity > 0 else 0.0
        daily_return = (equity / prior_equity - 1.0) * 100.0 if prior_equity > 0 else 0.0
        equity_rows.append({
            "trade_date": dt.date(), "cash": cash, "market_value": market_value,
            "equity": equity, "gross_exposure": market_value,
            "positions_count": len(positions), "daily_return_pct": daily_return,
            "drawdown_pct": drawdown,
        })
        prior_equity = equity

    trades_df = pd.DataFrame(trades)
    returns = trades_df["net_return_pct"].astype(float).tolist() if not trades_df.empty else []
    wins = [v for v in returns if v > 0]
    losses = [v for v in returns if v < 0]
    profit_factor = sum(wins) / abs(sum(losses)) if losses else (float("inf") if wins else None)
    curve = pd.DataFrame(equity_rows)
    final_equity = float(curve.iloc[-1]["equity"]) if not curve.empty else float(initial_capital)
    total_return = (final_equity / initial_capital - 1.0) * 100.0
    max_drawdown = float(curve["drawdown_pct"].min()) if not curve.empty else 0.0
    elapsed_days = max(1, (pd.Timestamp(equity_rows[-1]["trade_date"]) - pd.Timestamp(equity_rows[0]["trade_date"])).days) if equity_rows else 1
    annualized = ((final_equity / initial_capital) ** (365.0 / elapsed_days) - 1.0) * 100.0 if final_equity > 0 else None
    if not curve.empty:
        exposure_pct = (curve["gross_exposure"] / curve["equity"].replace(0, np.nan)).fillna(0.0) * 100.0
        average_exposure = float(exposure_pct.mean())
        peak_exposure = float(exposure_pct.max())
    else:
        average_exposure = peak_exposure = 0.0
    metrics = {
        "backtest_mode": "PORTFOLIO",
        "strategy": strategy,
        "initial_capital": round(float(initial_capital), 2),
        "final_equity": round(final_equity, 2),
        "total_return_pct": round(total_return, 4),
        "annualized_return_pct": None if annualized is None else round(float(annualized), 4),
        "max_drawdown_pct": round(max_drawdown, 4),
        "win_rate_pct": round(len(wins) / len(returns) * 100.0, 2) if returns else None,
        "average_net_return_pct": round(float(np.mean(returns)), 4) if returns else None,
        "median_net_return_pct": round(float(np.median(returns)), 4) if returns else None,
        "profit_factor": "Infinity" if profit_factor is not None and np.isinf(profit_factor) else (None if profit_factor is None else round(float(profit_factor), 4)),
        "trades_completed": len(trades),
        "signals_count": int(len(signals)),
        "max_concurrent_positions_seen": max_positions_seen,
        "avg_gross_exposure_pct": round(average_exposure, 4),
        "max_gross_exposure_pct_realized": round(peak_exposure, 4),
        "average_holding_sessions": round(float(trades_df["holding_sessions"].mean()), 2) if not trades_df.empty else None,
        "buy_fees_estimated": round(total_buy_fees, 2),
        "sell_fees_estimated": round(total_sell_fees, 2),
        "buy_slippage_estimated": round(total_buy_slippage, 2),
        "sell_slippage_estimated": round(total_sell_slippage, 2),
        "estimated_total_fees_slippage": round(total_buy_fees + total_sell_fees + total_buy_slippage + total_sell_slippage, 2),
        "skipped_no_entry": skipped_no_entry,
        "skipped_no_atr": skipped_no_atr,
        "skipped_entries": skips,
        "initial_capital_config": round(float(initial_capital), 2),
        "risk_per_trade_pct": risk_per_trade_pct,
        "max_concurrent_positions_config": max_concurrent_positions,
        "max_position_pct_config": max_position_pct,
        "max_gross_exposure_pct_config": max_gross_exposure_pct,
        "lot_size": lot_size,
        "equity_curve_rows": len(equity_rows),
        "drawdown_definition": "Peak-to-trough dari kurva ekuitas portofolio harian mark-to-market; modal awal menjadi peak awal.",
        "execution_assumptions": "Sinyal saat penutupan; entry OPEN sesi berikutnya; gap exit diproses sebelum entry; posisi tunggal per saham; lot 100; SL lebih dahulu jika SL dan TP tersentuh dalam candle yang sama; sisa posisi dilikuidasi pada akhir data.",
        "limitations": "Belum menghilangkan survivorship bias, corporate-action adjustment belum diverifikasi, benchmark IHSG belum disertakan; hasil riset bukan performa live.",
    }
    exit_reasons = trades_df["exit_reason"].value_counts().to_dict() if not trades_df.empty else {}
    return {
        "run_id": "BT221-" + uuid.uuid4().hex[:12].upper(),
        "strategy": strategy,
        "max_holding_sessions": max_hold,
        "signals_count": int(len(signals)),
        "trades_count": len(trades),
        "trades": trades,
        "portfolio_daily": equity_rows,
        "exit_reasons": {str(k): int(v) for k, v in exit_reasons.items()},
        "metrics": metrics,
        "portfolio_config": {
            "initial_capital": initial_capital,
            "risk_per_trade_pct": risk_per_trade_pct,
            "max_concurrent_positions": max_concurrent_positions,
            "max_position_pct": max_position_pct,
            "max_gross_exposure_pct": max_gross_exposure_pct,
            "lot_size": lot_size,
        },
    }


def save_portfolio_result(engine, result: dict[str, Any], start_date: date, end_date: date,
                          buy_fee_bps: float, sell_fee_bps: float, slippage_bps: float) -> None:
    ensure_portfolio_tables(engine)
    cfg = result["portfolio_config"]
    metrics = result["metrics"]
    run_sql = text("""
        INSERT INTO backtest_runs(
            run_id, completed_at, model_version, strategy, start_date, end_date,
            buy_fee_bps, sell_fee_bps, slippage_bps, max_holding_sessions,
            signal_count, trade_count, status, metrics_json, notes, backtest_mode,
            initial_capital, risk_per_trade_pct, max_concurrent_positions,
            max_position_pct, max_gross_exposure_pct, lot_size
        ) VALUES (
            :run_id, NOW(), '2.2.1', :strategy, :start_date, :end_date,
            :buy_fee_bps, :sell_fee_bps, :slippage_bps, :max_holding_sessions,
            :signal_count, :trade_count, 'COMPLETED', :metrics_json, :notes, 'PORTFOLIO',
            :initial_capital, :risk_per_trade_pct, :max_concurrent_positions,
            :max_position_pct, :max_gross_exposure_pct, :lot_size
        )
    """)
    trade_sql = text("""
        INSERT INTO backtest_trades(
            run_id, strategy, symbol, signal_date, entry_date, entry_price, stop_loss, take_profit,
            exit_date, exit_price, holding_sessions, exit_reason, gross_return_pct, net_return_pct,
            signal_score, candidate_label, max_favorable_excursion_pct, max_adverse_excursion_pct,
            shares, entry_notional, entry_risk_budget, allocation_pct, estimated_costs
        ) VALUES (
            :run_id, :strategy, :symbol, :signal_date, :entry_date, :entry_price, :stop_loss, :take_profit,
            :exit_date, :exit_price, :holding_sessions, :exit_reason, :gross_return_pct, :net_return_pct,
            :signal_score, :candidate_label, :max_favorable_excursion_pct, :max_adverse_excursion_pct,
            :shares, :entry_notional, :entry_risk_budget, :allocation_pct, :estimated_costs
        )
    """)
    daily_sql = text("""
        INSERT INTO backtest_portfolio_daily(
            run_id, trade_date, cash, market_value, equity, gross_exposure,
            positions_count, daily_return_pct, drawdown_pct
        ) VALUES (
            :run_id, :trade_date, :cash, :market_value, :equity, :gross_exposure,
            :positions_count, :daily_return_pct, :drawdown_pct
        )
    """)
    with engine.begin() as conn:
        conn.execute(run_sql, {
            "run_id": result["run_id"], "strategy": result["strategy"],
            "start_date": start_date, "end_date": end_date,
            "buy_fee_bps": buy_fee_bps, "sell_fee_bps": sell_fee_bps,
            "slippage_bps": slippage_bps, "max_holding_sessions": result["max_holding_sessions"],
            "signal_count": result["signals_count"], "trade_count": result["trades_count"],
            "metrics_json": json.dumps(metrics, ensure_ascii=False, default=str),
            "notes": "Phase 2.2.1 concurrent portfolio simulation; research-only.",
            **cfg,
        })
        if result["trades"]:
            records = [dict(t, run_id=result["run_id"]) for t in result["trades"]]
            for start in range(0, len(records), 3000):
                conn.execute(trade_sql, records[start:start + 3000])
        if result["portfolio_daily"]:
            records = [dict(r, run_id=result["run_id"]) for r in result["portfolio_daily"]]
            for start in range(0, len(records), 3000):
                conn.execute(daily_sql, records[start:start + 3000])
