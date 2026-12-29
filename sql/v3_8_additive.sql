-- V3.8.0 additive-only migration for TP2 plan fields and model metadata.
-- Safe to run repeatedly. Does not delete or rewrite existing records.
ALTER TABLE public.stock_technical_snapshot
    ADD COLUMN IF NOT EXISTS daily_tp2 NUMERIC(20,6);

ALTER TABLE public.stock_technical_snapshot
    ADD COLUMN IF NOT EXISTS swing_tp2 NUMERIC(20,6);

ALTER TABLE public.stock_technical_snapshot
    ADD COLUMN IF NOT EXISTS model_version TEXT DEFAULT 'V3.8.0';
