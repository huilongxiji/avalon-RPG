-- 世界币商城的副本经验加成：每位玩家累计购买次数。
CREATE TABLE "shop_exp_bonus" (
    "bought" INT NOT NULL DEFAULT 0,
    "player_id" VARCHAR(64) NOT NULL PRIMARY KEY REFERENCES "players" ("openid") ON DELETE CASCADE
);
-- 爬塔待选装备：一个副本掉了多件装备时只能带出 1 件，玩家选之前先记在这里。
CREATE TABLE "tower_picks" (
    "id" INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
    "dungeon_id" INT NOT NULL,
    "dungeon_name" VARCHAR(128) NOT NULL,
    "items" JSON NOT NULL,
    "created_at" TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "player_id" VARCHAR(64) NOT NULL REFERENCES "players" ("openid") ON DELETE CASCADE,
    CONSTRAINT "uid_tower_picks_player_dungeon" UNIQUE ("player_id", "dungeon_id")
);
