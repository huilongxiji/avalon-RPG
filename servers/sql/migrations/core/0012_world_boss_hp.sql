-- 旧版测试血量为一万亿。只纠正当前生效版本的旧默认值，保留其余参数与自定义生命。
UPDATE settings
   SET value = json_set(value, '$.hp', 1200000)
 WHERE key = 'world_boss'
   AND version_id IN (SELECT id FROM rule_versions WHERE status = 'active')
   AND json_extract(value, '$.hp') = 1000000000000;

-- 与 GameContext.today() 使用同一服务器本地日期。此标记只对升级前的旧榜设置一次。
-- 已结算和零伤害记录直接清除。未发奖的榜单立即退出排行及血量计算，待原结算事务发奖后删除。
ALTER TABLE world_boss_damage ADD COLUMN clear_after_settle INT NOT NULL DEFAULT 0;
UPDATE world_boss_damage SET clear_after_settle = 1 WHERE day < date('now', 'localtime');
DELETE FROM world_boss_damage
 WHERE clear_after_settle = 1
   AND (damage <= 0 OR day IN (SELECT day FROM world_boss_settle WHERE done = 1));

-- 清掉异常历史后，今日上限回到生效规则的基础值。保留当日已扣血量，最低留 1 点由玩家击杀。
-- 已击杀的首领不复活，不修改击杀记录、排行榜、冷却和次数。
WITH base(initial_hp) AS (
    SELECT COALESCE((
        SELECT CAST(json_extract(value, '$.hp') AS INTEGER)
          FROM settings
         WHERE key = 'world_boss'
           AND version_id IN (SELECT id FROM rule_versions WHERE status = 'active')
    ), 1200000)
)
UPDATE world_boss_days
   SET max_hp = (SELECT initial_hp FROM base),
       hp = CASE WHEN hp <= 0 OR killer_id IS NOT NULL OR killed_at > 0 THEN 0
                 ELSE max(1, (SELECT initial_hp FROM base) - max(0, max_hp - hp)) END
 WHERE day = date('now', 'localtime');
