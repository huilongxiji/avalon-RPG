-- NULL 表示系统货源。保留历史挂单、原卖家、外键级联和自增编号高水位。
ALTER TABLE market_listings RENAME COLUMN seller_id TO previous_seller_id;
ALTER TABLE market_listings ADD COLUMN seller_id VARCHAR(64) REFERENCES players(openid) ON DELETE CASCADE;
UPDATE market_listings SET seller_id = previous_seller_id;
ALTER TABLE market_listings DROP COLUMN previous_seller_id;
ALTER TABLE market_listings ADD COLUMN enabled INTEGER NOT NULL DEFAULT 1 CHECK(enabled IN (0, 1));
CREATE INDEX market_listings_seller ON market_listings(seller_id, id);
