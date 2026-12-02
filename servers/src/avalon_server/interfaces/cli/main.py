"""Offline maintenance shares the runner's instance/database lock order."""

from __future__ import annotations

import argparse
import asyncio
import getpass
import sqlite3
import sys
from datetime import datetime, timezone

from avalon_contracts.errors import GameError

from ...application.runner import BackendRunner
from ...infrastructure.config import EnvironmentFile, Settings
from ...infrastructure.database import Database, MigrationError, SchemaMigrator
from ...infrastructure.locks import BackendBusy, MaintenanceLock
from ...infrastructure.unit_of_work import CoreUnitOfWork


class MaintenanceCommands:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.migrations = SchemaMigrator(settings.data_dir, settings.migrations_dir)

    async def identity(self, command: str, username: str, password: str) -> None:
        from ...domains.identity.repository import IdentityRepository
        from ...domains.identity.service import IdentityService

        database = Database(self.settings.data_dir)
        await database.open()
        try:
            service = IdentityService(IdentityRepository(), CoreUnitOfWork(), service_tokens={})
            if command == "create-admin":
                await service.create_superuser(username, password)
            else:
                await service.maintenance_password(username, password)
        finally:
            await database.close()

    async def seed(self) -> None:
        from ...domains.rules.repository import RuleRepository
        from ...domains.rules.seed import RuleSeed

        database = Database(self.settings.data_dir)
        await database.open()
        try:
            seed = RuleSeed(
                self.settings.rules_dir, RuleRepository(CoreUnitOfWork())
            )
            version = await seed.initialize()
            print(f"当前规则版本：{version}（已有规则不会被覆盖）")
        finally:
            await database.close()

    def reset(self) -> None:
        """Keep complete SQLite backups before discarding old testing databases."""
        data = self.settings.data_dir
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%fZ")
        backup = data / "backups" / f"before-unified-reset-{stamp}"
        existing = [
            data / relative
            for relative in ("core.db", "stats.db", "sim/jobs.db")
            if (data / relative).exists()
        ]
        # All backups must succeed before removing any database.
        for path in existing:
            target = backup / path.relative_to(data)
            target.parent.mkdir(parents=True, exist_ok=True)
            with (
                sqlite3.connect(f"file:{path}?mode=ro", uri=True) as source,
                sqlite3.connect(target) as dest,
            ):
                source.backup(dest)
                if dest.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    raise MigrationError(f"备份校验失败：{path.name}")
        for path in existing:
            for suffix in ("", "-wal", "-shm"):
                path.with_name(path.name + suffix).unlink(missing_ok=True)
        self.migrations.apply()
        asyncio.run(self.seed())
        print(f"新版运行数据库已初始化，旧数据备份：{backup}")


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(description="阿瓦隆独立后端（不启动其他组件）")
    result.add_argument("--reload", action="store_true", help="只重载后端 Python 源码")
    commands = result.add_subparsers(dest="command")
    commands.add_parser("serve", help="启动后端")
    commands.add_parser("migrate", help="应用表结构迁移，不转换旧业务数据")
    commands.add_parser("seed", help="仅为空规则库装入初始规则")
    commands.add_parser("hash-password", help="离线生成密码哈希，不连接数据库")
    for name, help_text in (
        ("create-admin", "离线创建网站超级管理员"),
        ("set-password", "离线重置网站密码并撤销会话"),
    ):
        command = commands.add_parser(name, help=help_text)
        command.add_argument("username")
    reset = commands.add_parser("reset-data", help="备份后清空新版运行数据库，重新装入初始规则")
    reset.add_argument("--confirm", action="store_true", required=True, help="确认重置测试数据")
    return result


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        if args.command == "hash-password":
            from ...domains.identity.passwords import hash_password

            password = getpass.getpass("新密码（12～128 个字符）：")
            if password != getpass.getpass("再次输入新密码："):
                raise ValueError("两次密码不一致")
            print(hash_password(password))
            return 0
        from pathlib import Path

        server_dir = Path(__file__).resolve().parents[4]
        EnvironmentFile(server_dir).prepare()
        settings = Settings.load(server_dir.parent, server_dir=server_dir)
        if args.command in (None, "serve"):
            return BackendRunner(settings).run(reload=args.reload)
        if args.reload:
            raise ValueError("--reload 只用于启动后端")
        maintenance = MaintenanceCommands(settings)
        with MaintenanceLock(settings.data_dir):
            if args.command == "reset-data":
                maintenance.reset()
            else:
                maintenance.migrations.apply()
                if args.command == "seed":
                    asyncio.run(maintenance.seed())
                elif args.command in {"create-admin", "set-password"}:
                    password = getpass.getpass("新密码（12～128 个字符）：")
                    if password != getpass.getpass("再次输入新密码："):
                        raise ValueError("两次密码不一致")
                    asyncio.run(maintenance.identity(args.command, args.username, password))
                    print("账号操作完成。")
                else:
                    print("数据库表结构已更新。")
        return 0
    except (BackendBusy, MigrationError, GameError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
