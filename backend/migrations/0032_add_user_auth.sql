-- users.auth を追加する
--
-- ログインのパスワードをどこで確かめるかを表す。
--   local: このアプリの hashed_password で確かめる（従来どおり）
--   ldap : NAS の LDAP サーバーで確かめる（hashed_password は空文字）
-- 既存のユーザーはすべて local になる。
ALTER TABLE users ADD COLUMN auth TEXT NOT NULL DEFAULT 'local';
