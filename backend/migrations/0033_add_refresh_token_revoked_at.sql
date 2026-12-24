-- refresh_tokens.revoked_at を追加する
--
-- ローテーションやログアウトでトークンを失効させた時刻を記録する。
-- 失効直後に同じトークンが届いたときは、盗難ではなくタブ間の競合とみなして全失効を見送るために使う。
-- 既存の失効済みトークンは NULL のまま（猶予の対象外）になる。
ALTER TABLE refresh_tokens ADD COLUMN revoked_at DATETIME NULL;
