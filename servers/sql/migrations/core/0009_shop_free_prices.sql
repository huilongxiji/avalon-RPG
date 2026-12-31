-- 允许独立定价为零。保留内置商品跟随规则的 NULL、下架设置和已删除商品编号。
CREATE TABLE shop_products_new (
    id VARCHAR(32) PRIMARY KEY NOT NULL,
    prop_id INTEGER,
    price INTEGER CHECK (price IS NULL OR (typeof(price) = 'integer' AND price >= 0)),
    stock INTEGER CHECK (stock >= 0),
    enabled INTEGER NOT NULL DEFAULT 1,
    deleted INTEGER NOT NULL DEFAULT 0,
    CHECK (prop_id IS NULL OR price IS NOT NULL)
);
INSERT INTO shop_products_new (id, prop_id, price, stock, enabled, deleted)
SELECT id, prop_id, price, stock, enabled, deleted FROM shop_products;
DROP TABLE shop_products;
ALTER TABLE shop_products_new RENAME TO shop_products;
CREATE UNIQUE INDEX shop_products_active_prop ON shop_products(prop_id)
    WHERE deleted = 0 AND prop_id IS NOT NULL;
