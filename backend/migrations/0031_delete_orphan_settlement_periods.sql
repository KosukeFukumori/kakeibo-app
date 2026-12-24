-- 取引が 1 件も紐づかない決済サイクル（settlement_periods）を削除する
--
-- 取引の支払い方法や利用日を変更すると取引は別の決済サイクルへ移るが、移動元のサイクルを削除する処理が無かったため、空のレコードが残っていた。
-- 空のサイクルはホーム画面の「未照合のカード集計」に 0 円の項目として現れ、押しても中身が無い状態になる。
-- 論理削除された取引が紐づくサイクルは、取引を復元したときに元のサイクルへ戻せるよう残す。

DELETE FROM settlement_periods
WHERE id NOT IN (
    SELECT settlement_period_id FROM transactions WHERE settlement_period_id IS NOT NULL
);
