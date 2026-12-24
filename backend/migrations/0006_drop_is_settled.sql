-- is_settled カラムと関連インデックスを削除
-- settlement_date と現在日付の比較で代替するため不要

DROP INDEX IF EXISTS ix_transactions_type_settled;

ALTER TABLE transactions DROP COLUMN is_settled;
