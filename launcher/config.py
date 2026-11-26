"""Read-only service planning and validated orchestration settings."""

from __future__ import annotations

import math
import os
import shutil
import sys
import tomllib
from pathlib import Path
from typing import Any

from .models import Service

ALIASES = {"backend": "servers", "bot": "nonebot", "vue": "web"}
COMPONENTS = ("servers", "nonebot", "goqbot", "web")
RELOAD_COMPONENTS = ("servers", "nonebot", "web")


def targets(values: list[str] | None, *, reload: bool = False) -> list[str]:
    selected = list(dict.fromkeys(ALIASES.get(value, value) for value in values or ["all"]))
    allowed = RELOAD_COMPONENTS if reload else COMPONENTS
    if "all" in selected:
        if len(selected) != 1:
            raise ValueError("all 不能与其他组件同时指定")
        return list(allowed) if reload else ["all"]
    if unknown := [value for value in selected if value not in allowed]:
        raise ValueError("不支持的组件：" + "、".join(unknown) + "；可用：" + "、".join(allowed))
    return selected


def dependency_closure(services: list[Service], selected: list[str] | None = None) -> list[str]:
    by_key = {service.key: service for service in services}
    result, visiting = [], set()

    def visit(key: str) -> None:
        if key in result:
            return
        if key not in by_key:
            raise ValueError(f"未配置组件：{key}")
        if key in visiting:
            raise ValueError(f"组件依赖循环：{key}")
        visiting.add(key)
        for dependency in by_key[key].dependencies:
            visit(dependency)
        visiting.remove(key)
        result.append(key)

    for key in list(by_key) if not selected or "all" in selected else selected:
        visit(key)
    return result


def read_env(path: Path) -> dict[str, str]:
    if not path.is_file():
        return {}
    result = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        value = raw.strip()
        if value and not value.startswith("#") and "=" in value:
            key, value = value.split("=", 1)
            result[key.strip()] = value.split(" #", 1)[0].strip().strip("\"'")
    return result


def configuration(root: Path) -> dict:
    with (root / "avalon.toml").open("rb") as stream:
        return tomllib.load(stream)


def health_url(host: str, port: str | int, path: str = "/health") -> str:
    if isinstance(port, bool) or isinstance(port, float) and not port.is_integer():
        raise ValueError("监听端口必须为整数")
    port = int(port)
    if not 1 <= port <= 65535:
        raise ValueError("监听端口必须在 1～65535 之间")
    host = host.strip() or "127.0.0.1"
    if any(char.isspace() or char in "/\\?#@" for char in host):
        raise ValueError("监听地址只填写主机名或 IP，不包含协议或路径")
    if host == "0.0.0.0":
        host = "127.0.0.1"
    elif host in {"::", "[::]"}:
        host = "::1"
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    return f"http://{host}:{port}{path}"


def child_environment(root: Path) -> dict[str, str]:
    env = os.environ.copy()
    env.pop("VIRTUAL_ENV", None)
    env.pop("UV_PROJECT_ENVIRONMENT", None)
    env["UV_CACHE_DIR"] = str(root / "data/cache/uv")
    env["PYTHONPYCACHEPREFIX"] = str(root / "data/cache/python")
    env["PYTHONUNBUFFERED"] = "1"
    env["UV_NO_PROGRESS"] = "1"
    env["npm_config_cache"] = str(root / "data/cache/npm")
    env["NO_COLOR"] = "1"
    return env


def launcher_settings(root: Path, reload_components: list[str] | None = None) -> dict[str, Any]:
    values = configuration(root).get("launcher", {})
    if not isinstance(values, dict):
        raise ValueError("avalon.toml 的 launcher 必须是配置表")
    defaults = {
        "startup_timeout": 120,
        "health_interval": 10,
        "health_failures": 3,
        "restart_backoff_initial": 1,
        "restart_backoff_max": 60,
        "stable_seconds": 60,
        "shutdown_grace": 10,
        "poll_interval": 0.25,
        "reload_debounce": 0.6,
        "goqbot_restart_grace": 120,
        "goqbot_offline_grace": 300,
    }
    settings = {key: values.get(key, default) for key, default in defaults.items()}
    for key, value in settings.items():
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(value)
            or not 0 < value < 86400
        ):
            raise ValueError(f"launcher.{key} 必须为大于 0 且小于 86400 的有限数值")
    if not isinstance(settings["health_failures"], int):
        raise ValueError("launcher.health_failures 必须是整数")
    if settings["restart_backoff_max"] < settings["restart_backoff_initial"]:
        raise ValueError("restart_backoff_max 不能小于 restart_backoff_initial")
    watched = reload_components if reload_components is not None else values.get("reload", [])
    if not isinstance(watched, list) or not all(isinstance(key, str) for key in watched):
        raise ValueError("launcher.reload 必须为组件名称数组")
    settings["reload_components"] = targets(watched, reload=True) if watched else []
    for key, default in (("goqbot_offline_restart", True), ("web_reload", True)):
        value = values.get(key, default)
        if not isinstance(value, bool):
            raise ValueError(f"launcher.{key} 必须为 true 或 false")
        settings[key] = value
    return settings


class ServicePlanner:
    def __init__(self, root: Path) -> None:
        self.root = root.resolve()

    def dependency_closure(
        self, services: list[Service], selected: list[str] | None = None
    ) -> list[str]:
        return dependency_closure(services, selected)

    def plan(self) -> tuple[list[Service], list[str]]:
        cfg = configuration(self.root)
        services = [self._servers(), self._nonebot(), self._goqbot(cfg), self._web(cfg)]
        return services, [
            f"{service.key}：{service.unavailable_reason}"
            for service in services
            if service.unavailable_reason
        ]

    def _servers(self) -> Service:
        directory = self.root / "servers"
        values = {**read_env(directory / ".env.example"), **read_env(directory / ".env")}
        uv = shutil.which("uv")
        reason = "没有找到 uv，请安装并加入 PATH" if uv is None else ""
        if not (directory / "app.py").is_file():
            reason = "缺少 servers/app.py"
        try:
            endpoint = health_url(
                os.environ.get("AVALON_API_HOST") or values.get("AVALON_API_HOST") or "127.0.0.1",
                os.environ.get("AVALON_API_PORT") or values.get("AVALON_API_PORT") or 7900,
                "/health/ready",
            )
        except (TypeError, ValueError):
            endpoint, reason = "", "servers/.env 中的监听地址或端口格式不正确"
        return Service(
            "后端 API",
            [uv or "uv", "run", "--locked", "app.py"],
            directory,
            endpoint,
            key="servers",
            unavailable_reason=reason,
            reload_mode="watch",
            watch_paths=tuple(
                directory / path
                for path in (
                    "src",
                    "engine/src",
                    "contracts/src",
                    "app.py",
                    "pyproject.toml",
                    "uv.lock",
                )
            ),
        )

    def _nonebot(self) -> Service:
        directory = self.root / "bot/nonebot"
        base = read_env(directory / ".env")
        environment = os.environ.get("ENVIRONMENT") or base.get("ENVIRONMENT") or "dev"
        if (
            not environment
            or any(char in environment for char in ("/", "\\", "\0"))
            or environment in {".", ".."}
        ):
            return Service(
                "NoneBot",
                [],
                directory,
                key="nonebot",
                dependencies=("servers",),
                unavailable_reason="ENVIRONMENT 必须为环境名称，不能包含路径",
            )
        values = {
            **base,
            **read_env(directory / f".env.{environment}.example"),
            **read_env(directory / f".env.{environment}"),
        }
        uv = shutil.which("uv")
        reason = "没有找到 uv，请安装并加入 PATH" if uv is None else ""
        if not (directory / "bot.py").is_file():
            reason = "缺少 bot/nonebot/bot.py"
        try:
            endpoint = health_url(
                os.environ.get("HOST") or values.get("HOST") or "127.0.0.1",
                os.environ.get("PORT") or values.get("PORT") or 7891,
            )
        except (TypeError, ValueError):
            endpoint, reason = "", "NoneBot 配置中的 HOST 或 PORT 格式不正确"
        return Service(
            "NoneBot",
            [uv or "uv", "run", "--locked", "bot.py"],
            directory,
            endpoint,
            "bot",
            key="nonebot",
            dependencies=("servers",),
            unavailable_reason=reason,
            reload_mode="watch",
            extra_env=(("FASTAPI_RELOAD", "false"),),
            watch_paths=tuple(
                directory / path for path in ("src", "bot.py", "pyproject.toml", "uv.lock")
            )
            + (self.root / "servers/contracts/src",),
        )

    def _goqbot(self, cfg: dict) -> Service:
        options = cfg.get("goqbot", {})
        if not isinstance(options, dict):
            return Service(
                "goqbot",
                [],
                self.root / "data/goqbot",
                key="goqbot",
                dependencies=("nonebot",),
                unavailable_reason="goqbot 必须是配置表",
            )
        binary = options.get("binary", "goqbot.exe" if os.name == "nt" else "goqbot")
        directory = self.root / "data/goqbot"
        config = self.root / "bot/goqbot/config/config.yml"
        reason = ""
        if not isinstance(binary, str) or not binary:
            binary, reason = "goqbot", "goqbot.binary 未配置，组件已禁用"
        source_dir = self.root / "bot/goqbot"
        source = (source_dir / binary).resolve()
        if not source.is_relative_to(source_dir.resolve()):
            source, reason = source_dir / "goqbot", "goqbot.binary 必须位于 bot/goqbot 内"
        runtime = directory / source.name
        if not source.is_file() and not runtime.is_file() and not reason:
            reason = "请将适合当前系统和 CPU 架构的原生程序放入 bot/goqbot，并设置 goqbot.binary"
        args = options.get("args", [])
        if not isinstance(args, list) or not all(isinstance(arg, str) for arg in args):
            args, reason = [], "goqbot.args 必须是字符串数组"
        elif any(arg.split("=", 1)[0] in {"-config", "--config"} for arg in args):
            args, reason = [], "goqbot 配置固定为 config/config.yml，不能在 args 中覆盖 -config"
        bot = self._nonebot()
        endpoint = bot.health + "/onebot" if bot.health else ""
        return Service(
            "goqbot",
            [str(runtime), "-config", str(config), *args],
            directory,
            endpoint,
            binary_source=source,
            config_path=config,
            health_kind="onebot",
            key="goqbot",
            dependencies=("nonebot",),
            unavailable_reason=reason,
        )

    def _web(self, cfg: dict) -> Service:
        directory = self.root / "web"
        options = cfg.get("web", {})
        if not isinstance(options, dict):
            return Service(
                "Vue",
                [],
                directory,
                key="web",
                dependencies=("servers",),
                unavailable_reason="web 必须是配置表",
                reload_mode="vite",
            )
        npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
        reason = ""
        if options.get("enabled", True) is not True:
            reason = "web.enabled 已禁用"
        elif not (directory / "package.json").is_file():
            reason = "缺少 web/package.json"
        elif not (directory / "package-lock.json").is_file():
            reason = "缺少 web/package-lock.json，无法按锁文件安装依赖"
        elif npm is None:
            reason = "没有找到 npm，请安装 Node.js 并加入 PATH"
        host, port = options.get("host", "127.0.0.1"), options.get("port", 5173)
        try:
            if not isinstance(host, str) or not host.strip() or isinstance(port, bool):
                raise ValueError()
            endpoint = health_url(host, port, "/")
        except (TypeError, ValueError):
            host, port, endpoint, reason = "127.0.0.1", 5173, "", "web.host 或 web.port 格式不正确"
        launcher = cfg.get("launcher", {})
        reload_enabled = launcher.get("web_reload", True) if isinstance(launcher, dict) else True
        return Service(
            "Vue",
            [
                sys.executable,
                "-u",
                str(self.root / "launcher/web_worker.py"),
                str(self.root),
                npm or "npm",
                host,
                str(port),
            ],
            directory,
            endpoint,
            health_kind="html",
            key="web",
            dependencies=("servers",),
            unavailable_reason=reason,
            reload_mode="vite",
            extra_env=(("AVALON_WEB_HMR", "1" if reload_enabled else "0"),),
        )
