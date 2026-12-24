-- payment_methods テーブルに年間利用額集計用カラムを追加する
-- annual_usage_tracking: 年間利用額集計を有効にするフラグ
-- annual_usage_start_month: 集計開始月（1〜12）
-- annual_usage_start_day: 集計開始日（1〜31）
ALTER TABLE payment_methods ADD COLUMN annual_usage_tracking INTEGER NOT NULL DEFAULT 0;
ALTER TABLE payment_methods ADD COLUMN annual_usage_start_month INTEGER;
ALTER TABLE payment_methods ADD COLUMN annual_usage_start_day INTEGER;
