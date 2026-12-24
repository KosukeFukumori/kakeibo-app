-- receipt_items.quantity を REAL に変更する（ガソリン給油など小数の数量を保持するため）
CREATE TABLE receipt_items_new (
    id TEXT PRIMARY KEY,
    receipt_image_id TEXT NOT NULL REFERENCES receipt_images(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    quantity REAL,
    unit_price INTEGER,
    amount INTEGER NOT NULL,
    sort_order INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

INSERT INTO receipt_items_new (id, receipt_image_id, name, quantity, unit_price, amount, sort_order, created_at)
SELECT id, receipt_image_id, name, quantity, unit_price, amount, sort_order, created_at FROM receipt_items;

DROP TABLE receipt_items;

ALTER TABLE receipt_items_new RENAME TO receipt_items;

CREATE INDEX IF NOT EXISTS ix_receipt_items_receipt_image_id ON receipt_items(receipt_image_id)
