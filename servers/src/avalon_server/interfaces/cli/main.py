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

    async def identity(
        self, command: str, username: str, password: str = "",
        *, openid: str | None = None, role: str = "",
    ) -> None:
        from ...domains.identity.repository import IdentityRepository
        from ...domains.identity.service import IdentityService

        database = Database(self.settings.data_dir)
        await database.open()
        try:
            service = IdentityService(IdentityRepository(), CoreUnitOfWork())
            if command == "create-admin":
                await service.create_admin(username, password, openid)
            elif command == "create-user":
                if not openid:
                    raise ValueError("创建用户需要玩家编号")
                await service.create_user(username, openid)
            elif command == "set-password":
                await service.maintenance_password(username, password)
            elif command == "bind-player" and openid:
                await service.bind_player(username, openid)
            elif command == "set-role":
                await service.set_player_role(username, role)
            else:
                raise ValueError("未知的账号操作")
            return None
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

    async def rule_patch(self, name: str) -> None:
        import json

        from ...domains.rules.editing import RuleEditor
        from ...domains.rules.patches import PATCHES
        from ...domains.rules.repository import RuleRepository
        from ...domains.rules.runtime import RuleRuntime
        from ...infrastructure.ids import ItemIdAllocator
        from ...infrastructure.models.rules import ItemRow

        patch = PATCHES.get(name)
        if patch is None:
            raise ValueError("没有这个规则补丁，可用：" + "、".join(PATCHES))
        database = Database(self.settings.data_dir)
        await database.open()
        try:
            uow = CoreUnitOfWork()
            repository = RuleRepository(uow)
            runtime = RuleRuntime(repository)
            uow.runtime = runtime
            await runtime.reload()
            manifest = json.loads((self.settings.rules_dir / "manifest.json").read_text())
            editor = RuleEditor(
                repository, runtime, uow,
                ItemIdAllocator(
                    self.settings.data_dir,
                    manifest["item_id_high_water"],
                    occupied=await ItemRow.all().distinct().values_list("item_id", flat=True),
                ),
            )
            async with uow.rules_transaction():
                (row, current, _) = await editor.active()
                (patched, categories, changed) = patch.apply(current)
                if not categories:
                    print(f"规则补丁 {name} 已经应用过，没有改动。")
                    return
                await editor.commit_live(
                    row, patched, categories, actor="maintenance", action="rule_patch",
                    target=f"规则补丁 {name}", after={"effects": changed},
                )
            print(f"已应用规则补丁 {name}：{patch.title}")
            print(f"改动内容：{'、'.join(changed)}。")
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
    commands.add_parser("migrate", help="应用数据库迁移，保留玩家数据")
    commands.add_parser("seed", help="仅为空规则库装入初始规则")
    commands.add_parser("hash-password", help="离线生成密码哈希，不连接数据库")
    for name, help_text in (
        ("create-admin", "创建管理员，可同时绑定玩家编号"),
        ("create-user", "创建普通用户并绑定玩家编号"),
        ("set-password", "重置账号密码并清理管理员登录"),
        ("bind-player", "为旧账号绑定玩家编号"),
        ("set-role", "按 user_openid 或可信 user_id 设置玩家权限"),
    ):
        command = commands.add_parser(name, help=help_text)
        command.add_argument("username", metavar="PLAYER_ID" if name == "set-role" else "USERNAME")
        if name in {"create-user", "bind-player"}:
            command.add_argument("openid", help="玩家编号")
        if name == "create-admin":
            command.add_argument("--openid", help="首次绑定的玩家编号，不能替换已有绑定")
        if name == "set-role":
            command.add_argument("role", choices=["user", "admin"])
    patch = commands.add_parser("apply-rule-patch", help="校验后将规则补丁直接应用到当前规则")
    patch.add_argument("name", help="补丁名，例如 2026-12-07-weapon-sets")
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
                elif args.command == "apply-rule-patch":
                    asyncio.run(maintenance.rule_patch(args.name))
                elif args.command in {"create-admin", "create-user", "set-password", "bind-player", "set-role"}:
                    password = ""
                    if args.command in {"create-admin", "set-password"}:
                        password = getpass.getpass("新密码（12～128 个字符）：")
                        if password != getpass.getpass("再次输入新密码："):
                            raise ValueError("两次密码不一致")
                    asyncio.run(maintenance.identity(
                        args.command, args.username, password, openid=getattr(args, "openid", None),
                        role=getattr(args, "role", ""),
                    ))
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
