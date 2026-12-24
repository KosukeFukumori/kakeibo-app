-- recurring_transactions テーブルに offset_months カラムを追加する
ALTER TABLE recurring_transactions ADD COLUMN offset_months INTEGER NOT NULL DEFAULT 0
