-- api_keys テーブルに scopes カラムを追加
-- scopes: カンマ区切りのスコープ文字列（例: "transactions:read,transactions:write"）
-- * は全スコープを意味する（既存キーおよびデフォルト値）
ALTER TABLE api_keys ADD COLUMN scopes TEXT NOT NULL DEFAULT '*';
