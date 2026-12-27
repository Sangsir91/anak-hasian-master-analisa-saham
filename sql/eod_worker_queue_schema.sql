-- Additive schema for cloud Background Worker. Safe to run repeatedly.
CREATE TABLE IF NOT EXISTS eod_scan_jobs (
 job_id TEXT PRIMARY KEY, status TEXT NOT NULL DEFAULT 'QUEUED',
 period TEXT NOT NULL DEFAULT '1mo', total_symbols INTEGER NOT NULL DEFAULT 0,
 completed_symbols INTEGER NOT NULL DEFAULT 0, success_count INTEGER NOT NULL DEFAULT 0,
 no_data_count INTEGER NOT NULL DEFAULT 0, error_count INTEGER NOT NULL DEFAULT 0,
 rows_received BIGINT NOT NULL DEFAULT 0, rows_upserted BIGINT NOT NULL DEFAULT 0,
 created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), started_at TIMESTAMPTZ,
 finished_at TIMESTAMPTZ, heartbeat_at TIMESTAMPTZ, message TEXT);
CREATE TABLE IF NOT EXISTS eod_scan_job_items (
 id BIGSERIAL PRIMARY KEY, job_id TEXT NOT NULL REFERENCES eod_scan_jobs(job_id) ON DELETE CASCADE,
 symbol TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'PENDING', attempts INTEGER NOT NULL DEFAULT 0,
 rows_received INTEGER NOT NULL DEFAULT 0, rows_upserted INTEGER NOT NULL DEFAULT 0,
 latest_trade_date DATE, message TEXT, started_at TIMESTAMPTZ, finished_at TIMESTAMPTZ,
 UNIQUE(job_id,symbol));
CREATE INDEX IF NOT EXISTS ix_eod_scan_jobs_status ON eod_scan_jobs(status,created_at);
CREATE INDEX IF NOT EXISTS ix_eod_scan_items_job_status ON eod_scan_job_items(job_id,status,id);
