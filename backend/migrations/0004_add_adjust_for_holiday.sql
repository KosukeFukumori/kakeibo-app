-- recurring_transactions テーブルに adjust_for_holiday カラムを追加する
ALTER TABLE recurring_transactions ADD COLUMN adjust_for_holiday INTEGER NOT NULL DEFAULT 0
