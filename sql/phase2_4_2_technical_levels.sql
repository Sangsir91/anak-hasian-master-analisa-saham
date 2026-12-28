-- Phase 2.4.2: additive-only technical level migration.
-- Safe to run repeatedly; existing rows and historical records are preserved.
ALTER TABLE stock_technical_snapshot ADD COLUMN IF NOT EXISTS support1 NUMERIC(20,6);
ALTER TABLE stock_technical_snapshot ADD COLUMN IF NOT EXISTS support2 NUMERIC(20,6);
ALTER TABLE stock_technical_snapshot ADD COLUMN IF NOT EXISTS resistance1 NUMERIC(20,6);
ALTER TABLE stock_technical_snapshot ADD COLUMN IF NOT EXISTS resistance2 NUMERIC(20,6);
