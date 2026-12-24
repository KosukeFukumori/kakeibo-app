-- recurring_transactions の start_date を NULL 可に変更（テーブル再作成）
CREATE TABLE recurring_transactions_new (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id),
    type TEXT NOT NULL,
    amount INTEGER NOT NULL,
    category_id TEXT REFERENCES categories(id),
    description TEXT NOT NULL DEFAULT '',
    payment_method_id TEXT REFERENCES payment_methods(id),
    day_of_month INTEGER NOT NULL,
    start_date TEXT,
    end_date TEXT,
    is_active INTEGER NOT NULL DEFAULT 1,
    offset_months INTEGER NOT NULL DEFAULT 0,
    default_pending INTEGER NOT NULL DEFAULT 0,
    adjust_for_holiday INTEGER NOT NULL DEFAULT 0,
    account_id TEXT REFERENCES accounts(id)
);

INSERT INTO recurring_transactions_new SELECT * FROM recurring_transactions;
DROP TABLE recurring_transactions;
ALTER TABLE recurring_transactions_new RENAME TO recurring_transactions;
