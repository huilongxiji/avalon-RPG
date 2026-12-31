-- 只变更当前生效的规则。等级加成在读取时计算，既有普通和特殊体力均保留。
UPDATE settings
SET value = 2000, description = '普通体力基础上限，每满 10 级增加 200 点'
WHERE key = 'stamina_cap'
  AND version_id = (SELECT MAX(id) FROM rule_versions WHERE status = 'active');

-- 普通装备使用 0～999999999。只移动当前生效的定制宝石及其在用引用。
-- 背包等表仍有旧引用时也避开这些目标编号，防止把现有资产并入另一件物品。
CREATE TEMP TABLE legacy_gem_ids (
    old_id INTEGER PRIMARY KEY,
    new_id INTEGER NOT NULL UNIQUE CHECK (new_id BETWEEN 1000000000 AND 2147483647),
    name TEXT NOT NULL UNIQUE
);
WITH occupied(last_id) AS (
    SELECT 999999999
    UNION ALL SELECT MAX(item_id) FROM items
    UNION ALL SELECT MAX(item_id) FROM equipped
    UNION ALL SELECT MAX(item_id) FROM inventory
    UNION ALL SELECT MAX(item_id) FROM market_listings
    UNION ALL SELECT MAX(item_id) FROM sponsor_gems
)
INSERT INTO legacy_gem_ids(old_id, new_id, name)
SELECT item_id, (SELECT MAX(last_id) FROM occupied) + ROW_NUMBER() OVER (ORDER BY item_id), name
FROM items
WHERE version_id = (SELECT MAX(id) FROM rule_versions WHERE status = 'active')
  AND sponsor = 1 AND slot = 'gem' AND item_id < 1000000000;

UPDATE inventory
SET item_id = (SELECT new_id FROM legacy_gem_ids WHERE old_id = inventory.item_id)
WHERE item_id IN (SELECT old_id FROM legacy_gem_ids);
UPDATE equipped
SET item_id = (SELECT new_id FROM legacy_gem_ids WHERE old_id = equipped.item_id)
WHERE item_id IN (SELECT old_id FROM legacy_gem_ids);
UPDATE market_listings
SET item_id = (SELECT new_id FROM legacy_gem_ids WHERE old_id = market_listings.item_id)
WHERE item_id IN (SELECT old_id FROM legacy_gem_ids);
UPDATE sponsor_gems
SET item_id = (SELECT new_id FROM legacy_gem_ids WHERE old_id = sponsor_gems.item_id)
WHERE item_id IN (SELECT old_id FROM legacy_gem_ids);
UPDATE sponsor_gems
SET item_id = (SELECT new_id FROM legacy_gem_ids WHERE name = sponsor_gems.name)
WHERE item_id IS NULL AND name IN (SELECT name FROM legacy_gem_ids);
UPDATE items
SET item_id = (SELECT new_id FROM legacy_gem_ids WHERE old_id = items.item_id)
WHERE version_id = (SELECT MAX(id) FROM rule_versions WHERE status = 'active')
  AND item_id IN (SELECT old_id FROM legacy_gem_ids);

-- 已完成的订单、审计及归档版本保留成交或记录时的编号。
DROP TABLE legacy_gem_ids;
