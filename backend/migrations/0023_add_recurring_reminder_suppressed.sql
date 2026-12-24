-- 月次登録リマインダーの非表示設定テーブル（ユーザー単位、全口座共通）
CREATE TABLE IF NOT EXISTS recurring_reminder_suppressed (
    user_id TEXT NOT NULL,
    month   TEXT NOT NULL,  -- YYYY-MM 形式
    PRIMARY KEY (user_id, month),
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);
