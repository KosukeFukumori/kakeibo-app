-- レシート画像と読み取りアイテムを管理するテーブルを追加する

-- レシート画像テーブル（取引1つにつき0〜1枚）
CREATE TABLE IF NOT EXISTS receipt_images (
    id TEXT PRIMARY KEY,
    transaction_id TEXT NOT NULL UNIQUE REFERENCES transactions(id),
    filename TEXT NOT NULL,
    mime_type TEXT NOT NULL,
    file_size INTEGER NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- レシート読み取りアイテムテーブル
CREATE TABLE IF NOT EXISTS receipt_items (
    id TEXT PRIMARY KEY,
    receipt_image_id TEXT NOT NULL REFERENCES receipt_images(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    quantity INTEGER,
    unit_price INTEGER,
    amount INTEGER NOT NULL,
    sort_order INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS ix_receipt_items_receipt_image_id ON receipt_items(receipt_image_id);
