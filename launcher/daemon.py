"""Detached supervisor lifecycle and authenticated control transport."""

from __future__ import annotations

import asyncio
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

from . import control, processes
from .config import ServicePlanner, child_environment, launcher_settings
from .health import HealthProbe
from .journal import StateJournal
from .logs import LogStore
from .runtime import ProcessRuntime
from .supervisor import Supervisor
from .watch import SourceWatcher


class Orchestrator:
    """Own the daemon resources; component stdout never passes through this object."""

    def __init__(self, root: Path):
        self.root = root
        self.settings = launcher_settings(root)
        self.logs = LogStore(root)
        self.services, self.notes = ServicePlanner(root).plan()
        self.runtime = ProcessRuntime(
            root, self.logs, shutdown_grace=self.settings["shutdown_grace"]
        )
        self.watcher = SourceWatcher(debounce=self.settings["reload_debounce"])
        self.supervisor = Supervisor(
            root,
            self.services,
            child_environment(root),
            self.settings,
            start_fn=self.runtime.start,
            stop_fn=self.runtime.stop,
            probe_fn=HealthProbe().probe,
            scan_fn=lambda service: processes.find_goqbot(
                Path(service.command[0]), service.config_path
            ),
            stop_matches_fn=lambda values: processes.terminate(
                values, grace=self.settings["shutdown_grace"]
            ),
            watcher_fn=self.watcher.changed,
            echo=self.logs.event,
            journal=StateJournal(root),
            configure_reload_fn=self.runtime.configure_reload,
        )

    async def serve(self, action: str, targets: list[str], reload_targets: list[str]) -> int:
        await self.supervisor.restore()
        initial = await self.supervisor.command(action, targets)
        if not initial.get("ok"):
            raise RuntimeError(initial.get("error", "启动请求无效"))
        if reload_targets:
            result = await self.supervisor.command("reload", reload_targets, {"enabled": True})
            if not result.get("ok"):
                raise RuntimeError(result.get("error", "源码监听配置无效"))
        loop = asyncio.get_running_loop()

        def handle(payload: dict) -> dict:
            options = {"enabled": payload["enabled"]} if "enabled" in payload else {}
            future = asyncio.run_coroutine_threadsafe(
                self.supervisor.command(payload["action"], payload.get("targets"), options), loop
            )
            return future.result(timeout=30)

        server = control.ControlServer(self.root, handle).start()
        previous = {}
        for sig in (signal.SIGINT, signal.SIGTERM):
            previous[sig] = signal.getsignal(sig)
            try:
                loop.add_signal_handler(sig, self.supervisor.request_shutdown)
            except NotImplementedError:
                signal.signal(
                    sig, lambda *_: loop.call_soon_threadsafe(self.supervisor.request_shutdown)
                )
        if hasattr(signal, "SIGHUP"):
            previous[signal.SIGHUP] = signal.getsignal(signal.SIGHUP)
            signal.signal(signal.SIGHUP, signal.SIG_IGN)
        error = None
        try:
            self.logs.event("后台监护已就绪；组件输出分别写入 data/logs/<组件>.log")
            await self.supervisor.run()
            return 0
        except BaseException as exc:
            error = str(exc) or type(exc).__name__
            raise
        finally:
            await asyncio.to_thread(server.close, error=error)
            for sig, handler in previous.items():
                try:
                    loop.remove_signal_handler(sig)
                except NotImplementedError:
                    pass
                signal.signal(sig, handler)


class DaemonClient:
    def __init__(self, root: Path):
        self.root = root

    def info(self) -> dict | None:
        try:
            return control.server_info(self.root, timeout=2)
        except control.ControlError:
            if control.instance_running(self.root):
                raise control.ControlError(
                    "监护进程仍持有锁，但控制通道未就绪或不可用；请查看 data/logs/launcher.log，暂不重复启动"
                ) from None
            return None

    def start(
        self,
        action: str,
        targets: list[str],
        reload_targets: list[str] | None = None,
        *,
        timeout: float = 20,
    ) -> dict:
        current = self.info()
        if current is not None:
            return current
        command = [
            sys.executable,
            "-u",
            str(self.root / "main.py"),
            "_serve",
            "--initial-action",
            action,
            "--targets",
            *targets,
        ]
        if reload_targets:
            command.extend(["--watch", *reload_targets])
        kwargs = (
            {"start_new_session": True}
            if os.name != "nt"
            else {
                "creationflags": subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
            }
        )
        env = os.environ.copy()
        env.pop("VIRTUAL_ENV", None)
        env.pop("UV_PROJECT_ENVIRONMENT", None)
        env["PYTHONUNBUFFERED"] = "1"
        with LogStore(self.root).open_component("launcher") as stream:
            child = subprocess.Popen(
                command,
                cwd=self.root,
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=stream,
                stderr=subprocess.STDOUT,
                close_fds=True,
                **kwargs,
            )
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                return control.server_info(self.root, timeout=0.5)
            except control.ControlError:
                if child.poll() is not None:
                    # Another simultaneous CLI may have won the lock. Give its
                    # manifest one chance before reporting this child's failure.
                    try:
                        return control.server_info(self.root, timeout=1)
                    except control.ControlError:
                        raise control.ControlError(
                            "后台监护启动失败；执行 uv run main.py logs launcher 查看原因"
                        ) from None
            time.sleep(0.1)
        raise control.ControlError(
            "后台监护仍在初始化；请稍后执行 status，或查看 launcher 日志。不会重复创建监护进程。"
        )
