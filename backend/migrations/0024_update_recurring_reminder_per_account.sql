-- 月次登録リマインダーテーブルを口座単位・理由付きに再作成
DELETE FROM recurring_reminder_suppressed;

ALTER TABLE recurring_reminder_suppressed RENAME TO recurring_reminder_suppressed_old;

CREATE TABLE recurring_reminder_suppressed (
    user_id    TEXT NOT NULL,
    account_id TEXT NOT NULL,
    month      TEXT NOT NULL,  -- YYYY-MM 形式
    reason     TEXT NOT NULL CHECK(reason IN ('dismissed', 'registered')),
    PRIMARY KEY (user_id, account_id, month),
    FOREIGN KEY (user_id)    REFERENCES users(id)    ON DELETE CASCADE,
    FOREIGN KEY (account_id) REFERENCES accounts(id) ON DELETE CASCADE
);

DROP TABLE recurring_reminder_suppressed_old;
