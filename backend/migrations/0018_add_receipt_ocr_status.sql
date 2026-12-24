-- レシート画像に OCR ステータスカラムとエラーメッセージカラムを追加する

ALTER TABLE receipt_images ADD COLUMN ocr_status TEXT NOT NULL DEFAULT 'done';
ALTER TABLE receipt_images ADD COLUMN ocr_error TEXT;
