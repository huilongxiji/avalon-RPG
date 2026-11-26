"""Short-lived commands for a detached, per-project component supervisor."""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import sys
import time
from pathlib import Path

from . import control
from .config import ServicePlanner, dependency_closure, targets
from .daemon import DaemonClient, Orchestrator
from .journal import StateJournal
from .logs import LogStore
from .recovery import recover

LABELS = {
    "starting": "启动中",
    "running": "运行中",
    "external": "外部实例",
    "stopped": "已停止",
    "stopping": "停止中",
    "restarting": "恢复中",
    "unhealthy": "健康异常",
    "offline": "断线",
    "unavailable": "配置待完善",
    "needs_config": "等待配置",
    "unsupervised": "缺少监护",
    "waiting": "等待依赖",
    "backoff": "退避等待",
    "ready": "配置就绪",
}


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(
        description="后台管理 servers、nonebot、goqbot、web；每个组件独立日志"
    )
    result.add_argument("--check", action="store_true", help="只读检查配置，与 check 相同")
    result.add_argument(
        "--reload",
        nargs="*",
        dest="global_reload",
        metavar="组件",
        help="启动时开启开发重载，默认 servers",
    )
    commands = result.add_subparsers(dest="action")
    for action, description in (
        ("start", "后台启动指定组件及依赖"),
        ("restart", "仅重启指定组件"),
        ("stop", "停止指定组件并保持停止"),
        ("status", "查询组件状态"),
        ("check", "只读检查指定组件及依赖配置"),
        ("run", "前台运行监护，组件仍写独立日志"),
    ):
        command = commands.add_parser(action, help=description)
        command.add_argument(
            "targets",
            nargs="*",
            metavar="组件",
            help="servers / nonebot / goqbot / web / all；默认 all",
        )
        if action in {"start", "restart"}:
            command.add_argument("--wait", action="store_true", help="等待指定组件就绪")
            command.add_argument("--timeout", type=float, default=120)
            command.add_argument(
                "--reload",
                nargs="*",
                dest="watch",
                metavar="组件",
                help="开启指定组件重载；留空时使用本次目标，all 使用 servers/nonebot",
            )
        elif action == "stop":
            command.add_argument("--timeout", type=float, default=45)
        if action in {"status", "check"}:
            command.add_argument("--json", action="store_true")
    command = commands.add_parser("reload", help="开启或关闭指定组件开发重载")
    command.add_argument("targets", nargs="+", metavar="组件")
    command.add_argument("--off", action="store_true")
    command = commands.add_parser("down", help="停止本项目拥有的组件并关闭后台监护")
    command.add_argument("--timeout", type=float, default=90)
    command = commands.add_parser("logs", help="单独查看组件日志；Ctrl+C 只退出查看")
    command.add_argument(
        "component",
        nargs="?",
        default="launcher",
        choices=["launcher", "servers", "backend", "nonebot", "goqbot", "web"],
    )
    command.add_argument("--lines", "-n", type=int, default=100)
    command.add_argument("--follow", "-f", action="store_true")
    internal = commands.add_parser("_serve", help=argparse.SUPPRESS)
    internal.add_argument("--initial-action", choices=["start", "restart"], default="start")
    internal.add_argument("--targets", nargs="+", default=["all"])
    internal.add_argument("--watch", nargs="*", default=None)
    return result


def print_states(result: dict) -> None:
    print(f"{'组件':<12}{'状态':<10}{'PID':<10}{'重启':<7}{'重载':<7}说明")
    for row in result.get("states", []):
        status = LABELS.get(row.get("status"), row.get("status", "未知"))
        print(
            f"{row['key']:<12}{status:<10}{str(row.get('pid') or '—'):<10}"
            f"{row.get('restarts', 0):<7}{'开' if row.get('reload') else '关':<7}{row.get('message', '')}"
        )


class LauncherCLI:
    def __init__(self, root: Path):
        self.root = root.resolve()
        self.client = DaemonClient(self.root)

    def offline_states(self, selected: list[str]) -> dict:
        services, _ = ServicePlanner(self.root).plan()
        journal = StateJournal(self.root).load()
        rows = []
        for service in services:
            if "all" not in selected and service.key not in selected:
                continue
            record = journal.get(service.key, {})
            restored = recover(service, record) if record else None
            running = restored is not None and restored.current is not None
            uncertain = restored is not None and restored.uncertain
            reason = (
                restored.message
                if uncertain
                else "进程仍存活，后台监护未运行；重新 start 可恢复监护"
                if running
                else service.unavailable_reason or "后台监护未运行；组件未启动"
            )
            rows.append(
                {
                    "key": service.key,
                    "name": service.name,
                    "status": "unhealthy"
                    if uncertain
                    else "unsupervised"
                    if running
                    else "stopped",
                    "pid": restored.current.pid if running else None,
                    "desired": "running" if record.get("desired") else "stopped",
                    "owned": bool(restored and restored.owned),
                    "reload": record.get("reload", False),
                    "restarts": record.get("restarts", 0),
                    "message": reason,
                    "log": str(LogStore(self.root).path(service.key)),
                }
            )
        return {"ok": True, "manager_running": False, "states": rows}

    def check(self, selected: list[str], as_json: bool) -> int:
        services, _ = ServicePlanner(self.root).plan()
        required = dependency_closure(services, selected)
        states = []
        for service in services:
            if service.key not in required:
                continue
            status, message = "ready", "入口、配置和命令可用"
            if service.unavailable_reason:
                status, message = "unavailable", service.unavailable_reason
            elif service.setup_required:
                status, message = (
                    "needs_config",
                    "首次启动由 goqbot 生成配置，填写后重新 start goqbot",
                )
            states.append(
                {
                    "key": service.key,
                    "name": service.name,
                    "status": status,
                    "message": message,
                    "log": str(LogStore(self.root).path(service.key)),
                }
            )
        result = {"ok": all(row["status"] == "ready" for row in states), "states": states}
        print(json.dumps(result, ensure_ascii=False, indent=2)) if as_json else print_states(result)
        return 0 if result["ok"] else 1

    def wait(self, action: str, selected: list[str], timeout: float) -> dict:
        deadline = time.monotonic() + timeout
        while True:
            result = control.request(
                self.root, {"action": "status", "targets": selected}, timeout=5
            )
            rows = result.get("states", [])
            if action == "stop":
                done = all(
                    row["desired"] == "stopped"
                    and row["status"] == "stopped"
                    and not row.get("pending")
                    for row in rows
                )
            else:
                done = all(
                    row["desired"] == "running"
                    and row["status"] in {"running", "external"}
                    and not row.get("pending")
                    for row in rows
                )
            if done:
                return result
            if any(row["status"] in {"unavailable", "needs_config"} for row in rows):
                return {**result, "ok": False, "error": "组件需要补充配置，详情见状态和对应日志"}
            if time.monotonic() >= deadline:
                return {
                    **result,
                    "ok": False,
                    "error": "等待超时；后台监护仍在运行，请查看对应组件日志",
                }
            time.sleep(0.25)

    def execute(self, args) -> int:
        action = "check" if args.check else args.action or "start"
        if args.global_reload is not None and action not in {"start", "run"}:
            raise ValueError("启动选项 --reload 只能与默认启动/start/run 一起使用")
        if action == "logs":
            if not 1 <= args.lines <= 10000:
                raise ValueError("日志行数须在 1～10000 之间")
            LogStore(self.root).show(
                "servers" if args.component == "backend" else args.component,
                lines=args.lines,
                follow=args.follow,
            )
            return 0
        selected = targets(getattr(args, "targets", None), reload=action == "reload")
        if action == "check":
            return self.check(selected, getattr(args, "json", False))
        watch_values = getattr(args, "watch", None)
        if watch_values == [] and action in {"start", "restart"}:
            watch_values = ["servers", "nonebot"] if selected == ["all"] else selected
        if watch_values is None:
            watch_values = args.global_reload
        watch = (
            targets(watch_values or ["servers"], reload=True) if watch_values is not None else []
        )
        timeout = getattr(args, "timeout", 120)
        if not math.isfinite(timeout) or not 0 < timeout < 86400:
            raise ValueError("timeout 必须为大于 0 且小于 86400 的秒数")
        if action in {"_serve", "run"}:
            with control.InstanceLock(self.root):
                return asyncio.run(
                    Orchestrator(self.root).serve(
                        args.initial_action if action == "_serve" else "start", selected, watch
                    )
                )
        info = self.client.info()
        legacy = info is not None and "background-v2" not in info.get("capabilities", [])
        if action == "status":
            if info is None:
                result = self.offline_states(selected)
            else:
                queried = (
                    ["backend" if key == "servers" else key for key in selected]
                    if legacy
                    else selected
                )
                result = control.request(self.root, {"action": "status", "targets": queried})
                result["manager_running"] = True
                result["manager_pid"] = info["pid"]
                if legacy:
                    result["message"] = "旧版监护仍在运行；先执行 down，再 start 切换新版"
            if getattr(args, "json", False):
                print(json.dumps(result, ensure_ascii=False, indent=2))
            else:
                if result.get("message"):
                    print(result["message"])
                print_states(result)
            return 0
        if legacy and action not in {"down", "stop"}:
            raise control.ControlError(
                "旧版监护仍在运行；请先 uv run main.py down，再启动新版后台监护"
            )
        if action in {"stop", "down"} and info is None:
            with control.InstanceLock(self.root):
                result = asyncio.run(
                    Orchestrator(self.root).supervisor.stop_offline(
                        selected if action == "stop" else ["all"], owned_only=action == "down"
                    )
                )
            print("已核对持久记录并处理目标组件；未启动新的组件。")
        elif action == "down":
            result = control.request(self.root, {"action": "down", "targets": []}, timeout=35)
            if result.get("ok"):
                print("正在停止所拥有的组件并关闭后台监护…", flush=True)
                result = control.wait_stopped(self.root, result["instance_id"], timeout=timeout)
                print(result.get("message") or result.get("error") or "关闭结束")
                return 0 if result.get("ok") else 1
        else:
            if info is None:
                if action not in {"start", "restart"}:
                    raise control.ControlError(
                        "后台监护未运行，请先执行 start；也可在 start 时使用 --reload"
                    )
                info = self.client.start(action, selected, watch)
                result = control.request(self.root, {"action": "status", "targets": selected})
            else:
                queried = (
                    ["backend" if key == "servers" else key for key in selected]
                    if legacy
                    else selected
                )
                payload = {"action": action, "targets": queried}
                if action == "reload":
                    payload["enabled"] = not args.off
                result = control.request(self.root, payload, timeout=35)
                if result.get("ok") and watch:
                    result = control.request(
                        self.root, {"action": "reload", "targets": watch, "enabled": True}
                    )
            if result.get("ok") and (action == "stop" or getattr(args, "wait", False)):
                result = self.wait(action, queried if legacy else selected, timeout)
            if action in {"start", "restart"}:
                print(f"后台监护 PID {info['pid']}；组件日志：data/logs/<组件>.log")
        if not result.get("ok", True):
            print(result.get("error") or "请求未完成", file=sys.stderr)
        print_states(result)
        return 0 if result.get("ok", True) else 1


def main(root: Path, argv: list[str] | None = None) -> int:
    try:
        return LauncherCLI(root).execute(parser().parse_args(argv))
    except (control.ControlError, OSError, RuntimeError, ValueError) as exc:
        print(f"运行管理失败：{exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("已退出当前命令；后台服务继续运行。")
        return 130
