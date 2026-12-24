-- レシート OCR 実行時に使用した LLM モデル名を記録するカラムを追加する

ALTER TABLE receipt_images ADD COLUMN ocr_model TEXT;
