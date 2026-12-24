-- 口座ごとのテーマカラー
ALTER TABLE accounts ADD COLUMN theme_color VARCHAR(20) DEFAULT '#1a56a0';
