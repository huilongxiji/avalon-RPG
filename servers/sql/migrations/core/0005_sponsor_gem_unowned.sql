-- 定制宝石可以先创建、之后再发放：归属玩家改为可空（还没发放时为空；玩家被删除时置空，宝石定义保留）。
CREATE TABLE "sponsor_gems_new" (
    "name" VARCHAR(128) NOT NULL PRIMARY KEY,
    "pity" INT NOT NULL,
    "stamina" INT NOT NULL,
    "boss" INT NOT NULL,
    "boss_fights" INT NOT NULL,
    "hidden_pct" INT NOT NULL,
    "drop_pct" INT NOT NULL,
    "coin_pct" INT NOT NULL,
    "exp_pct" INT NOT NULL,
    "chain" INT NOT NULL,
    "explore" INT NOT NULL,
    "bless" INT NOT NULL,
    "player_id" VARCHAR(64) REFERENCES "players" ("openid") ON DELETE SET NULL,
    "item_id" INT
) /* 定制宝石的功能开关与计数。 */;
INSERT INTO "sponsor_gems_new" ("name", "pity", "stamina", "boss", "boss_fights", "hidden_pct", "drop_pct",
    "coin_pct", "exp_pct", "chain", "explore", "bless", "player_id", "item_id")
SELECT "name", "pity", "stamina", "boss", "boss_fights", "hidden_pct", "drop_pct",
    "coin_pct", "exp_pct", "chain", "explore", "bless", "player_id", "item_id" FROM "sponsor_gems";
DROP TABLE "sponsor_gems";
ALTER TABLE "sponsor_gems_new" RENAME TO "sponsor_gems";
CREATE INDEX "idx_sponsor_gems_item_id" ON "sponsor_gems" ("item_id");
CREATE INDEX "idx_sponsor_gems_player_id" ON "sponsor_gems" ("player_id");
