-- 装备与系统商品共用订单，保留历史成交记录。
ALTER TABLE shop_orders ADD COLUMN source VARCHAR(8) NOT NULL DEFAULT 'legacy'
    CHECK (source IN ('player', 'system', 'legacy', 'catalog'));
ALTER TABLE shop_orders ADD COLUMN item_id INTEGER;
ALTER TABLE shop_orders ADD COLUMN seller_openid VARCHAR(64);
ALTER TABLE shop_orders ADD COLUMN enhance INTEGER NOT NULL DEFAULT 0;
ALTER TABLE shop_orders ADD COLUMN temper INTEGER NOT NULL DEFAULT 0;
ALTER TABLE shop_orders ADD COLUMN fee INTEGER NOT NULL DEFAULT 0;
ALTER TABLE shop_orders ADD COLUMN seller_gain INTEGER NOT NULL DEFAULT 0;
CREATE INDEX shop_orders_seller ON shop_orders(seller_openid, id);
