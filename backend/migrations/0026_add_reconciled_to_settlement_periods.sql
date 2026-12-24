-- settlement_periods に reconciled（明細照合済み）フラグを追加
-- 既存データはすべて未照合（0）とする
ALTER TABLE settlement_periods ADD COLUMN reconciled INTEGER NOT NULL DEFAULT 0;
ALTER TABLE settlement_periods ADD COLUMN reconciled_at TEXT;
