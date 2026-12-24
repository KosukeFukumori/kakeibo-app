-- recurring_transactions テーブルに default_pending カラムを追加する
ALTER TABLE recurring_transactions ADD COLUMN default_pending INTEGER NOT NULL DEFAULT 0
