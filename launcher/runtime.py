"""Spawn each component into a detached process group with its own log file."""

from __future__ import annotations

import os
import shutil
import subprocess
import time
from dataclasses import replace
from pathlib import Path

from .health import ensure_ports_free
from .models import Service
from .processes import identity, terminate_group


class ProcessRuntime:
    def __init__(self, root: Path, logs, *, shutdown_grace: float = 10) -> None:
        self.root, self.logs, self.shutdown_grace = root, logs, shutdown_grace

    def start(self, service: Service, env: dict[str, str]) -> subprocess.Popen:
        if service.unavailable_reason:
            raise RuntimeError(service.unavailable_reason)
        ensure_ports_free([service])
        setup = service.setup_required
        if service.config_path:
            service.config_path.parent.mkdir(parents=True, exist_ok=True)
        if service.binary_source:
            service.cwd.mkdir(parents=True, exist_ok=True)
            binary = Path(service.command[0])
            if not binary.exists():
                shutil.copy2(service.binary_source, binary)
                if os.name != "nt":
                    binary.chmod(binary.stat().st_mode | 0o100)
        flags = (
            {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS}
            if os.name == "nt"
            else {"start_new_session": True}
        )
        with self.logs.open_component(service.key) as log:
            process = subprocess.Popen(
                service.command,
                cwd=service.cwd,
                env={**env, **dict(service.extra_env)},
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=subprocess.STDOUT,
                close_fds=True,
                **flags,
            )
        captured = None
        for attempt in range(3):
            captured = identity(process.pid)
            if captured is not None or process.poll() is not None:
                break
            if attempt < 2:
                time.sleep(0.05)
        if captured is None and process.poll() is None:
            # This is our own newly spawned, unreaped child. Clean it up through
            # Popen rather than returning an alive process that cannot be managed.
            # Do not infer the identity of any descendant or broadcast to a group.
            try:
                process.terminate()
                try:
                    process.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=2)
            except (OSError, subprocess.TimeoutExpired) as exc:
                raise RuntimeError("无法核实新进程身份，且未能确认其主进程已停止") from exc
            raise RuntimeError("无法核实新进程身份，已停止本次新启动的主进程")
        process._avalon_identity = captured
        process._avalon_setup_required = setup
        return process

    def stop(self, processes: list[subprocess.Popen]) -> None:
        errors = []
        for process in reversed(processes):
            original = getattr(process, "_avalon_identity", None)
            if original is None:
                if process.poll() is None:
                    errors.append("无法确认进程身份，未发送结束信号")
                continue
            try:
                terminate_group(original.pid, original.created, grace=self.shutdown_grace)
                process.wait(timeout=2)
            except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
                errors.append(str(exc))
        if errors:
            raise RuntimeError("；".join(errors))

    @staticmethod
    def configure_reload(service: Service, enabled: bool) -> Service:
        if service.reload_mode != "vite":
            return service
        env = dict(service.extra_env)
        env["AVALON_WEB_HMR"] = "1" if enabled else "0"
        return replace(service, extra_env=tuple(env.items()))
