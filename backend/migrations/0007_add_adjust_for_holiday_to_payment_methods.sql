-- payment_methods テーブルに adjust_for_holiday カラムを追加する
ALTER TABLE payment_methods ADD COLUMN adjust_for_holiday INTEGER NOT NULL DEFAULT 0
