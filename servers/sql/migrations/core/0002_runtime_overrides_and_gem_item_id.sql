-- Persist runtime overrides (festival drops & forced boss/hidden) and link sponsor gems to item_id.
ALTER TABLE "sponsor_gems" ADD COLUMN "item_id" INT;
CREATE INDEX "idx_sponsor_gems_item_id" ON "sponsor_gems" ("item_id");

CREATE TABLE "runtime_overrides" (
    "key" VARCHAR(128) NOT NULL PRIMARY KEY,
    "value" JSON NOT NULL,
    "updated_at" TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);
