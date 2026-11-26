-- Initial schema only. Never edit an applied migration.
CREATE TABLE "battle_log" (
    "id" INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
    "at" TIMESTAMP NOT NULL,
    "openid" VARCHAR(64) NOT NULL,
    "source" VARCHAR(16) NOT NULL,
    "dungeon_id" INT,
    "monster_id" VARCHAR(64) NOT NULL,
    "rules_version" INT,
    "won" INT NOT NULL,
    "rounds" INT NOT NULL,
    "player_damage" BIGINT NOT NULL,
    "foe_damage" BIGINT NOT NULL,
    "effects" JSON NOT NULL,
    "event_id" VARCHAR(64) UNIQUE,
    "operation_id" VARCHAR(64) NOT NULL,
    "day" DATE,
    "outcome" VARCHAR(16) NOT NULL
);
CREATE INDEX "idx_battle_log_at_00c6ab" ON "battle_log" ("at");
CREATE INDEX "idx_battle_log_openid_cf1e87" ON "battle_log" ("openid");
CREATE INDEX "idx_battle_log_operati_c34520" ON "battle_log" ("operation_id");
CREATE INDEX "idx_battle_log_day_93f143" ON "battle_log" ("day");
CREATE TABLE "daily_activity" (
    "id" INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
    "day" DATE NOT NULL,
    "openid" VARCHAR(64) NOT NULL,
    "checkin" INT NOT NULL,
    "challenges" INT NOT NULL,
    CONSTRAINT "uid_daily_activ_day_0e9a77" UNIQUE ("day", "openid")
);
CREATE INDEX "idx_daily_activ_day_694dba" ON "daily_activity" ("day");
CREATE TABLE "daily_summary" (
    "day" DATE NOT NULL PRIMARY KEY,
    "active_players" INT NOT NULL,
    "checkins" INT NOT NULL,
    "battles" INT NOT NULL,
    "data" JSON NOT NULL
);
CREATE TABLE "drop_log" (
    "id" INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
    "at" TIMESTAMP NOT NULL,
    "openid" VARCHAR(64) NOT NULL,
    "source" VARCHAR(32) NOT NULL,
    "item_name" VARCHAR(128) NOT NULL,
    "quantity" INT NOT NULL,
    "event_id" VARCHAR(64) UNIQUE,
    "operation_id" VARCHAR(64) NOT NULL,
    "day" DATE,
    "rules_version" INT,
    "dungeon_id" INT,
    "monster_id" VARCHAR(64) NOT NULL,
    "status" VARCHAR(16) NOT NULL
);
CREATE INDEX "idx_drop_log_at_dd4c6a" ON "drop_log" ("at");
CREATE INDEX "idx_drop_log_openid_a27e50" ON "drop_log" ("openid");
CREATE INDEX "idx_drop_log_operati_4679f4" ON "drop_log" ("operation_id");
CREATE INDEX "idx_drop_log_day_ccb23e" ON "drop_log" ("day");
CREATE TABLE "economy_log" (
    "id" INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
    "at" TIMESTAMP NOT NULL,
    "openid" VARCHAR(64) NOT NULL,
    "currency" VARCHAR(16) NOT NULL,
    "delta" BIGINT NOT NULL,
    "balance" BIGINT NOT NULL,
    "source" VARCHAR(32) NOT NULL,
    "event_id" VARCHAR(64) UNIQUE,
    "operation_id" VARCHAR(64) NOT NULL,
    "day" DATE,
    "actor" VARCHAR(64) NOT NULL,
    "rules_version" INT,
    "detail" JSON NOT NULL
);
CREATE INDEX "idx_economy_log_at_dd7399" ON "economy_log" ("at");
CREATE INDEX "idx_economy_log_openid_99875c" ON "economy_log" ("openid");
CREATE INDEX "idx_economy_log_operati_d1caf2" ON "economy_log" ("operation_id");
CREATE INDEX "idx_economy_log_day_e14b5a" ON "economy_log" ("day");
CREATE TABLE "stats_events" (
    "id" VARCHAR(64) NOT NULL PRIMARY KEY,
    "at" TIMESTAMP NOT NULL,
    "day" DATE NOT NULL,
    "kind" VARCHAR(16) NOT NULL,
    "operation_id" VARCHAR(64) NOT NULL
) /* 投递回执：同一个 outbox 事件至多计入一次。 */;
CREATE INDEX "idx_stats_event_at_afe8f8" ON "stats_events" ("at");
CREATE INDEX "idx_stats_event_day_f3ecd7" ON "stats_events" ("day");
CREATE INDEX "idx_stats_event_operati_f4805c" ON "stats_events" ("operation_id");
