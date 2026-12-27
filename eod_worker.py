"""Cloud EOD worker for ANAK HASIAN MASTER ANALISA SAHAM.
Run as a Render Background Worker. It polls PostgreSQL for queued EOD jobs.
"""
from __future__ import annotations
import os, time, traceback
from datetime import datetime, timezone
import pandas as pd
import yfinance as yf
from sqlalchemy import create_engine, text
from cloud_config import resolve_database_url
from phase2_engine import refresh_phase2

POLL_SECONDS = int(os.getenv("WORKER_POLL_SECONDS", "15"))
STALE_MINUTES = int(os.getenv("WORKER_STALE_MINUTES", "10"))
BATCH_PAUSE = float(os.getenv("EOD_SYMBOL_PAUSE_SECONDS", "0.2"))

DDL = [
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
"CREATE INDEX IF NOT EXISTS ix_eod_scan_items_job_status ON eod_scan_job_items(job_id,status,id)"
]

def normalize_history(raw, symbol):
    if raw is None or raw.empty: return pd.DataFrame()
    f=raw.copy()
    if isinstance(f.columns,pd.MultiIndex): f.columns=f.columns.get_level_values(0)
    f.columns=[str(c).strip().lower().replace(" ","_") for c in f.columns]
    f=f.rename(columns={"adj_close":"adjusted_close"})
    f["trade_date"]=pd.to_datetime(f.index,errors="coerce").date
    f["symbol"]=symbol
    for c in ("adjusted_close","dividends","stock_splits","volume"):
        if c not in f: f[c]=None if c=="adjusted_close" else 0
    for c in ("open","high","low","close","adjusted_close","volume","dividends","stock_splits"):
        if c not in f: f[c]=None
        f[c]=pd.to_numeric(f[c],errors="coerce")
    f=f[["symbol","trade_date","open","high","low","close","adjusted_close","volume","dividends","stock_splits"]]
    f=f.dropna(subset=["trade_date","open","high","low","close"])
    return f[(f.close>0)&(f.high>=f.low)].drop_duplicates(["symbol","trade_date"])

def save_bars(engine, frame):
    if frame.empty: return 0
    rows=frame.where(pd.notna(frame),None).to_dict("records")
    for r in rows: r["data_source"]="YF_EOD"
    q=text("""INSERT INTO stock_eod_history
    (symbol,trade_date,open,high,low,close,adjusted_close,volume,dividends,stock_splits,data_source)
    VALUES(:symbol,:trade_date,:open,:high,:low,:close,:adjusted_close,:volume,:dividends,:stock_splits,:data_source)
    ON CONFLICT(symbol,trade_date) DO UPDATE SET open=EXCLUDED.open,high=EXCLUDED.high,
    low=EXCLUDED.low,close=EXCLUDED.close,adjusted_close=EXCLUDED.adjusted_close,
    volume=EXCLUDED.volume,dividends=EXCLUDED.dividends,stock_splits=EXCLUDED.stock_splits,
    data_source=EXCLUDED.data_source,fetched_at=NOW()""")
    with engine.begin() as c: c.execute(q,rows)
    return len(rows)

def update_symbol_status(engine,symbol,status,message,latest=None):
    q=text("""INSERT INTO stock_data_status
    (symbol,last_attempt_at,last_success_at,latest_trade_date,rows_stored,status,message,updated_at)
    VALUES(:s,NOW(),CASE WHEN :ok THEN NOW() ELSE NULL END,:d,0,:st,:m,NOW())
    ON CONFLICT(symbol) DO UPDATE SET last_attempt_at=NOW(),
    last_success_at=CASE WHEN :ok THEN NOW() ELSE stock_data_status.last_success_at END,
    latest_trade_date=COALESCE(EXCLUDED.latest_trade_date,stock_data_status.latest_trade_date),
    status=EXCLUDED.status,message=EXCLUDED.message,updated_at=NOW()""")
    with engine.begin() as c: c.execute(q,{"s":symbol,"ok":status=="SUCCESS","d":latest,"st":status,"m":str(message)[:1000]})

def ensure_schema(engine):
    with engine.begin() as c:
        for stmt in DDL: c.execute(text(stmt))

def recover_stale(engine):
    with engine.begin() as c:
        c.execute(text("""UPDATE eod_scan_job_items SET status='PENDING',message='Recovered after worker interruption',
        started_at=NULL WHERE status='RUNNING' AND started_at < NOW() - (:mins * INTERVAL '1 minute')"""),{"mins":STALE_MINUTES})
        c.execute(text("""UPDATE eod_scan_jobs SET status='QUEUED',message='Recovered after worker interruption'
        WHERE status='RUNNING' AND COALESCE(heartbeat_at,started_at) < NOW() - (:mins * INTERVAL '1 minute')"""),{"mins":STALE_MINUTES})

def claim_job(engine):
    q=text("""WITH picked AS (
      SELECT job_id FROM eod_scan_jobs WHERE status='QUEUED'
      ORDER BY created_at FOR UPDATE SKIP LOCKED LIMIT 1)
      UPDATE eod_scan_jobs j SET status='RUNNING',started_at=COALESCE(j.started_at,NOW()),
      heartbeat_at=NOW(),message='Worker processing'
      FROM picked WHERE j.job_id=picked.job_id RETURNING j.job_id,j.period""")
    with engine.begin() as c: return c.execute(q).mappings().first()

def claim_item(engine,job_id):
    q=text("""WITH picked AS (
      SELECT id FROM eod_scan_job_items WHERE job_id=:j AND (status='PENDING' OR (status='ERROR' AND attempts<2))
      ORDER BY id FOR UPDATE SKIP LOCKED LIMIT 1)
      UPDATE eod_scan_job_items i SET status='RUNNING',attempts=attempts+1,
      started_at=NOW(),finished_at=NULL,message='Processing'
      FROM picked WHERE i.id=picked.id
      RETURNING i.id,i.symbol,i.attempts""")
    with engine.begin() as c: return c.execute(q,{"j":job_id}).mappings().first()

def finish_item(engine,job_id,item_id,symbol,status,received,upserted,latest,message,started):
    with engine.begin() as c:
        c.execute(text("""UPDATE eod_scan_job_items SET status=:s,rows_received=:r,rows_upserted=:u,
        latest_trade_date=:d,message=:m,finished_at=NOW() WHERE id=:id"""),
        {"s":status,"r":received,"u":upserted,"d":latest,"m":message[:1000],"id":item_id})
        c.execute(text("""INSERT INTO data_collection_log(run_id,symbol,started_at,finished_at,status,rows_received,rows_upserted,message)
        VALUES(:j,:sym,:st,NOW(),:s,:r,:u,:m)"""),
        {"j":job_id,"sym":symbol,"st":started,"s":status,"r":received,"u":upserted,"m":message[:1000]})
        c.execute(text("""UPDATE eod_scan_jobs SET completed_symbols=completed_symbols+1,
        success_count=success_count + CASE WHEN :s='SUCCESS' THEN 1 ELSE 0 END,
        no_data_count=no_data_count + CASE WHEN :s='NO_DATA' THEN 1 ELSE 0 END,
        error_count=error_count + CASE WHEN :s='ERROR' THEN 1 ELSE 0 END,
        rows_received=rows_received+:r,rows_upserted=rows_upserted+:u,heartbeat_at=NOW()
        WHERE job_id=:j"""),{"s":status,"r":received,"u":upserted,"j":job_id})

def process_symbol(engine,job, item):
    symbol=item["symbol"]; item_id=item["id"]; started=datetime.now(timezone.utc)
    state="ERROR"; received=upserted=0; latest=None; message=""
    for attempt in range(2):
        try:
            raw=yf.download(symbol+".JK",period=job["period"],interval="1d",
                auto_adjust=False,actions=True,progress=False,threads=False,timeout=30)
            bars=normalize_history(raw,symbol)
            if bars.empty:
                state="NO_DATA"; message="Provider returned no bars; symbol retained in registry."
            else:
                received=len(bars); upserted=save_bars(engine,bars)
                latest=max(bars.trade_date); state="SUCCESS"; message="UPSERT completed"
            break
        except Exception as exc:
            state="ERROR"; message=str(exc)[:900]
            if attempt==0: time.sleep(2)
    try: update_symbol_status(engine,symbol,state,message,latest)
    except Exception as exc:
        state="ERROR"; message=f"{message}; status update failed: {exc}"[:1000]
    finish_item(engine,job["job_id"],item_id,symbol,state,received,upserted,latest,message,started)
    time.sleep(BATCH_PAUSE)

def run_job(engine,job):
    jid=job["job_id"]
    while True:
        item=claim_item(engine,jid)
        if not item: break
        process_symbol(engine,job,item)
    with engine.connect() as c:
        counts=c.execute(text("""SELECT COUNT(*) total,
          COUNT(*) FILTER(WHERE status IN ('SUCCESS','NO_DATA')) terminal_ok,
          COUNT(*) FILTER(WHERE status='ERROR') errors,
          COUNT(*) FILTER(WHERE status='PENDING') pending,
          COUNT(*) FILTER(WHERE status='RUNNING') running
          FROM eod_scan_job_items WHERE job_id=:j"""),{"j":jid}).mappings().one()
    if counts["pending"] or counts["running"]:
        with engine.begin() as c: c.execute(text("UPDATE eod_scan_jobs SET status='QUEUED',message='Waiting for remaining items',heartbeat_at=NOW() WHERE job_id=:j"),{"j":jid})
        return
    final_status="COMPLETED" if counts["errors"]==0 else "COMPLETED_WITH_ERRORS"
    with engine.begin() as c:
        c.execute(text("UPDATE eod_scan_jobs SET status=:s,finished_at=NOW(),heartbeat_at=NOW(),message=:m WHERE job_id=:j"),
        {"s":final_status,"m":f"Completed {counts['terminal_ok']} terminal items; errors {counts['errors']}","j":jid})
    if final_status=="COMPLETED":
        print(f"[{jid}] EOD complete; refreshing technical analysis...")
        refresh_phase2(engine)
        with engine.begin() as c:
            c.execute(text("UPDATE eod_scan_jobs SET message='EOD and Daily/Weekly analysis completed' WHERE job_id=:j"),{"j":jid})
    else:
        print(f"[{jid}] Completed with errors. Analysis refresh skipped; retry is required.")

def main(once=False):
    db = resolve_database_url(environ=os.environ)
    if not db:
        raise RuntimeError("DATABASE_URL environment variable is required")

    engine = create_engine(db, pool_pre_ping=True, pool_recycle=1800)
    ensure_schema(engine)

    print("ANAK HASIAN EOD worker started.")

    if once:
        recover_stale(engine)
        job = claim_job(engine)

        if job:
            print(f"[{job['job_id']}] Processing queued EOD job.")
            run_job(engine, job)
            print(f"[{job['job_id']}] Worker finished.")
        else:
            print("No queued EOD job found.")

        return

    while True:
        try:
            recover_stale(engine)
            job = claim_job(engine)

            if job:
                run_job(engine, job)
            else:
                time.sleep(POLL_SECONDS)

        except Exception:
            traceback.print_exc()
            time.sleep(POLL_SECONDS)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()

    main(once=args.once)
