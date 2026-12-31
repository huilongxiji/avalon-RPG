-- 内置商品只保存管理操作的覆盖值，未修改的单价继续跟随当前规则。
CREATE TABLE shop_products (
    id VARCHAR(32) PRIMARY KEY NOT NULL,
    prop_id INTEGER,
    price INTEGER CHECK (price > 0),
    stock INTEGER CHECK (stock >= 0),
    enabled INTEGER NOT NULL DEFAULT 1,
    deleted INTEGER NOT NULL DEFAULT 0,
    CHECK (prop_id IS NULL OR price IS NOT NULL)
);
CREATE UNIQUE INDEX shop_products_active_prop ON shop_products(prop_id)
    WHERE deleted = 0 AND prop_id IS NOT NULL;

-- 订单保存成交时的名称、单价和金额，不依赖会改变的商品或角色记录。
CREATE TABLE shop_orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    openid VARCHAR(64) NOT NULL,
    product_id VARCHAR(32) NOT NULL,
    name TEXT NOT NULL,
    currency VARCHAR(16) NOT NULL CHECK (currency IN ('coins', 'world_coins')),
    unit_price BIGINT NOT NULL CHECK (unit_price >= 0),
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    total_price BIGINT NOT NULL CHECK (total_price = quantity * unit_price),
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX shop_orders_player ON shop_orders(openid, id);
CREATE INDEX shop_orders_product ON shop_orders(product_id, id);
