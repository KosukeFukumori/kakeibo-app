-- 口座テーブルを作成
CREATE TABLE accounts (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    initial_balance INTEGER NOT NULL DEFAULT 0,
    sort_order INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- ユーザー⇔口座の紐付けテーブル（多対多）
CREATE TABLE account_users (
    account_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    role TEXT NOT NULL DEFAULT 'member',
    PRIMARY KEY (account_id, user_id)
);

-- 既存ユーザーがいる場合、デフォルト口座をひとつ作成する
-- initial_balance は app_settings から引き継ぐ
INSERT INTO accounts (id, name, initial_balance, sort_order, created_at)
SELECT
    'a0000000-0000-0000-0000-000000000001',
    'メイン口座',
    COALESCE((SELECT CAST(value AS INTEGER) FROM app_settings WHERE key = 'initial_balance'), 0),
    0,
    datetime('now')
WHERE EXISTS (SELECT 1 FROM users);

-- 既存の全ユーザーをデフォルト口座に紐付ける（owner として）
INSERT INTO account_users (account_id, user_id, role)
SELECT 'a0000000-0000-0000-0000-000000000001', id, 'owner'
FROM users
WHERE EXISTS (SELECT 1 FROM accounts WHERE id = 'a0000000-0000-0000-0000-000000000001');

-- 既存テーブルに account_id カラムを追加（nullable）
ALTER TABLE transactions ADD COLUMN account_id TEXT REFERENCES accounts(id);
ALTER TABLE recurring_transactions ADD COLUMN account_id TEXT REFERENCES accounts(id);
ALTER TABLE categories ADD COLUMN account_id TEXT REFERENCES accounts(id);
ALTER TABLE payment_methods ADD COLUMN account_id TEXT REFERENCES accounts(id);

-- 既存データを全てデフォルト口座に紐付ける
UPDATE transactions SET account_id = 'a0000000-0000-0000-0000-000000000001' WHERE account_id IS NULL;
UPDATE recurring_transactions SET account_id = 'a0000000-0000-0000-0000-000000000001' WHERE account_id IS NULL;
UPDATE categories SET account_id = 'a0000000-0000-0000-0000-000000000001' WHERE account_id IS NULL;
UPDATE payment_methods SET account_id = 'a0000000-0000-0000-0000-000000000001' WHERE account_id IS NULL;
