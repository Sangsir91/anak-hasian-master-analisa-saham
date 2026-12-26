-- Additive metadata extension for Phase 2.3.2. No source rows are deleted.
ALTER TABLE stock_master_registry ADD COLUMN IF NOT EXISTS subsector TEXT;
ALTER TABLE stock_master_registry ADD COLUMN IF NOT EXISTS industry TEXT;
ALTER TABLE stock_master_registry ADD COLUMN IF NOT EXISTS board TEXT;
ALTER TABLE stock_master_registry ADD COLUMN IF NOT EXISTS listing_date DATE;
CREATE INDEX IF NOT EXISTS ix_stock_master_sector ON stock_master_registry(sector);
