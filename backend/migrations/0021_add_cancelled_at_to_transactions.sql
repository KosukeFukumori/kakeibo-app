-- 取引キャンセル日時カラムを追加する
-- 論理削除（deleted_at）とは異なり、キャンセル済み取引は一覧に表示されるが残高計算には含まれない
ALTER TABLE transactions ADD COLUMN cancelled_at DATETIME NULL;
