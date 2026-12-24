-- settlement_periods に sort_order カラムを追加（カードグループの並び順を独立管理）
ALTER TABLE settlement_periods ADD COLUMN sort_order INTEGER NOT NULL DEFAULT 0;
