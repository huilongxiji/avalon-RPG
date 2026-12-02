-- Initial schema only. Never edit an applied migration.
CREATE TABLE "admin_users" (
    "id" INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
    "username" VARCHAR(64) NOT NULL UNIQUE,
    "password_hash" VARCHAR(256) NOT NULL,
    "role" VARCHAR(16) NOT NULL,
    "disabled" INT NOT NULL,
    "created_at" TIMESTAMP NOT NULL,
    "last_login_at" TIMESTAMP
);
CREATE TABLE "audit_log" (
    "id" INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
    "at" TIMESTAMP NOT NULL,
    "actor" VARCHAR(64) NOT NULL,
    "action" VARCHAR(64) NOT NULL,
    "target" VARCHAR(256) NOT NULL,
    "detail" JSON NOT NULL,
    "ip" VARCHAR(64) NOT NULL
) /* 管理操作审计：只追加，不修改。 */;
CREATE INDEX "idx_audit_log_at_63718d" ON "audit_log" ("at");
CREATE TABLE "service_tokens" (
    "id" INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
    "name" VARCHAR(64) NOT NULL UNIQUE,
    "token_hash" VARCHAR(64) NOT NULL UNIQUE,
    "scopes" JSON NOT NULL,
    "revoked" INT NOT NULL,
    "created_at" TIMESTAMP NOT NULL
) /* 服务令牌：bot 前端、模拟器调用 API 时使用。 */;
CREATE TABLE "web_sessions" (
    "id" INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
    "token_hash" VARCHAR(64) NOT NULL UNIQUE,
    "credential_version" VARCHAR(64) NOT NULL,
    "expires_at" TIMESTAMP NOT NULL,
    "created_at" TIMESTAMP NOT NULL,
    "user_id" INT NOT NULL REFERENCES "admin_users" ("id") ON DELETE CASCADE
) /* 网站会话：只存令牌哈希；账号由 SQL 手动入库，运行时不创建账号。 */;
CREATE INDEX "idx_web_session_expires_1a4c9b" ON "web_sessions" ("expires_at");
CREATE TABLE "rule_versions" (
    "id" INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
    "status" VARCHAR(16) NOT NULL,
    "note" TEXT NOT NULL,
    "created_by" VARCHAR(64) NOT NULL,
    "created_at" TIMESTAMP NOT NULL,
    "activated_at" TIMESTAMP,
    "parent_id" INT REFERENCES "rule_versions" ("id") ON DELETE SET NULL
);
CREATE INDEX "idx_rule_versio_status_2e83c8" ON "rule_versions" ("status");
CREATE TABLE "dungeons" (
    "id" INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
    "dungeon_id" INT NOT NULL,
    "name" VARCHAR(128) NOT NULL,
    "stamina" INT NOT NULL,
    "hidden_id" VARCHAR(64) NOT NULL,
    "hidden_rate" INT NOT NULL,
    "encounters" JSON NOT NULL,
    "version_id" INT NOT NULL REFERENCES "rule_versions" ("id") ON DELETE CASCADE,
    CONSTRAINT "uid_dungeons_version_286a93" UNIQUE ("version_id", "dungeon_id")
);
CREATE TABLE "effects" (
    "id" INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
    "effect_id" VARCHAR(64) NOT NULL,
    "name" VARCHAR(128) NOT NULL,
    "data" JSON NOT NULL,
    "version_id" INT NOT NULL REFERENCES "rule_versions" ("id") ON DELETE CASCADE,
    CONSTRAINT "uid_effects_version_e87419" UNIQUE ("version_id", "effect_id")
);
CREATE TABLE "formulas" (
    "id" INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
    "name" VARCHAR(64) NOT NULL,
    "title" VARCHAR(64),
    "expr" TEXT NOT NULL,
    "params" JSON NOT NULL,
    "description" TEXT NOT NULL,
    "version_id" INT NOT NULL REFERENCES "rule_versions" ("id") ON DELETE CASCADE,
    CONSTRAINT "uid_formulas_version_9bfe7c" UNIQUE ("version_id", "name")
);
CREATE TABLE "items" (
    "id" INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
    "item_id" INT NOT NULL,
    "name" VARCHAR(128) NOT NULL,
    "slot" VARCHAR(16) NOT NULL,
    "price" INT NOT NULL,
    "stats" JSON NOT NULL,
    "damage_type" VARCHAR(16),
    "sets" JSON NOT NULL,
    "effects" JSON NOT NULL,
    "sponsor" INT NOT NULL,
    "version_id" INT NOT NULL REFERENCES "rule_versions" ("id") ON DELETE CASCADE,
    CONSTRAINT "uid_items_version_b30144" UNIQUE ("version_id", "item_id"),
    CONSTRAINT "uid_items_version_cdc058" UNIQUE ("version_id", "name")
);
CREATE TABLE "item_sets" (
    "id" INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
    "name" VARCHAR(128) NOT NULL,
    "tiers" JSON NOT NULL,
    "version_id" INT NOT NULL REFERENCES "rule_versions" ("id") ON DELETE CASCADE,
    CONSTRAINT "uid_item_sets_version_6b2fff" UNIQUE ("version_id", "name")
);
CREATE TABLE "monsters" (
    "id" INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
    "monster_id" VARCHAR(64) NOT NULL,
    "name" VARCHAR(128) NOT NULL,
    "kind" VARCHAR(16) NOT NULL,
    "level" INT NOT NULL,
    "no" INT,
    "stats" JSON NOT NULL,
    "coins" INT NOT NULL,
    "exp" INT NOT NULL,
    "rewards" JSON NOT NULL,
    "prop_rewards" JSON NOT NULL,
    "info_rewards" JSON NOT NULL,
    "effects" JSON NOT NULL,
    "version_id" INT NOT NULL REFERENCES "rule_versions" ("id") ON DELETE CASCADE,
    CONSTRAINT "uid_monsters_version_551093" UNIQUE ("version_id", "monster_id")
);
CREATE TABLE "prop_recipes" (
    "id" INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
    "recipe_id" INT NOT NULL,
    "output" VARCHAR(128) NOT NULL,
    "quantity" INT NOT NULL,
    "inputs" JSON NOT NULL,
    "version_id" INT NOT NULL REFERENCES "rule_versions" ("id") ON DELETE CASCADE,
    CONSTRAINT "uid_prop_recipe_version_d4d8fb" UNIQUE ("version_id", "recipe_id")
);
CREATE TABLE "props" (
    "id" INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
    "prop_id" INT NOT NULL,
    "name" VARCHAR(128) NOT NULL,
    "category" VARCHAR(32) NOT NULL,
    "effect" VARCHAR(64) NOT NULL,
    "amount" INT NOT NULL,
    "blurb" TEXT NOT NULL,
    "dungeon" VARCHAR(128) NOT NULL,
    "value" INT NOT NULL,
    "version_id" INT NOT NULL REFERENCES "rule_versions" ("id") ON DELETE CASCADE,
    CONSTRAINT "uid_props_version_c77dca" UNIQUE ("version_id", "prop_id"),
    CONSTRAINT "uid_props_version_bb665c" UNIQUE ("version_id", "name")
);
CREATE TABLE "recipes" (
    "id" INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
    "recipe_id" INT NOT NULL,
    "output" VARCHAR(128) NOT NULL,
    "quantity" INT NOT NULL,
    "inputs" JSON NOT NULL,
    "version_id" INT NOT NULL REFERENCES "rule_versions" ("id") ON DELETE CASCADE,
    CONSTRAINT "uid_recipes_version_950b2f" UNIQUE ("version_id", "recipe_id")
);
CREATE TABLE "rule_audit" (
    "id" INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
    "actor" VARCHAR(64) NOT NULL,
    "action" VARCHAR(32) NOT NULL,
    "target" VARCHAR(128) NOT NULL,
    "before" JSON,
    "after" JSON,
    "created_at" TIMESTAMP NOT NULL,
    "version_id" INT REFERENCES "rule_versions" ("id") ON DELETE SET NULL
) /* 规则改动审计：只追加，不修改。 */;
CREATE TABLE "settings" (
    "id" INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
    "key" VARCHAR(64) NOT NULL,
    "value" JSON NOT NULL,
    "description" TEXT NOT NULL,
    "version_id" INT NOT NULL REFERENCES "rule_versions" ("id") ON DELETE CASCADE,
    CONSTRAINT "uid_settings_version_387bf3" UNIQUE ("version_id", "key")
);
CREATE TABLE "stack_defs" (
    "id" INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
    "key" VARCHAR(64) NOT NULL,
    "name" VARCHAR(64) NOT NULL,
    "owner" VARCHAR(8) NOT NULL,
    "max" INT,
    "max_stat" VARCHAR(64),
    "carry" INT NOT NULL,
    "boss_immune" INT NOT NULL,
    "version_id" INT NOT NULL REFERENCES "rule_versions" ("id") ON DELETE CASCADE,
    CONSTRAINT "uid_stack_defs_version_e911f2" UNIQUE ("version_id", "key")
);
CREATE TABLE "stat_defs" (
    "id" INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
    "key" VARCHAR(64) NOT NULL,
    "name" VARCHAR(64) NOT NULL,
    "default" REAL NOT NULL,
    "min" REAL,
    "max" REAL,
    "merge" VARCHAR(16) NOT NULL,
    "percent" INT NOT NULL,
    "show" INT NOT NULL,
    "version_id" INT NOT NULL REFERENCES "rule_versions" ("id") ON DELETE CASCADE,
    CONSTRAINT "uid_stat_defs_version_5f7da6" UNIQUE ("version_id", "key")
);
CREATE TABLE "accounts" (
    "openid" VARCHAR(64) NOT NULL PRIMARY KEY,
    "user_id" VARCHAR(64) NOT NULL,
    "name" VARCHAR(128) NOT NULL,
    "created_at" TIMESTAMP NOT NULL
) /* 账号登记：QQ 用户编号与昵称（角色建立之前就可能有记录，所以不连角色表）。 */;
CREATE INDEX "idx_accounts_user_id_95f77e" ON "accounts" ("user_id");
CREATE TABLE "checkin_daily" (
    "day" DATE NOT NULL PRIMARY KEY,
    "count" INT NOT NULL
);
CREATE TABLE "command_receipts" (
    "key" VARCHAR(64) NOT NULL PRIMARY KEY,
    "fingerprint" VARCHAR(64) NOT NULL,
    "result" JSON NOT NULL,
    "created_at" TIMESTAMP NOT NULL
) /* 请求重放回执，与游戏修改同事务提交；重复消息不会重复扣费或发奖。 */;
CREATE INDEX "idx_command_rec_created_753dee" ON "command_receipts" ("created_at");
CREATE TABLE "game_audit" (
    "id" INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
    "actor" VARCHAR(64) NOT NULL,
    "action" VARCHAR(64) NOT NULL,
    "detail" JSON NOT NULL,
    "created_at" TIMESTAMP NOT NULL
) /* 超管游戏操作审计，与存档修改一起提交。 */;
CREATE TABLE "known_groups" (
    "group_id" INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL
);
CREATE TABLE "players" (
    "openid" VARCHAR(64) NOT NULL PRIMARY KEY,
    "level" INT NOT NULL,
    "exp" INT NOT NULL,
    "hp" INT NOT NULL,
    "atk" INT NOT NULL,
    "defense" INT NOT NULL,
    "agi" INT NOT NULL,
    "mp" INT NOT NULL,
    "penetration" INT NOT NULL,
    "stamina" INT NOT NULL,
    "special_stamina" INT NOT NULL,
    "created_at" TIMESTAMP NOT NULL
);
CREATE TABLE "bag_expands" (
    "id" INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
    "gem_name" VARCHAR(128) NOT NULL,
    "player_id" VARCHAR(64) NOT NULL REFERENCES "players" ("openid") ON DELETE CASCADE,
    CONSTRAINT "uid_bag_expands_player__bc953e" UNIQUE ("player_id", "gem_name")
);
CREATE TABLE "checkins" (
    "count" INT NOT NULL,
    "last_date" DATE,
    "streak" INT NOT NULL,
    "owed" INT NOT NULL,
    "saved_streak" INT NOT NULL,
    "break_owed" INT NOT NULL,
    "player_id" VARCHAR(64) NOT NULL PRIMARY KEY REFERENCES "players" ("openid") ON DELETE CASCADE
);
CREATE TABLE "easter_redeems" (
    "id" INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
    "code" VARCHAR(64) NOT NULL,
    "player_id" VARCHAR(64) NOT NULL REFERENCES "players" ("openid") ON DELETE CASCADE,
    CONSTRAINT "uid_easter_rede_code_1f93b6" UNIQUE ("code", "player_id")
);
CREATE TABLE "equipped" (
    "id" INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
    "slot" VARCHAR(16) NOT NULL,
    "item_id" INT,
    "enhance" INT NOT NULL,
    "temper" INT NOT NULL,
    "player_id" VARCHAR(64) NOT NULL REFERENCES "players" ("openid") ON DELETE CASCADE,
    CONSTRAINT "uid_equipped_player__50fbed" UNIQUE ("player_id", "slot")
);
CREATE TABLE "inventory" (
    "id" INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
    "item_id" INT NOT NULL,
    "enhance" INT NOT NULL,
    "temper" INT NOT NULL,
    "quantity" INT NOT NULL,
    "acquired_at" TIMESTAMP NOT NULL,
    "player_id" VARCHAR(64) NOT NULL REFERENCES "players" ("openid") ON DELETE CASCADE,
    CONSTRAINT "uid_inventory_player__844909" UNIQUE ("player_id", "item_id", "enhance", "temper")
);
CREATE TABLE "last_challenges" (
    "dungeon_id" INT NOT NULL,
    "monster_id" VARCHAR(64) NOT NULL,
    "player_id" VARCHAR(64) NOT NULL PRIMARY KEY REFERENCES "players" ("openid") ON DELETE CASCADE
);
CREATE TABLE "market_listings" (
    "id" INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
    "item_id" INT NOT NULL,
    "quantity" INT NOT NULL,
    "unit_price" BIGINT NOT NULL,
    "enhance" INT NOT NULL,
    "temper" INT NOT NULL,
    "created_at" TIMESTAMP NOT NULL,
    "seller_id" VARCHAR(64) NOT NULL REFERENCES "players" ("openid") ON DELETE CASCADE
);
CREATE TABLE "market_weekly" (
    "id" INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
    "week" VARCHAR(16) NOT NULL,
    "used" INT NOT NULL,
    "player_id" VARCHAR(64) NOT NULL REFERENCES "players" ("openid") ON DELETE CASCADE,
    CONSTRAINT "uid_market_week_player__dc2238" UNIQUE ("player_id", "week")
);
CREATE TABLE "pity" (
    "value" INT NOT NULL,
    "player_id" VARCHAR(64) NOT NULL PRIMARY KEY REFERENCES "players" ("openid") ON DELETE CASCADE
) /* 保底值：全副本共用一个。 */;
CREATE TABLE "prop_buffs" (
    "id" INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
    "effect" VARCHAR(64) NOT NULL,
    "amount" INT NOT NULL,
    "note" VARCHAR(128) NOT NULL,
    "player_id" VARCHAR(64) NOT NULL REFERENCES "players" ("openid") ON DELETE CASCADE,
    CONSTRAINT "uid_prop_buffs_player__d1ddda" UNIQUE ("player_id", "effect")
) /* 已使用、等待下次强化或副本挑战消耗的符咒。 */;
CREATE TABLE "redeem_codes" (
    "code" VARCHAR(64) NOT NULL PRIMARY KEY,
    "prop_id" INT NOT NULL,
    "quantity" INT NOT NULL,
    "used" INT NOT NULL
);
CREATE TABLE "sponsor_cards" (
    "id" INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
    "kind" VARCHAR(16) NOT NULL,
    "expires_on" DATE NOT NULL,
    "player_id" VARCHAR(64) NOT NULL REFERENCES "players" ("openid") ON DELETE CASCADE,
    CONSTRAINT "uid_sponsor_car_player__52a530" UNIQUE ("player_id", "kind")
);
CREATE TABLE "sponsor_gems" (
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
    "player_id" VARCHAR(64) NOT NULL REFERENCES "players" ("openid") ON DELETE CASCADE
) /* 定制宝石的功能开关与计数。 */;
CREATE TABLE "stats_outbox" (
    "id" VARCHAR(64) NOT NULL PRIMARY KEY,
    "payload" JSON NOT NULL,
    "created_at" TIMESTAMP NOT NULL
) /* 与存档修改同事务提交，统计库确认写入后删除；进程重启后可继续投递。 */;
CREATE INDEX "idx_stats_outbo_created_4fa7b7" ON "stats_outbox" ("created_at");
CREATE TABLE "tower_daily" (
    "id" INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
    "day" DATE NOT NULL,
    "used" INT NOT NULL,
    "paid" INT NOT NULL,
    "bonus_free" INT NOT NULL,
    "player_id" VARCHAR(64) NOT NULL REFERENCES "players" ("openid") ON DELETE CASCADE,
    CONSTRAINT "uid_tower_daily_player__c9e3ad" UNIQUE ("player_id", "day")
);
CREATE TABLE "user_bindings" (
    "id" INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
    "platform" VARCHAR(32) NOT NULL,
    "account" VARCHAR(128) NOT NULL,
    "player_id" VARCHAR(64) NOT NULL REFERENCES "players" ("openid") ON DELETE CASCADE,
    CONSTRAINT "uid_user_bindin_platfor_bc1809" UNIQUE ("platform", "account")
) /* 预留：以后安卓软件的账号与 QQ 角色绑定。 */;
CREATE TABLE "wallets" (
    "coins" BIGINT NOT NULL,
    "world_coins" BIGINT NOT NULL,
    "bank" BIGINT NOT NULL,
    "player_id" VARCHAR(64) NOT NULL PRIMARY KEY REFERENCES "players" ("openid") ON DELETE CASCADE
);
CREATE TABLE "warehouse" (
    "id" INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
    "prop_id" INT NOT NULL,
    "quantity" INT NOT NULL,
    "slot" INT NOT NULL,
    "player_id" VARCHAR(64) NOT NULL REFERENCES "players" ("openid") ON DELETE CASCADE,
    CONSTRAINT "uid_warehouse_player__32b7af" UNIQUE ("player_id", "prop_id")
);
CREATE TABLE "world_boss_daily" (
    "id" INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
    "day" DATE NOT NULL,
    "used" INT NOT NULL,
    "last_time" BIGINT NOT NULL,
    "player_id" VARCHAR(64) NOT NULL REFERENCES "players" ("openid") ON DELETE CASCADE,
    CONSTRAINT "uid_world_boss__player__b29221" UNIQUE ("player_id", "day")
);
CREATE TABLE "world_boss_damage" (
    "id" INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
    "day" DATE NOT NULL,
    "damage" BIGINT NOT NULL,
    "player_id" VARCHAR(64) NOT NULL REFERENCES "players" ("openid") ON DELETE CASCADE,
    CONSTRAINT "uid_world_boss__player__d94f58" UNIQUE ("player_id", "day")
);
CREATE INDEX "idx_world_boss__day_d068a5" ON "world_boss_damage" ("day");
CREATE TABLE "world_boss_settle" (
    "day" DATE NOT NULL PRIMARY KEY,
    "done" INT NOT NULL
);
