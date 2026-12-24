-- refresh_tokens.parent_id を追加する
--
-- ローテーションで発行したトークンに、元になったトークンの id を記録する。
-- 失効済みのトークンが再提示されたとき、後継がまだ一度も使われていなければ、盗難ではなく「応答が端末に届かなかった」とみなして再発行するために使う。
-- 既存のトークンは NULL のまま（再発行の対象外）になる。
ALTER TABLE refresh_tokens ADD COLUMN parent_id VARCHAR(36) NULL;

CREATE INDEX IF NOT EXISTS ix_refresh_tokens_parent_id ON refresh_tokens (parent_id);
