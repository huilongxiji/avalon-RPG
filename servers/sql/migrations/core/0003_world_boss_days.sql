-- 世界 BOSS 全服共用血量：每天一条，记录当天的生命上限、剩余生命和击杀者。
CREATE TABLE "world_boss_days" (
    "day" DATE NOT NULL PRIMARY KEY,
    "max_hp" BIGINT NOT NULL,
    "hp" BIGINT NOT NULL,
    "killer_id" VARCHAR(64),
    "killed_at" BIGINT NOT NULL DEFAULT 0
);
