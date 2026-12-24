-- 初期スキーマ: 全テーブルを CREATE TABLE IF NOT EXISTS で定義（べき等）

CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    username TEXT NOT NULL UNIQUE,
    hashed_password TEXT NOT NULL,
    is_admin INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS refresh_tokens (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id),
    token TEXT NOT NULL UNIQUE,
    expires_at TEXT NOT NULL,
    is_revoked INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS categories (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    icon TEXT,
    color TEXT,
    sort_order INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS payment_methods (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    type TEXT NOT NULL,
    closing_day INTEGER,
    settlement_day INTEGER,
    settlement_offset_months INTEGER,
    color TEXT,
    sort_order INTEGER NOT NULL DEFAULT 0,
    is_active INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS recurring_transactions (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id),
    type TEXT NOT NULL,
    amount INTEGER NOT NULL,
    category_id TEXT REFERENCES categories(id),
    description TEXT NOT NULL DEFAULT '',
    payment_method_id TEXT REFERENCES payment_methods(id),
    day_of_month INTEGER NOT NULL,
    start_date TEXT NOT NULL,
    end_date TEXT,
    is_active INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS transactions (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id),
    type TEXT NOT NULL,
    amount INTEGER NOT NULL,
    category_id TEXT REFERENCES categories(id),
    description TEXT NOT NULL DEFAULT '',
    transaction_date TEXT NOT NULL,
    settlement_date TEXT,
    payment_method_id TEXT REFERENCES payment_methods(id),
    is_recurring INTEGER NOT NULL DEFAULT 0,
    recurring_id TEXT REFERENCES recurring_transactions(id),
    status TEXT NOT NULL DEFAULT 'confirmed',
    -- 0006_drop_is_settled.sql で削除される旧カラム。
    -- 後続マイグレーションが DROP する対象なので、新規DBでも必ず作成しておく必要がある。
    is_settled INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS ix_transactions_settlement_date ON transactions (settlement_date);
-- 0006_drop_is_settled.sql で削除される旧インデックス（同上の理由で作成しておく）
CREATE INDEX IF NOT EXISTS ix_transactions_type_settled ON transactions (type, is_settled);
CREATE INDEX IF NOT EXISTS ix_transactions_transaction_date ON transactions (transaction_date);
CREATE INDEX IF NOT EXISTS ix_transactions_user_date ON transactions (user_id, transaction_date);

CREATE TABLE IF NOT EXISTS app_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
)
