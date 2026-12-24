-- accounts.theme_color を NOT NULL にする
--
-- 0013 で ADD COLUMN した際に DEFAULT のみ指定され NOT NULL が付かなかったため、
-- モデル定義 (nullable=False) と DB スキーマが食い違っていた。
-- SQLite には ALTER COLUMN が無いため、テーブルを作り直して揃える。
--
-- accounts にはインデックス・ビュー・トリガーが無く、FK 制約も無効 (PRAGMA foreign_keys=0)
-- のため、DROP + RENAME で他テーブルの参照に影響は出ない。

-- 既存の NULL を既定値で埋める
UPDATE accounts SET theme_color = '#1a56a0' WHERE theme_color IS NULL;

CREATE TABLE accounts_new (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    initial_balance INTEGER NOT NULL DEFAULT 0,
    sort_order INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    theme_color VARCHAR(20) NOT NULL DEFAULT '#1a56a0'
);

INSERT INTO accounts_new (id, name, initial_balance, sort_order, created_at, theme_color)
SELECT id, name, initial_balance, sort_order, created_at, theme_color FROM accounts;

DROP TABLE accounts;

ALTER TABLE accounts_new RENAME TO accounts;
