"""Explicit database lifecycle and immutable, schema-only SQL migrations."""

from __future__ import annotations

import hashlib
import sqlite3
from pathlib import Path

from tortoise import Tortoise, connections


class MigrationError(RuntimeError):
    pass


class SchemaMigrator:
    def __init__(self, data_dir: Path, resources: Path) -> None:
        self.data_dir = data_dir
        self.resources = resources

    def apply(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        for database in ("core", "stats", "sim"):
            self._apply_database(database)

    def _apply_database(self, database: str) -> None:
        migrations = sorted((self.resources / database).glob("*.sql"))
        if not migrations:
            raise MigrationError(f"缺少表结构迁移文件：{database}")
        path = self.data_dir / ("sim/jobs.db" if database == "sim" else f"{database}.db")
        path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(path) as db:
            db.execute("PRAGMA foreign_keys = ON")
            tables = {
                row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")
            }
            if tables - {"sqlite_sequence"} and "schema_migrations" not in tables:
                raise MigrationError(
                    f"{path.name} 属于旧后端。请先运行 uv run app.py reset-data --confirm，将旧运行数据库备份后初始化新版；不会转换旧业务数据。"
                )
            db.execute(
                "CREATE TABLE IF NOT EXISTS schema_migrations (version TEXT PRIMARY KEY, checksum TEXT NOT NULL, applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)"
            )
            applied = {row[0] for row in db.execute("SELECT version FROM schema_migrations")}
            if applied - {migration.name for migration in migrations}:
                raise MigrationError(f"{database} 包含当前程序不认识的迁移版本，拒绝降级启动")
            for migration in migrations:
                sql = migration.read_text(encoding="utf-8")
                checksum = hashlib.sha256(sql.encode()).hexdigest()
                previous = db.execute(
                    "SELECT checksum FROM schema_migrations WHERE version=?", (migration.name,)
                ).fetchone()
                if previous:
                    if previous[0] != checksum:
                        raise MigrationError(f"迁移文件已被修改：{database}/{migration.name}")
                    continue
                # executescript would commit before the script; use an explicit transaction
                # containing both DDL and the migration receipt, and roll back on any failure.
                try:
                    db.executescript("BEGIN IMMEDIATE;\n" + sql)
                    db.execute(
                        "INSERT INTO schema_migrations(version, checksum) VALUES (?, ?)",
                        (migration.name, checksum),
                    )
                    db.commit()
                except BaseException:
                    db.rollback()
                    raise


class Database:
    def __init__(self, data_dir: Path) -> None:
        self.data_dir = data_dir
        self.opened = False
        self.context = None

    def configuration(self) -> dict:
        return {
            "connections": {
                name: f"sqlite://{self.data_dir / (name + '.db')}" for name in ("core", "stats")
            },
            "apps": {
                "core": {
                    "models": [
                        f"avalon_server.infrastructure.models.{name}"
                        for name in ("identity", "rules", "game")
                    ],
                    "default_connection": "core",
                },
                "stats": {
                    "models": ["avalon_server.infrastructure.models.stats"],
                    "default_connection": "stats",
                },
            },
            "use_tz": True,
            "timezone": "Asia/Seoul",
        }

    async def open(self) -> None:
        try:
            # Lifespan, HTTP and WebSocket scopes are sibling ASGI tasks. This is the
            # supported Tortoise/FastAPI binding for a single application per process.
            self.context = await Tortoise.init(
                config=self.configuration(), _enable_global_fallback=True
            )
            self.opened = True
            for name in ("core", "stats"):
                await connections.get(name).execute_script(
                    "PRAGMA journal_mode=WAL; PRAGMA foreign_keys=ON; PRAGMA busy_timeout=5000;"
                )
        except BaseException:
            await self.close()
            raise

    async def close(self) -> None:
        if self.context is not None:
            await self.context.close_connections()
            self.context = None
        self.opened = False

    async def health(self) -> dict[str, bool]:
        result = {}
        for name in ("core", "stats"):
            try:
                await connections.get(name).execute_query("SELECT 1")
                result[name] = True
            except Exception:
                result[name] = False
        return result
