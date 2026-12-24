-- transactions テーブルに論理削除用 deleted_at カラムを追加する
ALTER TABLE transactions ADD COLUMN deleted_at TEXT;
