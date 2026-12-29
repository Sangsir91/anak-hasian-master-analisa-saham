from __future__ import annotations

import json
import os
import time
import uuid
import requests
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components
import yfinance as yf
from sqlalchemy import create_engine, text

from phase2_engine import ensure_phase2_tables, render_phase2, refresh_phase2
from data_ops_utils import select_registry_batch, sector_breakdown, filter_sector_frame, clean_optional_text
from tradingview_chart import build_tradingview_embed_html, normalize_idx_symbol
from cloud_config import resolve_database_url

# -----------------------------------------------------------------------------
# ANAK HASIAN MASTER ANALISA SAHAM — V3.8.0 Dynamic Universe & Risk-Gated Screening
# Additive pipeline and screener update; existing master registry and OHLCV are preserved.
# -----------------------------------------------------------------------------
st.set_page_config(
    page_title="ANAK HASIAN MASTER ANALISA SAHAM | Professional Equity Research",
    page_icon="📈",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
    <style>
      :root {
        --mas-navy: #0B1F36;
        --mas-navy-2: #123653;
        --mas-blue: #2878D0;
        --mas-cyan: #22B8CF;
        --mas-teal: #13A89E;
        --mas-green: #159B72;
        --mas-amber: #E5A52E;
        --mas-red: #E45B67;
        --mas-violet: #8068D9;
        --mas-ink: #172B43;
        --mas-muted: #657A91;
        --mas-line: #DCE6F1;
        --mas-panel: #FFFFFF;
        --mas-bg: #F2F6FC;
      }
      html, body, [class*="css"] { font-family: Inter, ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; }
      .stApp { background: radial-gradient(circle at 92% 0%, rgba(40,120,208,.08), transparent 28%), var(--mas-bg); color: var(--mas-ink); }
      [data-testid="stAppViewContainer"] { background: transparent; }
      [data-testid="stHeader"] { background: rgba(242,246,252,.88); backdrop-filter: blur(12px); }
      [data-testid="stToolbar"] { right: 1rem; }
      .block-container { padding-top: 1.15rem; padding-bottom: 2.4rem; max-width: 1740px; }
      .main h1, .main h2, .main h3 { color:#102D49; letter-spacing:-.025em; font-weight:820; }
      .main h2 { border-bottom:1px solid #E0E9F2; padding-bottom:.38rem; }
      .main p, .main label, .main [data-testid="stCaptionContainer"] { color:#526B83; }

      /* Premium research navigation */
      [data-testid="stSidebar"] { background: linear-gradient(165deg, #081A2D 0%, #102C49 52%, #154568 100%); border-right: 1px solid rgba(255,255,255,.08); }
      [data-testid="stSidebar"] > div:first-child { background: transparent; }
      [data-testid="stSidebar"] * { color: #EAF3FC !important; }
      [data-testid="stSidebar"] [data-testid="stRadio"] label { display:flex; align-items:center; padding: .58rem .68rem; margin: .13rem 0; border-radius: 10px; transition: background .18s ease, transform .18s ease; }
      [data-testid="stSidebar"] [data-testid="stRadio"] label:hover { background: rgba(255,255,255,.10); transform: translateX(2px); }
      [data-testid="stSidebar"] [data-testid="stRadio"] label:has(input:checked) { background: linear-gradient(100deg, rgba(40,120,208,.36), rgba(34,184,207,.16)); box-shadow: inset 3px 0 0 #42C6E4; }
      [data-testid="stSidebar"] hr { border-color: rgba(224,240,255,.16); margin: 1.1rem 0; }
      [data-testid="stSidebar"] [data-testid="stCaptionContainer"] { color:#B7CBDF !important; }
      .mas-brand { font-size: 1.02rem; font-weight: 850; letter-spacing: .045em; color:#FFFFFF; line-height:1.2; }
      .mas-brand-main { font-size:.86rem; letter-spacing:.028em; margin-top:.10rem; white-space:nowrap; }
      .mas-subbrand { font-size:.68rem; color:#BBD0E3; margin-top:.34rem; letter-spacing:.045em; }

      /* Page masthead */
      .mas-page-hero { position:relative; overflow:hidden; padding: 1.15rem 1.45rem 1.2rem; margin: .10rem 0 1.05rem; border-radius: 17px; background: linear-gradient(112deg, #0B2037 0%, #164B75 58%, #147C91 100%); box-shadow: 0 10px 26px rgba(14,53,85,.14); }
      .mas-page-hero:after { content:""; position:absolute; width:300px; height:300px; right:-95px; top:-190px; border-radius:50%; border:1px solid rgba(255,255,255,.15); box-shadow:0 0 0 32px rgba(255,255,255,.035), 0 0 0 68px rgba(255,255,255,.025); pointer-events:none; }
      .mas-eyebrow { position:relative; z-index:1; color:#7FE3ED; font-size:.67rem; text-transform:uppercase; letter-spacing:.16em; font-weight:850; margin-bottom:.34rem; }
      .mas-page-title { position:relative; z-index:1; color:#FFFFFF; font-size:1.78rem; font-weight:850; line-height:1.13; margin:0 0 .32rem 0; }
      .mas-page-subtitle { position:relative; z-index:1; color:#D4E6F5; font-size:.86rem; margin:0; max-width:1000px; }
      .mas-section { color:var(--mas-navy); font-size:1.02rem; font-weight:820; letter-spacing:-.015em; margin:.8rem 0 .62rem 0; padding-left:.68rem; border-left:4px solid var(--mas-cyan); }

      /* Analyst KPI cards */
      .mas-card { position:relative; overflow:hidden; background:linear-gradient(145deg,#FFFFFF 0%,#F9FBFF 100%); border:1px solid var(--mas-line); border-radius:14px; padding:14px 16px 13px 18px; min-height:106px; box-shadow:0 5px 15px rgba(18,48,78,.055); transition:transform .18s ease, box-shadow .18s ease; }
      .mas-card:hover { transform:translateY(-2px); box-shadow:0 10px 22px rgba(18,48,78,.10); }
      .mas-card:before { content:""; position:absolute; inset:0 auto 0 0; width:4px; background:var(--mas-card-accent,#2878D0); }
      .mas-card-label { color:var(--mas-muted); font-size:.72rem; font-weight:750; text-transform:uppercase; letter-spacing:.055em; }
      .mas-card-value { color:var(--mas-navy); font-size:1.62rem; line-height:1.18; font-weight:850; margin-top:.42rem; letter-spacing:-.035em; }
      .mas-card-foot { color:#8393A5; font-size:.70rem; margin-top:.28rem; }
      .mas-kpi-strip { display:flex; gap:.5rem; align-items:center; margin:.1rem 0 .9rem; color:#6A8095; font-size:.72rem; font-weight:700; letter-spacing:.035em; text-transform:uppercase; }
      .mas-kpi-strip:before { content:""; width:22px; height:3px; border-radius:9px; background:linear-gradient(90deg,#2878D0,#22B8CF); }
      .mas-tone-blue { --mas-card-accent:#2878D0; }
      .mas-tone-cyan { --mas-card-accent:#22B8CF; }
      .mas-tone-teal { --mas-card-accent:#13A89E; }
      .mas-tone-green { --mas-card-accent:#159B72; }
      .mas-tone-amber { --mas-card-accent:#E5A52E; }
      .mas-tone-violet { --mas-card-accent:#8068D9; }
      .mas-status { display:inline-block; border-radius:999px; padding:4px 10px; font-size:.72rem; font-weight:800; background:#E5F7EF; color:#08744E; }
      .mas-status-warn { background:#FFF3D9; color:#936000; }
      .mas-note { background:linear-gradient(110deg,#EAF5FF,#E9F8FA); color:#244F70; border:1px solid #D1E6F4; border-left:4px solid #22B8CF; border-radius:11px; padding:11px 14px; font-size:.81rem; }
      .mas-warning { background:linear-gradient(110deg,#FFF8E8,#FFF3E2); color:#78540A; border:1px solid #F2E1B8; border-left:4px solid #E5A52E; border-radius:11px; padding:11px 14px; font-size:.81rem; }

      /* Streamlit native metric cards used in screeners, portfolio, strategy lab */
      div[data-testid="stMetric"] { position:relative; overflow:hidden; background:linear-gradient(145deg,#FFFFFF 0%,#F8FBFF 100%); border:1px solid var(--mas-line); border-top:3px solid #2878D0; border-radius:14px; padding:12px 15px 13px; box-shadow:0 5px 15px rgba(18,48,78,.05); min-height:96px; }
      div[data-testid="stHorizontalBlock"] > div:nth-child(2) div[data-testid="stMetric"] { border-top-color:#13A89E; }
      div[data-testid="stHorizontalBlock"] > div:nth-child(3) div[data-testid="stMetric"] { border-top-color:#E5A52E; }
      div[data-testid="stHorizontalBlock"] > div:nth-child(4) div[data-testid="stMetric"] { border-top-color:#8068D9; }
      div[data-testid="stMetricLabel"] { color:#687D92; font-size:.73rem; font-weight:750; text-transform:uppercase; letter-spacing:.035em; }
      div[data-testid="stMetricValue"] { color:#102D49; font-weight:850; letter-spacing:-.035em; }
      div[data-testid="stMetricDelta"] { font-weight:750; }

      /* Tables, charts and controls */
      div[data-testid="stDataFrame"] { border:1px solid #D9E4EF; border-radius:12px; overflow:hidden; box-shadow:0 4px 13px rgba(18,48,78,.045); background:#FFFFFF; }
      div[data-testid="stPlotlyChart"] { background:#FFFFFF; border:1px solid #DCE6F1; border-radius:14px; padding:.28rem; box-shadow:0 4px 14px rgba(18,48,78,.045); }
      [data-testid="stTabs"] [role="tablist"] { gap:.4rem; border-bottom:1px solid #D9E4EF; }
      [data-testid="stTabs"] button[role="tab"] { border-radius:9px 9px 0 0; padding:.55rem .88rem; font-weight:700; color:#63788D; }
      [data-testid="stTabs"] button[role="tab'][aria-selected="true"] { color:#145B91; border-bottom:3px solid #22B8CF; background:rgba(34,184,207,.07); }
      [data-testid="stSelectbox"] [data-baseweb="select"] > div, [data-testid="stTextInput"] input, [data-testid="stNumberInput"] input { border-radius:10px; border-color:#D7E2EE; background:#FFFFFF; }
      [data-testid="stSlider"] [data-baseweb="slider"] { padding-top:.25rem; }
      [data-testid="stExpander"] { border:1px solid #D9E4EF; border-radius:12px; background:#FFFFFF; overflow:hidden; }
      [data-testid="stExpander"] summary { background:linear-gradient(90deg,#F5F9FD,#EDF6FA); font-weight:750; color:#173A59; }
      button[kind="primary"] { background:linear-gradient(105deg,#1766A4,#128B9A); border:1px solid #1766A4; color:#FFFFFF; border-radius:10px; font-weight:750; box-shadow:0 4px 10px rgba(23,102,164,.17); transition:transform .16s ease, box-shadow .16s ease; }
      button[kind="primary"]:hover { background:linear-gradient(105deg,#125486,#0E7180); border-color:#125486; transform:translateY(-1px); box-shadow:0 7px 15px rgba(23,102,164,.22); }
      button[kind="secondary"] { background:#FFFFFF; border:1px solid #D1DFEC; color:#214562; border-radius:10px; font-weight:650; transition:all .16s ease; }
      button[kind="secondary"]:hover { background:#EDF7FC; border-color:#57B8D0; color:#124A73; }
      [data-testid="stDownloadButton"] button { background:linear-gradient(105deg,#0E7A70,#159B72); border:0; color:#FFFFFF; border-radius:9px; font-weight:750; }
      [data-testid="stAlert"] { border-radius:11px; }
      a { color:#176DA8; font-weight:650; }
      hr { border-color:#DCE6F0; }

      /* Responsive spacing */
      @media (max-width: 900px) {
        .block-container { padding: .8rem .8rem 1.5rem; }
        .mas-page-hero { padding:1rem 1.05rem; border-radius:13px; }
        .mas-page-title { font-size:1.42rem; }
        .mas-page-subtitle { font-size:.8rem; }
        .mas-card { min-height:90px; padding:12px; }
        .mas-card-value { font-size:1.35rem; }
      }
      @media (max-width: 640px) {
        [data-testid="stSidebar"] { min-width: 245px; }
        .mas-page-title { font-size:1.25rem; }
        .mas-section { font-size:.95rem; }
        div[data-testid="stMetric"] { min-height:84px; padding:10px; }
      }
    </style>
    """,
    unsafe_allow_html=True,
)

# -----------------------------------------------------------------------------
# Database connection and safe query helpers
# -----------------------------------------------------------------------------
# Community Cloud injects secrets through st.secrets; a physical secrets.toml
# file is not present in the deployed container. Resolve env vars first, then
# Streamlit secrets, and normalize PostgreSQL URLs to the installed psycopg v3.
DB_URL = resolve_database_url(secrets=st.secrets)

if not DB_URL:
    st.error("DATABASE_URL belum diatur. Atur connection string PostgreSQL di environment atau .streamlit/secrets.toml.")
    st.code('DATABASE_URL = "postgresql+psycopg://USER:PASSWORD@HOST:5432/DBNAME"')
    st.stop()

@st.cache_resource
def engine_for(url: str):
    return create_engine(url, pool_pre_ping=True, pool_recycle=1800)

engine = engine_for(DB_URL)

DDL = [
    """CREATE TABLE IF NOT EXISTS stock_master_registry (
      symbol TEXT PRIMARY KEY, company_name TEXT, sector TEXT, source_ticker TEXT,
      registry_status TEXT NOT NULL DEFAULT 'ACTIVE', created_at TIMESTAMPTZ DEFAULT NOW(), updated_at TIMESTAMPTZ DEFAULT NOW())""",
    """CREATE TABLE IF NOT EXISTS stock_eod_history (
      symbol TEXT NOT NULL, trade_date DATE NOT NULL, open NUMERIC(20,6), high NUMERIC(20,6), low NUMERIC(20,6), close NUMERIC(20,6),
      adjusted_close NUMERIC(20,6), volume BIGINT, dividends NUMERIC(20,6), stock_splits NUMERIC(20,6),
      data_source TEXT NOT NULL DEFAULT 'YF_EOD', fetched_at TIMESTAMPTZ DEFAULT NOW(), PRIMARY KEY(symbol,trade_date))""",
    """CREATE TABLE IF NOT EXISTS stock_data_status (
      symbol TEXT PRIMARY KEY, last_attempt_at TIMESTAMPTZ, last_success_at TIMESTAMPTZ, latest_trade_date DATE,
      rows_stored BIGINT NOT NULL DEFAULT 0, status TEXT NOT NULL DEFAULT 'PENDING', message TEXT, updated_at TIMESTAMPTZ DEFAULT NOW())""",
    """CREATE TABLE IF NOT EXISTS data_collection_log (
      id BIGSERIAL PRIMARY KEY, run_id TEXT NOT NULL, symbol TEXT, started_at TIMESTAMPTZ DEFAULT NOW(), finished_at TIMESTAMPTZ,
      status TEXT NOT NULL, rows_received INTEGER DEFAULT 0, rows_upserted INTEGER DEFAULT 0, message TEXT)""",
    "ALTER TABLE stock_master_registry ADD COLUMN IF NOT EXISTS subsector TEXT",
    "ALTER TABLE stock_master_registry ADD COLUMN IF NOT EXISTS industry TEXT",
    "ALTER TABLE stock_master_registry ADD COLUMN IF NOT EXISTS board TEXT",
    "ALTER TABLE stock_master_registry ADD COLUMN IF NOT EXISTS listing_date DATE",
    "CREATE INDEX IF NOT EXISTS ix_stock_master_sector ON stock_master_registry(sector)",
    "CREATE INDEX IF NOT EXISTS ix_stock_eod_date ON stock_eod_history(trade_date)",
    "CREATE INDEX IF NOT EXISTS ix_stock_eod_symbol_date ON stock_eod_history(symbol,trade_date DESC)",
    """CREATE TABLE IF NOT EXISTS eod_scan_jobs (
      job_id TEXT PRIMARY KEY, status TEXT NOT NULL DEFAULT 'QUEUED',
      period TEXT NOT NULL DEFAULT '1mo', total_symbols INTEGER NOT NULL DEFAULT 0,
      completed_symbols INTEGER NOT NULL DEFAULT 0, success_count INTEGER NOT NULL DEFAULT 0,
      no_data_count INTEGER NOT NULL DEFAULT 0, error_count INTEGER NOT NULL DEFAULT 0,
      rows_received BIGINT NOT NULL DEFAULT 0, rows_upserted BIGINT NOT NULL DEFAULT 0,
      created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), started_at TIMESTAMPTZ,
      finished_at TIMESTAMPTZ, heartbeat_at TIMESTAMPTZ, message TEXT)""",
    """CREATE TABLE IF NOT EXISTS eod_scan_job_items (
      id BIGSERIAL PRIMARY KEY, job_id TEXT NOT NULL REFERENCES eod_scan_jobs(job_id) ON DELETE CASCADE,
      symbol TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'PENDING', attempts INTEGER NOT NULL DEFAULT 0,
      rows_received INTEGER NOT NULL DEFAULT 0, rows_upserted INTEGER NOT NULL DEFAULT 0,
      latest_trade_date DATE, message TEXT, started_at TIMESTAMPTZ, finished_at TIMESTAMPTZ,
      UNIQUE(job_id,symbol))""",
    "CREATE INDEX IF NOT EXISTS ix_eod_scan_jobs_status ON eod_scan_jobs(status,created_at)",
    "CREATE INDEX IF NOT EXISTS ix_eod_scan_items_job_status ON eod_scan_job_items(job_id,status,id)",
]
try:
    with engine.begin() as conn:
        for statement in DDL:
            conn.execute(text(statement))
except Exception as exc:
    st.error(f"Koneksi atau inisialisasi PostgreSQL gagal: {exc}")
    st.stop()

# Ensure technical snapshot columns exist before any workspace reads them.
# This is additive-only and preserves all existing PostgreSQL records.
try:
    ensure_phase2_tables(engine)
except Exception as exc:
    st.error(f"Inisialisasi indikator teknikal gagal: {exc}")
    st.stop()


def read_sql(query: str, params: dict[str, Any] | None = None) -> pd.DataFrame:
    with engine.connect() as conn:
        return pd.read_sql(text(query), conn, params=params or {})


def table_exists(table_name: str) -> bool:
    try:
        result = read_sql("SELECT to_regclass(:name) IS NOT NULL AS ok", {"name": f"public.{table_name}"})
        return bool(result.iloc[0]["ok"])
    except Exception:
        return False


def safe_read(query: str, params: dict[str, Any] | None = None) -> pd.DataFrame:
    try:
        return read_sql(query, params)
    except Exception:
        return pd.DataFrame()


def fmt_int(value: Any) -> str:
    try:
        return f"{int(value):,}"
    except (TypeError, ValueError):
        return "—"


def fmt_idr(value: Any) -> str:
    try:
        return "Rp " + f"{float(value):,.0f}"
    except (TypeError, ValueError):
        return "—"


def fmt_pct(value: Any, digits: int = 2) -> str:
    try:
        return f"{float(value):,.{digits}f}%"
    except (TypeError, ValueError):
        return "—"


def fmt_num(value: Any, digits: int = 1) -> str:
    try:
        return f"{float(value):,.{digits}f}"
    except (TypeError, ValueError):
        return "—"


def page_header(section: str, title: str, subtitle: str) -> None:
    st.markdown(
        f'<div class="mas-page-hero"><div class="mas-eyebrow">{section}</div>'
        f'<div class="mas-page-title">{title}</div><div class="mas-page-subtitle">{subtitle}</div></div>',
        unsafe_allow_html=True,
    )


def metric_card(label: str, value: str, foot: str = "", tone: str = "blue") -> None:
    allowed_tones = {"blue", "cyan", "teal", "green", "amber", "violet"}
    tone = tone if tone in allowed_tones else "blue"
    st.markdown(
        f'<div class="mas-card mas-tone-{tone}"><div class="mas-card-label">{label}</div>'
        f'<div class="mas-card-value">{value}</div><div class="mas-card-foot">{foot}</div></div>',
        unsafe_allow_html=True,
    )


def normalize_registry(df: pd.DataFrame) -> pd.DataFrame:
    cols = {str(c).strip().lower(): c for c in df.columns}
    symbol_col = next((cols[k] for k in ("symbol", "ticker", "code", "stock_code") if k in cols), None)
    if symbol_col is None:
        raise ValueError("Kolom wajib: symbol, ticker, atau code.")
    out = pd.DataFrame()
    out["symbol"] = df[symbol_col].astype(str).str.strip().str.upper().str.replace(".JK", "", regex=False)
    out = out[out.symbol.ne("") & out.symbol.ne("NAN")].copy()
    out["company_name"] = df[cols["company_name"]].astype(str).replace({"nan": None, "None": None}) if "company_name" in cols else (df[cols["name"]].astype(str).replace({"nan": None, "None": None}) if "name" in cols else None)
    for name in ("sector", "subsector", "industry", "board"):
        out[name] = df[cols[name]].astype(str).replace({"nan": None, "None": None}) if name in cols else None
    if "listing_date" in cols:
        out["listing_date"] = pd.to_datetime(df[cols["listing_date"]], errors="coerce").dt.date
    else:
        out["listing_date"] = None
    out["source_ticker"] = out.symbol + ".JK"
    out["registry_status"] = "ACTIVE"
    return out.drop_duplicates("symbol")


def save_registry(df: pd.DataFrame) -> int:
    rows = df.where(pd.notna(df), None).to_dict("records")
    query = text("""INSERT INTO stock_master_registry
      (symbol,company_name,sector,subsector,industry,board,listing_date,source_ticker,registry_status)
      VALUES(:symbol,:company_name,:sector,:subsector,:industry,:board,:listing_date,:source_ticker,:registry_status)
      ON CONFLICT(symbol) DO UPDATE SET
      company_name=COALESCE(EXCLUDED.company_name,stock_master_registry.company_name),
      sector=COALESCE(EXCLUDED.sector,stock_master_registry.sector),
      subsector=COALESCE(EXCLUDED.subsector,stock_master_registry.subsector),
      industry=COALESCE(EXCLUDED.industry,stock_master_registry.industry),
      board=COALESCE(EXCLUDED.board,stock_master_registry.board),
      listing_date=COALESCE(EXCLUDED.listing_date,stock_master_registry.listing_date),
      source_ticker=EXCLUDED.source_ticker, updated_at=NOW()""")
    with engine.begin() as conn:
        conn.execute(query, rows)
    return len(rows)



def normalize_history(raw: pd.DataFrame, symbol: str) -> pd.DataFrame:
    if raw is None or raw.empty:
        return pd.DataFrame()
    frame = raw.copy()
    if isinstance(frame.columns, pd.MultiIndex):
        frame.columns = frame.columns.get_level_values(0)
    frame.columns = [str(c).strip().lower().replace(" ", "_") for c in frame.columns]
    frame = frame.rename(columns={"adj_close": "adjusted_close"})
    frame["trade_date"] = pd.to_datetime(frame.index, errors="coerce").date
    frame["symbol"] = symbol
    for col in ("adjusted_close", "dividends", "stock_splits", "volume"):
        if col not in frame:
            frame[col] = None if col == "adjusted_close" else 0
    for col in ("open", "high", "low", "close", "adjusted_close", "volume", "dividends", "stock_splits"):
        if col not in frame:
            frame[col] = None
        frame[col] = pd.to_numeric(frame[col], errors="coerce")
    frame = frame[["symbol", "trade_date", "open", "high", "low", "close", "adjusted_close", "volume", "dividends", "stock_splits"]]
    frame = frame.dropna(subset=["trade_date", "open", "high", "low", "close"])
    frame = frame[(frame.close > 0) & (frame.high >= frame.low)].drop_duplicates(["symbol", "trade_date"])
    return frame


def save_bars(df: pd.DataFrame, source: str) -> int:
    if df.empty:
        return 0
    rows = df.where(pd.notna(df), None).to_dict("records")
    for row in rows:
        row["data_source"] = source
    query = text("""INSERT INTO stock_eod_history(symbol,trade_date,open,high,low,close,adjusted_close,volume,dividends,stock_splits,data_source)
      VALUES(:symbol,:trade_date,:open,:high,:low,:close,:adjusted_close,:volume,:dividends,:stock_splits,:data_source)
      ON CONFLICT(symbol,trade_date) DO UPDATE SET open=EXCLUDED.open,high=EXCLUDED.high,low=EXCLUDED.low,close=EXCLUDED.close,
      adjusted_close=EXCLUDED.adjusted_close,volume=EXCLUDED.volume,dividends=EXCLUDED.dividends,stock_splits=EXCLUDED.stock_splits,
      data_source=EXCLUDED.data_source,fetched_at=NOW()""")
    with engine.begin() as conn:
        conn.execute(query, rows)
    return len(rows)


def status_update(symbol: str, status: str, message: str, n: int = 0, latest=None) -> None:
    query = text("""INSERT INTO stock_data_status(symbol,last_attempt_at,last_success_at,latest_trade_date,rows_stored,status,message,updated_at)
      VALUES(:s,NOW(),CASE WHEN :ok THEN NOW() ELSE NULL END,:d,:n,:st,:m,NOW())
      ON CONFLICT(symbol) DO UPDATE SET last_attempt_at=NOW(),
      last_success_at=CASE WHEN :ok THEN NOW() ELSE stock_data_status.last_success_at END,
      latest_trade_date=COALESCE(EXCLUDED.latest_trade_date,stock_data_status.latest_trade_date),
      rows_stored=CASE WHEN :ok THEN EXCLUDED.rows_stored ELSE stock_data_status.rows_stored END,status=EXCLUDED.status,message=EXCLUDED.message,updated_at=NOW()""")
    with engine.begin() as conn:
        conn.execute(query, {"s": symbol, "ok": status == "SUCCESS", "d": latest, "n": n, "st": status, "m": str(message)[:1000]})

# -----------------------------------------------------------------------------
# Data access for analyst-facing screens
# -----------------------------------------------------------------------------
def get_market_data_summary() -> dict[str, Any]:
    core = read_sql("""SELECT
      (SELECT COUNT(*) FROM stock_master_registry) AS universe,
      (SELECT COUNT(*) FROM stock_eod_history) AS bars,
      (SELECT COUNT(DISTINCT symbol) FROM stock_eod_history) AS symbols,
      (SELECT MAX(trade_date) FROM stock_eod_history) AS latest_eod""").iloc[0].to_dict()
    snapshot_exists = table_exists("stock_technical_snapshot")
    if snapshot_exists:
        snap = read_sql("""SELECT MAX(trade_date) AS snapshot_date,
          COUNT(*) FILTER (WHERE trade_date=(SELECT MAX(trade_date) FROM stock_technical_snapshot)) AS snapshot_rows,
          COUNT(*) FILTER (WHERE trade_date=(SELECT MAX(trade_date) FROM stock_technical_snapshot) AND daily_signal<>'—') AS daily_active,
          COUNT(*) FILTER (WHERE trade_date=(SELECT MAX(trade_date) FROM stock_technical_snapshot) AND swing_signal<>'—') AS swing_active,
          COUNT(*) FILTER (WHERE trade_date=(SELECT MAX(trade_date) FROM stock_technical_snapshot) AND candidate_label='STRONG CANDIDATE') AS strong_candidates
          FROM stock_technical_snapshot""").iloc[0].to_dict()
        core.update(snap)
    else:
        core.update({"snapshot_date": None, "snapshot_rows": 0, "daily_active": 0, "swing_active": 0, "strong_candidates": 0})
    return core


def latest_snapshot() -> tuple[Any, pd.DataFrame]:
    if not table_exists("stock_technical_snapshot"):
        return None, pd.DataFrame()
    latest_df = read_sql("SELECT MAX(trade_date) AS d FROM stock_technical_snapshot")
    asof = latest_df.iloc[0]["d"] if not latest_df.empty else None
    if asof is None or pd.isna(asof):
        return None, pd.DataFrame()
    frame = read_sql("SELECT * FROM stock_technical_snapshot WHERE trade_date=:d", {"d": asof})
    # Dynamic Top 150 is a priority universe, not a deletion filter. Keep all
    # snapshot rows and explicitly tag members versus outside opportunities.
    universe = safe_read(
        "SELECT symbol,liquidity_rank FROM stock_dynamic_universe WHERE as_of_date=:d",
        {"d": asof},
    )
    if not universe.empty:
        frame = frame.merge(universe, on="symbol", how="left")
    else:
        frame["liquidity_rank"] = pd.NA
    frame["in_dynamic_top150"] = pd.to_numeric(frame["liquidity_rank"], errors="coerce").notna()
    frame["universe_group"] = frame["in_dynamic_top150"].map(
        {True: "IN TOP 150", False: "OUTSIDE TOP 150"}
    )
    metadata = safe_read("SELECT symbol,company_name,sector,subsector,industry,board FROM stock_master_registry")
    if not metadata.empty:
        frame = frame.merge(metadata, on="symbol", how="left")
    return asof, frame


def dataframe_download(df: pd.DataFrame, filename: str, label: str) -> None:
    st.download_button(label, df.to_csv(index=False).encode("utf-8-sig"), filename, "text/csv")

# -----------------------------------------------------------------------------
# Professional dashboard pages
# -----------------------------------------------------------------------------
def render_executive_dashboard() -> None:
    page_header("EXECUTIVE OVERVIEW", "Market & Research Dashboard", "Ringkasan kondisi data, universe, kandidat teknikal, dan aktivitas analisis berbasis EOD.")
    metrics = get_market_data_summary()
    asof = metrics.get("snapshot_date") or metrics.get("latest_eod") or "—"
    cols = st.columns(6)
    cards = [
        ("Master Universe", fmt_int(metrics.get("universe")), "Seluruh registry saham"),
        ("OHLCV Records", fmt_int(metrics.get("bars")), f"{fmt_int(metrics.get('symbols'))} simbol memiliki data"),
        ("Latest EOD", str(metrics.get("latest_eod") or "—"), "Tanggal pasar terakhir di database"),
        ("Snapshot Date", str(asof), "Tanggal analisis teknikal terakhir"),
        ("Daily Setups", fmt_int(metrics.get("daily_active")), "Kandidat setup harian"),
        ("Weekly Setups", fmt_int(metrics.get("swing_active")), "Kandidat setup swing"),
    ]
    tones = ["blue", "cyan", "teal", "violet", "green", "amber"]
    for col, item, tone in zip(cols, cards, tones):
        with col:
            metric_card(*item, tone=tone)
    st.write("")
    left, right = st.columns([1.55, 1])
    asof, snap = latest_snapshot()
    with left:
        st.markdown('<div class="mas-section">Top 10 Technical Candidates</div>', unsafe_allow_html=True)
        if not snap.empty:
            top = snap.sort_values(
                ["in_dynamic_top150", "technical_score", "avg_value20"],
                ascending=[False, False, False], na_position="last",
            ).head(10)
            keep = [c for c in ["liquidity_rank", "symbol", "close", "technical_score", "candidate_label", "trend", "daily_signal", "swing_signal", "universe_group"] if c in top.columns]
            st.dataframe(top[keep], use_container_width=True, hide_index=True)
        else:
            st.info("Snapshot teknikal belum tersedia. Jalankan analisis di Strategy Lab terlebih dahulu.")
    with right:
        st.markdown('<div class="mas-section">Candidate Distribution</div>', unsafe_allow_html=True)
        if not snap.empty and "candidate_label" in snap:
            dist = snap["candidate_label"].fillna("DATA INSUFFICIENT").value_counts().rename_axis("category").reset_index(name="count")
            try:
                import plotly.express as px
                fig = px.pie(dist, names="category", values="count", hole=.58, color_discrete_sequence=["#2364AA", "#0F8B8D", "#E2A43A", "#9AAAB8", "#C44747"])
                fig.update_layout(height=285, margin=dict(l=8,r=8,t=10,b=8), legend_title_text="", font=dict(color="#31495C"))
                st.plotly_chart(fig, use_container_width=True)
                st.caption(f"Strong Candidate: {fmt_int(metrics.get('strong_candidates'))} · Total snapshot: {fmt_int(metrics.get('snapshot_rows'))}")
            except Exception:
                st.dataframe(dist, use_container_width=True, hide_index=True)
            if "trend" in snap:
                regime = snap["trend"].fillna("UNKNOWN").value_counts().rename_axis("regime").reset_index(name="stocks")
                try:
                    trend_fig = px.bar(regime, x="regime", y="stocks", color="regime", color_discrete_sequence=["#2364AA", "#0F8B8D", "#D69B32", "#9AAAB8"])
                    trend_fig.update_layout(height=190, showlegend=False, margin=dict(l=8,r=8,t=2,b=8), xaxis_title="", yaxis_title="Saham")
                    st.plotly_chart(trend_fig, use_container_width=True)
                except Exception:
                    st.dataframe(regime, use_container_width=True, hide_index=True)
        else:
            st.info("Distribusi kandidat akan tampil setelah snapshot tersedia.")
    st.markdown('<div class="mas-section">Setup Monitor</div>', unsafe_allow_html=True)
    if not snap.empty:
        daily = snap[snap.get("daily_signal", pd.Series(index=snap.index, dtype=object)).astype(str).ne("—")].copy()
        weekly = snap[snap.get("swing_signal", pd.Series(index=snap.index, dtype=object)).astype(str).ne("—")].copy()
        tab1, tab2 = st.tabs([f"Daily Trading ({len(daily)})", f"Weekly Swing ({len(weekly)})"])
        for tab, frame, signal in [(tab1,daily,"daily_signal"),(tab2,weekly,"swing_signal")]:
            with tab:
                if frame.empty:
                    st.info("Belum ada setup pada snapshot terakhir.")
                else:
                    cols_show = [c for c in ["liquidity_rank","symbol","close","technical_score","candidate_label","trend",signal,"daily_entry","daily_stop_loss","daily_tp1","daily_tp2","swing_entry","swing_stop_loss","swing_tp1","swing_tp2","universe_group"] if c in frame.columns]
                    st.dataframe(frame.sort_values("technical_score", ascending=False, na_position="last")[cols_show].head(15), use_container_width=True, hide_index=True)
    else:
        st.info("Monitor setup menunggu snapshot teknikal.")
    st.markdown('<div class="mas-note">Data yang tampil adalah data EOD yang tersimpan di PostgreSQL. Tanggal snapshot dan tanggal EOD ditampilkan secara eksplisit; halaman ini tidak mengklaim harga real-time atau data resmi BEI.</div>', unsafe_allow_html=True)


def render_screener(mode: str) -> None:
    title = "Daily Trading Screener" if mode == "DAILY" else "Weekly Swing Screener"
    subtitle = "Peringkat setup harian dengan filter momentum, likuiditas, breakout, dan kualitas data." if mode == "DAILY" else "Peringkat setup swing dengan filter tren menengah, momentum, likuiditas, dan kualitas data."
    page_header("IDEA GENERATION", title, subtitle)
    asof, snap = latest_snapshot()
    if snap.empty:
        st.warning("Snapshot teknikal belum tersedia. Jalankan pembaruan analisis terlebih dahulu.")
        return

    signal_col = "daily_signal" if mode == "DAILY" else "swing_signal"
    entry_col, stop_col, tp_col, tp2_col = (
        ("daily_entry", "daily_stop_loss", "daily_tp1", "daily_tp2")
        if mode == "DAILY" else
        ("swing_entry", "swing_stop_loss", "swing_tp1", "swing_tp2")
    )
    frame = snap[snap[signal_col].fillna("—").astype(str).ne("—")].copy()
    if not frame.empty:
        frame = frame.sort_values(["technical_score", "avg_value20"], ascending=[False, False], na_position="last")

    st.caption(
        f"Snapshot EOD: {asof} · {len(frame):,} setup aktif · "
        "Dynamic Top 150 diprioritaskan; peluang di luar Top 150 tetap ditampilkan terpisah."
    )
    c1, c2, c3, c4 = st.columns(4)
    top150_count = int(frame.get("in_dynamic_top150", pd.Series(False, index=frame.index)).fillna(False).sum())
    candidate_count = int(frame.get("candidate_label", pd.Series(index=frame.index, dtype=object)).isin(["BUY CANDIDATE", "STRONG CANDIDATE"]).sum())
    screener_metrics = [
        ("Setup Aktif", fmt_int(len(frame)), "Kandidat pada snapshot terakhir", "blue"),
        ("Setup Dynamic Top 150", fmt_int(top150_count), "Universe prioritas likuiditas", "cyan"),
        ("Buy / Strong Candidate", fmt_int(candidate_count), "Label kandidat dari engine teknikal", "amber"),
        ("Data Quality OK", fmt_int((frame.get("data_quality", pd.Series(dtype=str)) == "OK").sum()), "Lolos pemeriksaan data", "teal"),
    ]
    for col, item in zip((c1, c2, c3, c4), screener_metrics):
        with col:
            metric_card(item[0], item[1], item[2], item[3])

    # Sector Explorer: classification is sourced only from the registry.
    sector_key = f"{mode}_sector"
    sector_counts, unclassified_count = sector_breakdown(frame, "sector")
    sector_options = ["All"] + list(sector_counts.keys())
    if unclassified_count:
        sector_options.append("Belum diklasifikasikan")
    if st.session_state.get(sector_key) not in sector_options:
        st.session_state[sector_key] = "All"

    st.markdown('<div class="mas-section">Sector Explorer · pilih sektor untuk melihat saham terkait</div>', unsafe_allow_html=True)
    sector_cards = [("All", len(frame))]
    sector_cards.extend((str(name), int(count)) for name, count in sector_counts.items())
    if unclassified_count:
        sector_cards.append(("Belum diklasifikasikan", unclassified_count))
    if len(sector_cards) == 1 and unclassified_count == 0:
        st.info("Belum ada klasifikasi sektor pada Master Universe. Impor mapping IDX-IC melalui Data Center → Master Universe.")
    for row_start in range(0, len(sector_cards), 4):
        card_row = sector_cards[row_start:row_start + 4]
        card_cols = st.columns(4)
        for offset, (sector_name, sector_count) in enumerate(card_row):
            with card_cols[offset]:
                selected_card = st.session_state.get(sector_key, "All") == sector_name
                card_label = f"{sector_name} · {sector_count:,} saham"
                if st.button(card_label, key=f"{mode}_sector_card_{row_start + offset}",
                             type="primary" if selected_card else "secondary", use_container_width=True):
                    st.session_state[sector_key] = sector_name
                    st.rerun()

    f1, f2, f3, f4 = st.columns([1, 1, 1, 1])
    with f1:
        category_options = ["All"] + sorted(frame.candidate_label.dropna().astype(str).unique().tolist()) if "candidate_label" in frame else ["All"]
        category = st.selectbox("Candidate Rating", category_options, key=f"{mode}_rating")
    with f2:
        trend_options = ["All"] + sorted(frame.trend.dropna().astype(str).unique().tolist() if "trend" in frame else [])
        trend = st.selectbox("Trend Regime", trend_options, key=f"{mode}_trend")
    with f3:
        sector = st.selectbox("Sector", sector_options, key=sector_key)
    with f4:
        min_score = st.slider("Minimum Technical Score", 0, 100, 60, key=f"{mode}_min_score")
    search_col, liquidity_col, row_col = st.columns([1.5, 1, 1])
    with search_col:
        query = st.text_input("Cari kode / nama emiten", key=f"{mode}_search", placeholder="Contoh: BBCA atau Bank Central Asia")
    with liquidity_col:
        min_avg_value = st.number_input("Min. nilai transaksi rata-rata (Rp)", min_value=0, value=0, step=100_000_000, key=f"{mode}_min_liq")
    with row_col:
        max_rows = st.selectbox("Baris ditampilkan", [10, 25, 50, 100, "Semua"], index=2, key=f"{mode}_rows")

    if category != "All" and "candidate_label" in frame:
        frame = frame[frame.candidate_label == category]
    if trend != "All" and "trend" in frame:
        frame = frame[frame.trend == trend]
    frame = filter_sector_frame(frame, sector, "sector")
    if "technical_score" in frame:
        frame = frame[pd.to_numeric(frame.technical_score, errors="coerce").fillna(-1) >= min_score]
    if "avg_value20" in frame:
        frame = frame[pd.to_numeric(frame.avg_value20, errors="coerce").fillna(0) >= min_avg_value]
    if query.strip():
        q = query.strip().upper()
        mask = frame.symbol.astype(str).str.upper().str.contains(q, na=False)
        if "company_name" in frame:
            mask = mask | frame.company_name.astype(str).str.upper().str.contains(q, na=False)
        frame = frame[mask]

    # Compute strategy-specific R multiple from the actual stored entry/SL/TP1.
    entry = pd.to_numeric(frame.get(entry_col), errors="coerce")
    stop = pd.to_numeric(frame.get(stop_col), errors="coerce")
    target = pd.to_numeric(frame.get(tp_col), errors="coerce")
    risk = entry - stop
    reward = target - entry
    frame["risk_reward"] = (reward / risk.where(risk > 0)).replace([float("inf"), -float("inf")], pd.NA)
    actionable_labels = ["BUY CANDIDATE", "STRONG CANDIDATE"]
    top150_flag = frame.get("in_dynamic_top150", pd.Series(False, index=frame.index)).fillna(False).astype(bool)
    valid_plan = entry.gt(0) & stop.gt(0) & stop.lt(entry) & target.gt(entry)
    gate_pass = (
        top150_flag
        & frame.get("data_quality", pd.Series("", index=frame.index)).eq("OK")
        & frame.get("candidate_label", pd.Series("", index=frame.index)).isin(actionable_labels)
        & frame.get(signal_col, pd.Series("", index=frame.index)).isin(actionable_labels)
        & pd.to_numeric(frame["technical_score"], errors="coerce").ge(65)
        & frame["risk_reward"].ge(2.0)
        & valid_plan
    ).fillna(False)
    frame["risk_gate_status"] = gate_pass.map({True: "PASS", False: "NOT ACTIONABLE"})

    # Keep the three views distinct: actionable Top 3, Top 10 priority, and
    # secondary opportunities beyond the liquidity-selected Top 150.
    in_universe = frame[top150_flag].copy()
    outside_universe = frame[~top150_flag].copy()
    top3 = frame[gate_pass].sort_values(
        ["technical_score", "avg_value20"], ascending=[False, False], na_position="last"
    ).head(3)
    top10 = in_universe.sort_values(
        ["technical_score", "avg_value20"], ascending=[False, False], na_position="last"
    ).head(10)
    outside_top = outside_universe.sort_values(
        ["technical_score", "avg_value20"], ascending=[False, False], na_position="last"
    ).head(10)

    st.markdown('<div class="mas-section">Priority Selection · Top 3 / Top 10 / Outside Top 150</div>', unsafe_allow_html=True)
    tab_top3, tab_top10, tab_outside = st.tabs([
        f"Top 3 Actionable ({len(top3)})",
        f"Top 10 Dynamic Top 150 ({len(top10)})",
        f"Outside Top 150 ({len(outside_universe)})",
    ])
    priority_cols = [c for c in ["liquidity_rank", "symbol", "close", "technical_score", "candidate_label", "trend", signal_col, "risk_reward", "risk_gate_status", entry_col, stop_col, tp_col, tp2_col] if c in frame.columns]
    with tab_top3:
        st.caption("Risk Gate: Data Quality OK, label BUY/STRONG, skor minimal 65, berada dalam Dynamic Top 150, dan Risk/Reward TP1 minimal 1:2.")
        if top3.empty:
            st.info("Belum ada kandidat yang memenuhi seluruh Risk Gate. Sistem tidak memaksakan rekomendasi.")
        else:
            st.dataframe(top3[priority_cols], use_container_width=True, hide_index=True)
    with tab_top10:
        if top10.empty:
            st.info("Belum ada setup aktif dari Dynamic Top 150 pada filter saat ini.")
        else:
            st.dataframe(top10[priority_cols], use_container_width=True, hide_index=True)
    with tab_outside:
        st.caption("Peluang di luar Top 150 tetap ditampilkan sebagai watchlist sekunder; tidak diprioritaskan untuk Top 3.")
        if outside_top.empty:
            st.info("Tidak ada peluang di luar Top 150 yang memenuhi filter saat ini.")
        else:
            st.dataframe(outside_top[priority_cols], use_container_width=True, hide_index=True)

    st.markdown('<div class="mas-section">Top 6 Priority Watchlist · Dynamic Top 150</div>', unsafe_allow_html=True)
    if not top10.empty:
        st.dataframe(top10.head(6)[priority_cols], use_container_width=True, hide_index=True)
    else:
        st.info("Belum ada kandidat Top 150 yang memenuhi filter.")

    st.markdown('<div class="mas-section">Ranked Candidate List & Trading Plan</div>', unsafe_allow_html=True)
    display_cols = [
        "universe_group", "liquidity_rank", "symbol", "company_name", "sector", "close",
        "technical_score", "candidate_label", "trend", signal_col, "rsi14", "macd", "macd_signal",
        "volume_ratio", "avg_value20", "breakout_reference", "support1", "support2",
        "resistance1", "resistance2", "ma20", "ma50", "ma200", "breakout_score", "atr14",
        entry_col, stop_col, tp_col, tp2_col, "risk_reward", "risk_gate_status", "data_quality",
    ]
    display_cols = [c for c in display_cols if c in frame.columns]
    display = frame[display_cols].copy()
    export_display = display.copy()
    if max_rows != "Semua":
        display = display.head(int(max_rows))
    st.dataframe(display, use_container_width=True, hide_index=True)
    dataframe_download(export_display, f"{mode.lower()}_screener_v3_8.csv", "Unduh hasil screener CSV")
    st.markdown(
        '<div class="mas-warning">Risk Gate adalah filter penelitian, bukan jaminan hasil. Entry menggunakan harga referensi Close EOD; eksekusi aktual dapat berbeda karena gap, likuiditas, biaya, dan slippage. TP1/TP2 berbasis ATR dan perlu validasi backtest sebelum digunakan sebagai keputusan transaksi.</div>',
        unsafe_allow_html=True,
    )



def render_stock_research() -> None:
    page_header("EQUITY RESEARCH", "Single Stock Research", "Analisis satu emiten dengan chart TradingView, indikator teknikal, dan trading plan internal ANAK HASIAN MASTER ANALISA SAHAM.")
    asof, snap = latest_snapshot()
    if snap.empty:
        st.warning("Snapshot teknikal belum tersedia. Jalankan analisis terlebih dahulu.")
        return
    symbols = sorted(snap.symbol.dropna().astype(str).unique().tolist())
    preferred = "BBCA" if "BBCA" in symbols else (symbols[0] if symbols else None)
    symbol = st.selectbox("Pilih saham", symbols, index=symbols.index(preferred) if preferred in symbols else 0)
    period_options = ["1 Bulan", "3 Bulan", "6 Bulan", "1 Tahun", "2 Tahun / Maksimum"]
    period_label = st.selectbox("Periode grafik", period_options, index=3, key="single_stock_tv_period")
    tv_range = {"1 Bulan": "1M", "3 Bulan": "3M", "6 Bulan": "6M", "1 Tahun": "12M", "2 Tahun / Maksimum": "24M"}[period_label]
    period_days = {"1 Bulan": 23, "3 Bulan": 66, "6 Bulan": 132, "1 Tahun": 260, "2 Tahun / Maksimum": 520}[period_label]
    row = snap[snap.symbol == symbol].iloc[0]
    sector_label = row.get("sector") or "sektor belum diklasifikasikan"
    st.caption(f"{symbol} · Snapshot analisis internal {asof} · {sector_label} · Chart eksternal: TradingView IDX:{symbol}")

    k1,k2,k3,k4,k5,k6 = st.columns(6)
    for col, label, value in [
        (k1,"Close · PostgreSQL",fmt_idr(row.get("close"))),(k2,"Technical Score",f"{fmt_num(row.get('technical_score'),1)} / 100"),
        (k3,"Trend",str(row.get("trend","—"))),(k4,"RSI 14 · Internal",fmt_num(row.get("rsi14"),1)),
        (k5,"Daily Setup",str(row.get("daily_signal","—"))),(k6,"Swing Setup",str(row.get("swing_signal","—"))),
    ]:
        col.metric(label,value)

    st.markdown('<div class="mas-section">TradingView Advanced Chart · Price, Bollinger Bands & Volume</div>', unsafe_allow_html=True)
    try:
        tv_symbol = normalize_idx_symbol(symbol)
        components.html(build_tradingview_embed_html(tv_symbol, tv_range), height=810, scrolling=False)
        st.markdown(
            f'<div class="mas-note">Chart menggunakan data pasar dari TradingView untuk <b>IDX:{tv_symbol}</b>. Bollinger Bands, Volume, RSI, dan MACD dihitung oleh chart TradingView. Data ini dapat berbeda waktu, cakupan, atau nilai dari snapshot internal PostgreSQL.</div>',
            unsafe_allow_html=True,
        )
        st.markdown(f"[Buka chart penuh IDX:{tv_symbol} di TradingView](https://www.tradingview.com/symbols/IDX-{tv_symbol}/)")
    except Exception as exc:
        st.warning(f"Chart TradingView tidak dapat dibangun untuk {symbol}: {exc}")
        st.markdown(f"[Coba buka IDX:{symbol} langsung di TradingView](https://www.tradingview.com/symbols/IDX-{symbol}/)")

    history = safe_read("""SELECT trade_date,open,high,low,close,volume,adjusted_close,data_source
      FROM stock_eod_history WHERE symbol=:s ORDER BY trade_date DESC LIMIT 520""", {"s":symbol})
    if history.empty:
        st.info("Belum ada OHLCV PostgreSQL untuk saham ini.")
        return
    history = history.sort_values("trade_date").tail(period_days)
    history_indicator_columns = "trade_date,ma20,ma50,ma200,bb_upper,bb_middle,bb_lower,rsi14,macd,macd_signal,atr14,volume_ratio,technical_score"
    snapshot_indicator_columns = history_indicator_columns + ",support1,support2,resistance1,resistance2"
    history_indicators = pd.DataFrame()
    snapshot_indicators = pd.DataFrame()
    if table_exists("stock_technical_history"):
        history_indicators = safe_read(
            f"SELECT {history_indicator_columns} FROM stock_technical_history WHERE symbol=:s ORDER BY trade_date DESC LIMIT 520",
            {"s": symbol},
        )
    # Snapshot supplements history because it carries current support/resistance
    # levels and may be fresher than the historical feature backfill.
    snapshot_indicators = safe_read(
        f"SELECT {snapshot_indicator_columns} FROM stock_technical_snapshot WHERE symbol=:s ORDER BY trade_date DESC LIMIT 520",
        {"s": symbol},
    )
    if not history_indicators.empty or not snapshot_indicators.empty:
        indicators = pd.concat([history_indicators, snapshot_indicators], ignore_index=True, sort=False)
        indicators = indicators.sort_values("trade_date").drop_duplicates("trade_date", keep="last")
        indicators = indicators.tail(period_days)
    else:
        indicators = pd.DataFrame()

    latest_ind = indicators.iloc[-1] if not indicators.empty else row
    st.markdown('<div class="mas-section">Moving Averages · Support & Resistance</div>', unsafe_allow_html=True)
    ma_cols = st.columns(3)
    for col, label, key in zip(ma_cols, ["MA20", "MA50", "MA200"], ["ma20", "ma50", "ma200"]):
        col.metric(label, fmt_idr(latest_ind.get(key)))
    sr_cols = st.columns(4)
    for col, label, key in zip(sr_cols, ["Support 1", "Support 2", "Resistance 1", "Resistance 2"], ["support1", "support2", "resistance1", "resistance2"]):
        col.metric(label, fmt_idr(latest_ind.get(key)))
    st.caption("MA dihitung dari Close EOD internal. Support/Resistance memakai pivot swing terkonfirmasi; bila tidak cukup, sistem memakai ekstrem historis 20/60/120 sesi. ATR ±1x/2x hanya menjadi referensi volatilitas terakhir, bukan pivot terkonfirmasi.")

    with st.expander("Lihat chart dan indikator internal PostgreSQL", expanded=False):
        st.caption("Panel ini mempertahankan visualisasi berdasarkan OHLCV dan indikator yang disimpan di database ANAK HASIAN MASTER ANALISA SAHAM. Gunakan panel TradingView di atas untuk chart eksternal.")
        try:
            import plotly.graph_objects as go
            from plotly.subplots import make_subplots
            chart = history.copy()
            chart["trade_date"] = pd.to_datetime(chart.trade_date)
            fig = make_subplots(rows=2, cols=1, shared_xaxes=True, vertical_spacing=.04, row_heights=[.73,.27])
            fig.add_trace(go.Candlestick(x=chart.trade_date, open=chart.open, high=chart.high, low=chart.low, close=chart.close, name="OHLC PostgreSQL"), row=1,col=1)
            if not indicators.empty and "trade_date" in indicators:
                ind = indicators.copy(); ind["trade_date"] = pd.to_datetime(ind.trade_date)
                for col, color, label in [("ma20","#0F8B8D","MA20"),("ma50","#D69B32","MA50"),("ma200","#7B61A8","MA200"),("bb_upper","#9AAAB8","BB Upper"),("bb_middle","#B9C5CF","BB Middle"),("bb_lower","#9AAAB8","BB Lower")]:
                    if col in ind and ind[col].notna().any():
                        fig.add_trace(go.Scatter(x=ind.trade_date,y=ind[col],mode="lines",name=label,line=dict(width=1.2,color=color)),row=1,col=1)
            if not indicators.empty:
                latest_levels = indicators.iloc[-1]
                for key, label, color in [("support1","Support 1","#159B72"),("support2","Support 2","#70B99A"),("resistance1","Resistance 1","#E45B67"),("resistance2","Resistance 2","#C9858C")]:
                    level = pd.to_numeric(pd.Series([latest_levels.get(key)]), errors="coerce").iloc[0]
                    if pd.notna(level):
                        fig.add_hline(y=float(level), line_dash="dash", line_width=1.2, line_color=color,
                                      annotation_text=f"{label}: {float(level):,.0f}", annotation_position="right", row=1, col=1)
            fig.add_trace(go.Bar(x=chart.trade_date,y=chart.volume,name="Volume",marker_color="#8CA7BD",opacity=.65),row=2,col=1)
            fig.update_layout(height=590, template="plotly_white", margin=dict(l=10,r=10,t=30,b=10), xaxis_rangeslider_visible=False,
                              legend=dict(orientation="h",y=1.03,x=0), hovermode="x unified")
            fig.update_yaxes(title_text="Harga (Rp)",row=1,col=1); fig.update_yaxes(title_text="Volume",row=2,col=1)
            st.plotly_chart(fig,use_container_width=True)
            if not indicators.empty and {"rsi14","macd","macd_signal"}.issubset(indicators.columns):
                ind = indicators.copy(); ind["trade_date"] = pd.to_datetime(ind.trade_date)
                mom = make_subplots(rows=2,cols=1,shared_xaxes=True,vertical_spacing=.08,row_heights=[.5,.5])
                mom.add_trace(go.Scatter(x=ind.trade_date,y=ind.rsi14,name="RSI 14",line=dict(color="#2364AA",width=1.6)),row=1,col=1)
                mom.add_hline(y=70,line_dash="dash",line_color="#C44747",row=1,col=1); mom.add_hline(y=30,line_dash="dash",line_color="#16845B",row=1,col=1)
                mom.add_trace(go.Scatter(x=ind.trade_date,y=ind.macd,name="MACD",line=dict(color="#0F8B8D")),row=2,col=1)
                mom.add_trace(go.Scatter(x=ind.trade_date,y=ind.macd_signal,name="Signal",line=dict(color="#D69B32")),row=2,col=1)
                if "macd" in ind and "macd_signal" in ind:
                    hist = pd.to_numeric(ind.macd, errors="coerce") - pd.to_numeric(ind.macd_signal, errors="coerce")
                    mom.add_trace(go.Bar(x=ind.trade_date,y=hist,name="MACD Histogram",opacity=.35),row=2,col=1)
                mom.update_layout(height=390,template="plotly_white",margin=dict(l=10,r=10,t=25,b=10),legend=dict(orientation="h",y=1.03,x=0))
                mom.update_yaxes(title_text="RSI",range=[0,100],row=1,col=1); mom.update_yaxes(title_text="MACD",row=2,col=1)
                st.plotly_chart(mom,use_container_width=True)
        except Exception as exc:
            st.warning(f"Grafik internal PostgreSQL tidak dapat dirender: {exc}")
            st.dataframe(history.tail(60),use_container_width=True,hide_index=True)

    plan_cols = ["daily_entry","daily_stop_loss","daily_tp1","swing_entry","swing_stop_loss","swing_tp1"]
    plan = {col:row.get(col) for col in plan_cols if col in row.index}
    st.markdown('<div class="mas-section">Trading Plan Reference · PostgreSQL</div>',unsafe_allow_html=True)
    st.dataframe(pd.DataFrame([{"Parameter":k.replace("_"," ").upper(),"Harga referensi":v} for k,v in plan.items()]),use_container_width=True,hide_index=True)
    st.markdown('<div class="mas-warning">Chart TradingView menggunakan data eksternal TradingView. Technical Score, snapshot, nilai RSI internal, dan Trading Plan pada aplikasi tetap berasal dari OHLCV PostgreSQL. Keduanya tidak dijamin identik atau real-time. Trading plan adalah referensi riset, bukan order otomatis atau instruksi beli/jual.</div>',unsafe_allow_html=True)


def render_portfolio_monitor() -> None:
    page_header("QUANTITATIVE STRATEGY", "Portfolio Backtest Monitor", "Pantau hasil simulasi historis, kurva ekuitas, eksposur, dan karakteristik risiko. Ini bukan portofolio live.")
    if not table_exists("backtest_runs"):
        st.info("Belum ada tabel riwayat backtest. Jalankan Strategy Lab terlebih dahulu.")
        return
    runs = safe_read("""SELECT run_id,strategy,start_date,end_date,signal_count,trade_count,status,completed_at,metrics_json
      FROM backtest_runs WHERE backtest_mode='PORTFOLIO' ORDER BY completed_at DESC LIMIT 50""")
    if runs.empty:
        st.info("Belum ada Portfolio Backtest tersimpan.")
        return
    selected = st.selectbox("Pilih run portfolio",runs.run_id.tolist(),key="portfolio_run_select")
    run = runs[runs.run_id == selected].iloc[0]
    try:
        metrics = json.loads(run.metrics_json) if isinstance(run.metrics_json,str) else (run.metrics_json or {})
    except Exception:
        metrics = {}
    cols = st.columns(4)
    cols[0].metric("Strategi",str(run.strategy))
    cols[1].metric("Total Return",fmt_pct(metrics.get("total_return_pct")))
    cols[2].metric("Maximum Drawdown",fmt_pct(metrics.get("max_drawdown_pct")))
    cols[3].metric("Ekuitas Akhir",fmt_idr(metrics.get("final_equity")))
    cols = st.columns(4)
    cols[0].metric("Trade Selesai",fmt_int(run.trade_count))
    cols[1].metric("Win Rate",fmt_pct(metrics.get("win_rate_pct")))
    cols[2].metric("Profit Factor",str(metrics.get("profit_factor","—")))
    cols[3].metric("Eksposur Rata-rata",fmt_pct(metrics.get("avg_gross_exposure_pct")))
    if table_exists("backtest_portfolio_daily"):
        curve = safe_read("SELECT trade_date,cash,market_value,equity,gross_exposure,positions_count,daily_return_pct,drawdown_pct FROM backtest_portfolio_daily WHERE run_id=:r ORDER BY trade_date",{"r":selected})
        if not curve.empty:
            import plotly.graph_objects as go
            fig=go.Figure(); fig.add_trace(go.Scatter(x=curve.trade_date,y=curve.equity,mode="lines",name="Equity",line=dict(color="#2364AA",width=2.3),fill="tozeroy",fillcolor="rgba(35,100,170,.08)"))
            fig.update_layout(height=370,template="plotly_white",margin=dict(l=10,r=10,t=20,b=10),yaxis_title="Equity (Rp)",xaxis_title="Tanggal",hovermode="x unified")
            st.markdown('<div class="mas-section">Daily Equity Curve</div>',unsafe_allow_html=True)
            st.plotly_chart(fig,use_container_width=True)
            risk_left, risk_right = st.columns(2)
            with risk_left:
                dd_fig = go.Figure(go.Scatter(x=curve.trade_date,y=curve.drawdown_pct,mode="lines",name="Drawdown",line=dict(color="#C44747",width=1.8),fill="tozeroy",fillcolor="rgba(196,71,71,.10)"))
                dd_fig.update_layout(height=250,template="plotly_white",margin=dict(l=8,r=8,t=15,b=8),yaxis_title="Drawdown (%)",xaxis_title="Tanggal")
                st.markdown("**Underwater / Drawdown Curve**")
                st.plotly_chart(dd_fig,use_container_width=True)
            with risk_right:
                exp_fig = go.Figure(go.Scatter(x=curve.trade_date,y=curve.gross_exposure,mode="lines",name="Gross Exposure",line=dict(color="#0F8B8D",width=1.8),fill="tozeroy",fillcolor="rgba(15,139,141,.10)"))
                exp_fig.update_layout(height=250,template="plotly_white",margin=dict(l=8,r=8,t=15,b=8),yaxis_title="Gross Exposure (Rp)",xaxis_title="Tanggal")
                st.markdown("**Gross Exposure Over Time**")
                st.plotly_chart(exp_fig,use_container_width=True)
            st.dataframe(curve.tail(20),use_container_width=True,hide_index=True)
            dataframe_download(curve,f"{selected}_equity_curve.csv","Unduh Equity Curve CSV")
    trades=safe_read("SELECT symbol,signal_date,entry_date,entry_price,shares,entry_notional,allocation_pct,exit_date,exit_price,exit_reason,net_return_pct FROM backtest_trades WHERE run_id=:r ORDER BY entry_date,symbol",{"r":selected})
    if not trades.empty:
        st.markdown('<div class="mas-section">Trade Detail</div>',unsafe_allow_html=True)
        st.dataframe(trades,use_container_width=True,hide_index=True)
        dataframe_download(trades,f"{selected}_trades.csv","Unduh Trade Detail CSV")
    st.markdown('<div class="mas-note">Metrik di halaman ini berasal dari hasil simulasi Portfolio Backtest tersimpan. Jangan menganggapnya sebagai data posisi atau keuntungan portofolio riil.</div>',unsafe_allow_html=True)

# -----------------------------------------------------------------------------
# Data operations — retain the existing capabilities
# -----------------------------------------------------------------------------
def render_master_universe() -> None:
    page_header("DATA CENTER", "Master Universe & Classification", "Kelola registry dan klasifikasi emiten. Data sektor harus berasal dari file referensi yang dapat dipertanggungjawabkan.")
    upload=st.file_uploader("Upload Master Universe CSV/XLSX",type=["csv","xlsx"],key="universe_upload")
    if upload:
        try:
            raw=pd.read_csv(upload) if upload.name.lower().endswith(".csv") else pd.read_excel(upload)
            registry=normalize_registry(raw)
            st.success(f"{len(registry):,} simbol unik siap disimpan.")
            st.dataframe(registry.head(30),use_container_width=True,hide_index=True)
            if st.button("Simpan / Perbarui Master Universe",type="primary"):
                st.success(f"{save_registry(registry):,} simbol tersimpan melalui UPSERT. Data lama yang tidak disertakan tidak dihapus.")
        except Exception as exc: st.error(str(exc))
    st.markdown("**Pembaruan klasifikasi sektor / subsektor**")
    sector_template = pd.DataFrame(columns=["symbol", "sector", "subsector", "industry", "board"])
    st.download_button("Unduh template mapping sektor IDX-IC", sector_template.to_csv(index=False).encode("utf-8-sig"),
                       "template_mapping_sektor_idx_ic.csv", "text/csv")
    st.caption("Isi template dengan klasifikasi yang bersumber dari referensi resmi/terpercaya. Nama sektor yang tersedia pada Daily dan Weekly Screener akan mengikuti mapping ini.")
    mapping_file=st.file_uploader("Upload mapping emiten (CSV/XLSX) dengan kolom symbol dan sector; subsector/industry opsional",type=["csv","xlsx"],key="sector_mapping_upload")
    if mapping_file:
        try:
            mapping=pd.read_csv(mapping_file) if mapping_file.name.lower().endswith(".csv") else pd.read_excel(mapping_file)
            cols={str(c).strip().lower():c for c in mapping.columns}
            if "symbol" not in cols or "sector" not in cols: raise ValueError("File mapping wajib memiliki kolom symbol dan sector.")
            fields=[x for x in ["subsector","industry","board"] if x in cols]
            selected=[cols["symbol"],cols["sector"]]+[cols[x] for x in fields]
            mapping=mapping[selected].copy(); mapping.columns=["symbol","sector"]+fields
            mapping["symbol"]=mapping.symbol.map(clean_optional_text).fillna("").str.upper().str.replace(".JK","",regex=False)
            # Normalize each nullable text field explicitly. DataFrame.where(..., None)
            # is insufficient for float columns because pandas can convert None back to NaN.
            for field in ["sector"]+fields:
                mapping[field]=mapping[field].map(clean_optional_text)
            blank_sector_count=int(mapping.sector.isna().sum())
            mapping=mapping[mapping.symbol.ne("") & mapping.sector.notna()].drop_duplicates("symbol")
            st.dataframe(mapping.head(30),use_container_width=True,hide_index=True)
            st.caption(f"{len(mapping):,} baris dengan sektor terisi siap diproses; {blank_sector_count:,} baris tanpa sektor dilewati. Nilai opsional kosong akan mempertahankan data lama.")
            if st.button("Perbarui klasifikasi emiten",type="primary"):
                update_fields=["sector"]+fields
                # Explicit TEXT casts keep PostgreSQL COALESCE types consistent, including NULL binds.
                set_clause=", ".join([f"{x}=COALESCE(CAST(:{x} AS TEXT),{x})" for x in update_fields])
                stmt=text(f"UPDATE stock_master_registry SET {set_clause}, updated_at=NOW() WHERE symbol=:symbol")
                updated=0
                unmatched=[]
                with engine.begin() as conn:
                    for rec in mapping.to_dict("records"):
                        params={"symbol":rec["symbol"]}
                        params.update({x:clean_optional_text(rec.get(x)) for x in update_fields})
                        result=conn.execute(stmt,params)
                        if result.rowcount and result.rowcount > 0:
                            updated += int(result.rowcount)
                        else:
                            unmatched.append(rec["symbol"])
                st.success(f"Klasifikasi berhasil diperbarui untuk {updated:,} simbol yang cocok dengan registry.")
                if unmatched:
                    st.warning(f"{len(unmatched):,} simbol tidak ditemukan di Master Universe: {', '.join(unmatched[:20])}")
        except Exception as exc: st.error(f"Mapping tidak dapat diproses: {exc}")
    current=read_sql("SELECT symbol,company_name,sector,subsector,industry,board,listing_date,source_ticker,registry_status,updated_at FROM stock_master_registry ORDER BY symbol")
    sector_count=int(current.sector.notna().sum()) if "sector" in current else 0
    a,b,c=st.columns(3); a.metric("Total simbol registry",fmt_int(len(current))); b.metric("Sektor terisi",fmt_int(sector_count)); c.metric("Belum diklasifikasikan",fmt_int(len(current)-sector_count))
    st.dataframe(current,use_container_width=True,hide_index=True)
    dataframe_download(current,"master_universe_phase232.csv","Unduh Master Universe CSV")



def render_historical_data() -> None:
    page_header("DATA CENTER", "Historical OHLCV & Data Quality", "Data mentah harian, coverage per saham, dan audit konsistensi OHLCV.")
    st.markdown('<div class="mas-note">Histori OHLCV yang sudah tersimpan tetap dipertahankan. Impor tambahan menggunakan UPSERT berdasarkan simbol dan tanggal.</div>',unsafe_allow_html=True)
    uploads=st.file_uploader("Pilih satu atau beberapa CSV histori",type=["csv"],accept_multiple_files=True)
    if uploads and st.button("Impor histori ke PostgreSQL",type="primary"):
        total=0
        for file in uploads:
            try:
                frame=pd.read_csv(file); cols={str(c).lower().replace(" ","_"):c for c in frame.columns}
                date_col=next((cols[k] for k in ("trade_date","date","datetime") if k in cols),frame.columns[0])
                symbol=(str(frame[cols["symbol"]].dropna().iloc[0]).upper().replace(".JK","") if "symbol" in cols else Path(file.name).stem.upper().replace(".JK",""))
                frame=frame.rename(columns={date_col:"trade_date"}); frame["trade_date"]=pd.to_datetime(frame.trade_date,errors="coerce").dt.date; frame["symbol"]=symbol
                for key in ("open","high","low","close","adjusted_close","adj_close","volume","dividends","stock_splits"):
                    if key in cols: frame=frame.rename(columns={cols[key]:"adjusted_close" if key=="adj_close" else key})
                for col in ("adjusted_close","dividends","stock_splits"):
                    if col not in frame: frame[col]=None if col=="adjusted_close" else 0
                frame=frame[["symbol","trade_date","open","high","low","close","adjusted_close","volume","dividends","stock_splits"]].dropna(subset=["trade_date","open","high","low","close"])
                n=save_bars(frame,"PHASE1_7_IMPORT"); total+=n
            except Exception as exc: st.warning(f"{file.name}: {exc}")
        st.success(f"{total:,} baris OHLCV berhasil di-upsert.")
    summary=read_sql("SELECT COUNT(*) bars,COUNT(DISTINCT symbol) symbols,COUNT(DISTINCT trade_date) dates,MIN(trade_date) first_date,MAX(trade_date) last_date,COUNT(*) FILTER (WHERE COALESCE(volume,0)=0) zero_volume,COUNT(*) FILTER (WHERE open IS NULL OR high IS NULL OR low IS NULL OR close IS NULL) missing_ohlc,COUNT(*) FILTER (WHERE high<low OR high<GREATEST(open,close) OR low>LEAST(open,close) OR close<=0 OR open<=0) invalid_ohlc FROM stock_eod_history").iloc[0]
    a,b,c,d=st.columns(4)
    a.metric("OHLCV Rows",fmt_int(summary.bars)); b.metric("Symbols",fmt_int(summary.symbols)); c.metric("Trading Dates",fmt_int(summary.dates)); d.metric("Date Range",f"{summary.first_date} — {summary.last_date}")
    q1,q2,q3=st.columns(3); q1.metric("Zero Volume Bars",fmt_int(summary.zero_volume)); q2.metric("Missing OHLC",fmt_int(summary.missing_ohlc)); q3.metric("Invalid OHLC",fmt_int(summary.invalid_ohlc))
    coverage=read_sql("SELECT symbol,COUNT(*) AS bars,MIN(trade_date) AS first_date,MAX(trade_date) AS last_date,COUNT(*) FILTER (WHERE COALESCE(volume,0)=0) AS zero_volume_bars FROM stock_eod_history GROUP BY symbol ORDER BY bars ASC,symbol")
    st.markdown('<div class="mas-section">Historical Coverage per Symbol — lowest coverage first</div>',unsafe_allow_html=True)
    st.dataframe(coverage.head(50),use_container_width=True,hide_index=True)
    dataframe_download(coverage,"historical_coverage_phase232.csv","Unduh Historical Coverage CSV")
    sample=read_sql("SELECT symbol,trade_date,open,high,low,close,adjusted_close,volume,data_source FROM stock_eod_history ORDER BY trade_date DESC,symbol LIMIT 500")
    st.markdown('<div class="mas-section">Latest OHLCV Sample</div>',unsafe_allow_html=True)
    st.dataframe(sample,use_container_width=True,hide_index=True)



def render_eod_collection() -> None:
    page_header(
        "DATA CENTER",
        "EOD Data Collection",
        "Perbarui seluruh saham aktif dengan satu klik. Sistem memproses saham bertahap di belakang layar. Provider: Yahoo Finance, bukan feed resmi BEI.",
    )
    registry = read_sql(
        "SELECT symbol FROM stock_master_registry "
        "WHERE COALESCE(registry_status,'ACTIVE')='ACTIVE' ORDER BY symbol"
    )
    if registry.empty:
        st.warning("Master Universe kosong. Lengkapi registry terlebih dahulu.")
        return

    symbols = registry["symbol"].dropna().astype(str).str.strip().unique().tolist()
    col1, col2 = st.columns(2)
    col1.metric("Active Registry", fmt_int(len(symbols)))
    period = col2.selectbox("Periode unduhan", ["5d", "1mo", "3mo", "1y", "2y"], index=1)

    st.markdown(
        '<div class="mas-note"><b>Mode satu klik:</b> tombol di bawah memproses seluruh '
        f'{len(symbols):,} saham aktif secara otomatis. Pembagian batch hanya dilakukan '
        'di belakang layar; Bapak tidak perlu mengubah nomor urutan atau menekan tombol berulang kali.'
        '</div>',
        unsafe_allow_html=True,
    )
    st.write("")
    confirm = st.checkbox(
        f"Saya memahami bahwa proses akan memperbarui data EOD untuk seluruh {len(symbols):,} saham aktif."
    )
    if st.button(
        f"UPDATE & SCAN SELURUH {len(symbols):,} SAHAM",
        type="primary",
        use_container_width=True,
        disabled=not confirm,
    ):
        active = safe_read(
            "SELECT job_id FROM eod_scan_jobs WHERE status IN ('QUEUED','RUNNING') ORDER BY created_at DESC LIMIT 1"
        )
        if not active.empty:
            st.warning(f"Masih ada pekerjaan EOD aktif: {active.iloc[0]['job_id']}. Pantau progresnya; jangan membuat scan kedua.")
        else:
            job_id = "EOD-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ") + "-" + uuid.uuid4().hex[:6]
            try:
                with engine.begin() as conn:
                    conn.execute(
                        text("""INSERT INTO eod_scan_jobs(job_id,status,period,total_symbols,message)
                        VALUES(:j,'QUEUED',:p,:n,'Queued from Streamlit dashboard')"""),
                        {"j": job_id, "p": period, "n": len(symbols)},
                    )
                    conn.execute(
                        text("""INSERT INTO eod_scan_job_items(job_id,symbol,status)
                        VALUES(:j,:s,'PENDING') ON CONFLICT(job_id,symbol) DO NOTHING"""),
                        [{"j": job_id, "s": sym} for sym in symbols],
                    )
                gh_token = st.secrets.get("GITHUB_ACTIONS_TOKEN", "")
                gh_repo = st.secrets.get("GITHUB_REPOSITORY", "Sangsir91/anak-hasian-master-analisa-saham")
                if not gh_token:
                    with engine.begin() as conn:
                        conn.execute(text("UPDATE eod_scan_jobs SET status='DISPATCH_ERROR',message='Missing Streamlit secret GITHUB_ACTIONS_TOKEN' WHERE job_id=:j"), {"j": job_id})
                    st.error("Antrean tersimpan, tetapi GitHub Actions belum dapat dipanggil. Administrator perlu mengatur GITHUB_ACTIONS_TOKEN di Streamlit Secrets.")
                else:
                    owner, repo = gh_repo.split('/', 1)
                    api_url = f"https://api.github.com/repos/{owner}/{repo}/actions/workflows/eod_scan.yml/dispatches"
                    response = requests.post(api_url, headers={"Accept":"application/vnd.github+json", "Authorization":f"Bearer {gh_token}", "X-GitHub-Api-Version":"2022-11-28"}, json={"ref":"main"}, timeout=20)
                    if response.status_code == 204:
                        st.success(f"Perintah scan dikirim ke GitHub Actions. Job ID: {job_id}. Bapak boleh menutup browser atau membuat laptop Sleep.")
                    else:
                        with engine.begin() as conn:
                            conn.execute(text("UPDATE eod_scan_jobs SET status='DISPATCH_ERROR',message=:m WHERE job_id=:j"), {"m":f"GitHub dispatch HTTP {response.status_code}: {response.text[:500]}", "j":job_id})
                        st.error(f"GitHub Actions gagal dipanggil (HTTP {response.status_code}). Periksa token dan izin Actions workflow.")
            except Exception as exc:
                st.error(f"Gagal memasukkan pekerjaan ke antrean cloud: {str(exc)[:700]}")

    st.markdown('<div class="mas-section">Cloud EOD Job Monitor</div>', unsafe_allow_html=True)
    jobs = safe_read(
        """SELECT job_id,status,period,total_symbols,completed_symbols,success_count,no_data_count,error_count,
        rows_received,rows_upserted,created_at,started_at,finished_at,message
        FROM eod_scan_jobs ORDER BY created_at DESC LIMIT 10"""
    )
    if not jobs.empty:
        latest_job = jobs.iloc[0]
        total = int(latest_job.total_symbols or 0)
        done = int(latest_job.completed_symbols or 0)
        ratio = (done / total) if total else 0
        st.progress(min(max(ratio, 0.0), 1.0), text=f"Progres pekerjaan terbaru: {done:,}/{total:,} simbol")
        c1,c2,c3,c4 = st.columns(4)
        c1.metric("Status", str(latest_job.status))
        c2.metric("SUCCESS", fmt_int(latest_job.success_count))
        c3.metric("NO_DATA", fmt_int(latest_job.no_data_count))
        c4.metric("ERROR", fmt_int(latest_job.error_count))
        st.dataframe(jobs, use_container_width=True, hide_index=True)
        chosen = st.selectbox("Detail pekerjaan", jobs.job_id.tolist(), key="cloud_eod_job_detail")
        detail = safe_read(
            """SELECT symbol,status,attempts,rows_received,rows_upserted,latest_trade_date,message,started_at,finished_at
            FROM eod_scan_job_items WHERE job_id=:j ORDER BY symbol""", {"j": chosen}
        )
        if not detail.empty:
            st.dataframe(detail, use_container_width=True, hide_index=True)
    else:
        st.info("Belum ada pekerjaan cloud. Worker harus aktif agar antrean yang dibuat dapat diproses.")

    recent = safe_read(
        "SELECT run_id,MIN(started_at) started_at,MAX(finished_at) finished_at,"
        "COUNT(*) symbols,COUNT(*) FILTER (WHERE status='SUCCESS') success,"
        "COUNT(*) FILTER (WHERE status='NO_DATA') no_data,"
        "COUNT(*) FILTER (WHERE status='ERROR') errors,"
        "COALESCE(SUM(rows_received),0) rows_received,"
        "COALESCE(SUM(rows_upserted),0) rows_upserted "
        "FROM data_collection_log GROUP BY run_id ORDER BY MAX(finished_at) DESC LIMIT 10"
    )
    if not recent.empty:
        st.markdown('<div class="mas-section">Recent EOD Runs</div>', unsafe_allow_html=True)
        st.dataframe(recent, use_container_width=True, hide_index=True)


def render_data_logs() -> None:
    page_header("DATA CENTER", "Data Operations Log", "Audit trail pengumpulan EOD dengan ringkasan terpisah untuk setiap Run ID.")
    runs=read_sql("SELECT run_id,MIN(started_at) started_at,MAX(finished_at) finished_at,COUNT(*) symbols,COUNT(*) FILTER (WHERE status='SUCCESS') success,COUNT(*) FILTER (WHERE status='NO_DATA') no_data,COUNT(*) FILTER (WHERE status='ERROR') errors,COALESCE(SUM(rows_received),0) rows_received,COALESCE(SUM(rows_upserted),0) rows_upserted FROM data_collection_log GROUP BY run_id ORDER BY MAX(finished_at) DESC LIMIT 100")
    status=read_sql("SELECT status,COUNT(*) AS symbols FROM stock_data_status GROUP BY status ORDER BY status")
    a,b,c=st.columns(3)
    a.metric("Run tercatat",fmt_int(len(runs)))
    b.metric("Registry status SUCCESS",fmt_int(int(status.loc[status.status.eq("SUCCESS"),"symbols"].sum()) if not status.empty else 0))
    c.metric("Registry NO_DATA / ERROR",fmt_int(int(status.loc[status.status.isin(["NO_DATA","ERROR"]),"symbols"].sum()) if not status.empty else 0))
    st.markdown('<div class="mas-section">Ringkasan Run</div>',unsafe_allow_html=True)
    st.dataframe(runs,use_container_width=True,hide_index=True)
    if not runs.empty:
        selected=st.selectbox("Pilih Run ID untuk audit detail",runs.run_id.tolist(),key="data_log_run_select")
        detail=read_sql("SELECT id,run_id,symbol,started_at,finished_at,status,rows_received,rows_upserted,message FROM data_collection_log WHERE run_id=:r ORDER BY id DESC",{"r":selected})
        summary=runs[runs.run_id==selected].iloc[0]
        x1,x2,x3,x4=st.columns(4); x1.metric("Simbol diproses",fmt_int(summary.symbols)); x2.metric("SUCCESS",fmt_int(summary.success)); x3.metric("NO_DATA",fmt_int(summary.no_data)); x4.metric("ERROR",fmt_int(summary.errors))
        st.markdown('<div class="mas-section">Detail simbol per Run ID</div>',unsafe_allow_html=True)
        st.dataframe(detail,use_container_width=True,hide_index=True)
        dataframe_download(detail,f"{selected}_data_operations_log.csv","Unduh log Run ID CSV")
    dataframe_download(runs,"eod_run_history_phase232.csv","Unduh riwayat run CSV")



# -----------------------------------------------------------------------------
# Navigation
# -----------------------------------------------------------------------------
st.sidebar.markdown('<div class="mas-brand">ANAK HASIAN</div><div class="mas-brand mas-brand-main">MASTER ANALISA SAHAM</div><div class="mas-subbrand">PROFESSIONAL EQUITY RESEARCH · BUILD V3.8.0</div>',unsafe_allow_html=True)
st.sidebar.markdown("---")
st.sidebar.markdown("**RESEARCH WORKSPACE**")
workspace=["Executive Dashboard","Stock Screener — Daily","Stock Screener — Weekly","Single Stock Research","Strategy Lab","Portfolio Backtest Monitor","Data Center"]
selected=st.sidebar.radio("Workspace",workspace,index=0,label_visibility="collapsed")
page=selected
if selected == "Data Center":
    st.sidebar.markdown("---")
    st.sidebar.markdown("**DATA OPERATIONS**")
    data_pages=["Master Universe","Historical OHLCV","EOD Data Collection","Data Operations Log"]
    page=st.sidebar.radio("Data Center",data_pages,index=0,label_visibility="collapsed")
st.sidebar.markdown("---")
st.sidebar.caption("Backend: V3.8.0 · PostgreSQL · Dynamic Top 150")
st.sidebar.caption("UI: Analyst Terminal · Blue / Teal / Amber")
st.sidebar.caption("Market data: YF_EOD unless stated otherwise")

try:
    if page=="Executive Dashboard":
        render_executive_dashboard()
    elif page=="Stock Screener — Daily":
        render_screener("DAILY")
    elif page=="Stock Screener — Weekly":
        render_screener("WEEKLY")
    elif page=="Single Stock Research":
        render_stock_research()
    elif page=="Strategy Lab":
        page_header("QUANTITATIVE STRATEGY", "Technical Analysis & Strategy Lab", "Analisis teknikal, Dynamic Top 150, trading plan, dan pengujian historis.")
        render_phase2(engine)
    elif page=="Portfolio Backtest Monitor":
        render_portfolio_monitor()
    elif page=="Master Universe":
        render_master_universe()
    elif page=="Historical OHLCV":
        render_historical_data()
    elif page=="EOD Data Collection":
        render_eod_collection()
    elif page=="Data Operations Log":
        render_data_logs()
except Exception as exc:
    st.error(f"Halaman tidak dapat dimuat: {exc}")
    st.exception(exc)
