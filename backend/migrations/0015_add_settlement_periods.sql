-- settlement_periods テーブルを追加し、既存のカード取引データを完全移行する

-- 1. settlement_periods テーブルを作成
CREATE TABLE IF NOT EXISTS settlement_periods (
    id TEXT PRIMARY KEY,
    account_id TEXT NOT NULL REFERENCES accounts(id),
    payment_method_id TEXT NOT NULL REFERENCES payment_methods(id),
    year_month TEXT NOT NULL,
    settlement_date TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- ユニーク制約（口座×支払い方法×年月）
CREATE UNIQUE INDEX IF NOT EXISTS ix_settlement_periods_unique
    ON settlement_periods(account_id, payment_method_id, year_month);

-- 2. transactions テーブルに settlement_period_id カラムを追加
ALTER TABLE transactions ADD COLUMN settlement_period_id TEXT REFERENCES settlement_periods(id);

-- 3. 既存データの移行: settlement_date を持つクレカ取引から SettlementPeriod を生成
INSERT OR IGNORE INTO settlement_periods (id, account_id, payment_method_id, year_month, settlement_date)
SELECT
    lower(hex(randomblob(4)) || '-' || hex(randomblob(2)) || '-4' || substr(hex(randomblob(2)),2) || '-' || substr('89ab', abs(random()) % 4 + 1, 1) || substr(hex(randomblob(2)),2) || '-' || hex(randomblob(6))),
    t.account_id,
    t.payment_method_id,
    substr(t.settlement_date, 1, 7),
    t.settlement_date
FROM transactions t
INNER JOIN payment_methods pm ON pm.id = t.payment_method_id
WHERE t.settlement_date IS NOT NULL
  AND t.account_id IS NOT NULL
  AND pm.type = 'credit_card'
GROUP BY t.account_id, t.payment_method_id, substr(t.settlement_date, 1, 7);

-- 4. 既存取引の settlement_period_id を設定
UPDATE transactions
SET settlement_period_id = (
    SELECT sp.id
    FROM settlement_periods sp
    WHERE sp.account_id = transactions.account_id
      AND sp.payment_method_id = transactions.payment_method_id
      AND sp.year_month = substr(transactions.settlement_date, 1, 7)
)
WHERE settlement_date IS NOT NULL
  AND account_id IS NOT NULL
  AND payment_method_id IS NOT NULL;

-- 5. settlement_date カラムに紐づくインデックスを先に削除
DROP INDEX IF EXISTS ix_transactions_settlement_date;

-- 6. settlement_date カラムを削除（SQLite は ALTER TABLE DROP COLUMN 対応: 3.35.0+）
ALTER TABLE transactions DROP COLUMN settlement_date;

-- 7. インデックス追加
CREATE INDEX IF NOT EXISTS ix_transactions_settlement_period_id
    ON transactions(settlement_period_id);
