-- refresh_tokens.token（平文JWT）を token_hash（SHA-256ハッシュ）に置き換える
-- 既存の平文トークンはSQL側で再ハッシュできないため、既存行は全て削除する（全ユーザー再ログイン）
DELETE FROM refresh_tokens;

CREATE TABLE refresh_tokens_new (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id),
    token_hash TEXT NOT NULL UNIQUE,
    expires_at TEXT NOT NULL,
    is_revoked INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

DROP TABLE refresh_tokens;

ALTER TABLE refresh_tokens_new RENAME TO refresh_tokens
