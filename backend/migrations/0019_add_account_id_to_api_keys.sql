-- APIキーを口座に紐づける
-- account_id のない既存キーは使用不可になるため全削除してからカラムを追加する
DELETE FROM api_keys;
ALTER TABLE api_keys ADD COLUMN account_id TEXT NOT NULL REFERENCES accounts(id);
CREATE INDEX IF NOT EXISTS idx_api_keys_account_id ON api_keys(account_id);
