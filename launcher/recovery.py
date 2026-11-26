"""Reattach only journalled process identities; never infer ownership from a port."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from . import processes
from .journal import service_signature


class RecoveredProcess:
    """Popen-compatible handle for a process created by an earlier manager."""

    def __init__(self, identity: processes.ProcessIdentity):
        self.pid = identity.pid
        self._avalon_identity = identity
        self.returncode = None

    def poll(self):
        self.returncode = (
            None if processes.verify_identity(self._avalon_identity) is not None else 0
        )
        return self.returncode

    def wait(self, timeout=None):
        import subprocess

        import psutil

        try:
            process = processes.verify_identity(self._avalon_identity)
            if process is None:
                self.returncode = 0
                return self.returncode
            result = process.wait(timeout)
            self.returncode = result if result is not None else 0
        except psutil.NoSuchProcess:
            self.returncode = 0
        except psutil.TimeoutExpired as exc:
            raise subprocess.TimeoutExpired(f"recorded PID {self.pid}", timeout) from exc
        return self.returncode


@dataclass
class RecoveryResult:
    process: Any = None
    original: processes.ProcessIdentity | None = None
    current: processes.ProcessIdentity | None = None
    owned: bool = False
    uncertain: bool = False
    message: str = ""


def decode_identity(value) -> processes.ProcessIdentity | None:
    if not isinstance(value, dict):
        return None
    pid, created = value.get("pid"), value.get("created")
    if type(pid) is not int or pid <= 0 or type(created) not in (int, float) or created <= 0:
        raise ValueError("无效进程身份记录")
    return processes.ProcessIdentity(pid, float(created))


def recover(service, record: dict) -> RecoveryResult:
    if not record.get("owned") and not record.get("current_identity"):
        return RecoveryResult()
    try:
        original = decode_identity(record.get("original_identity"))
        current = decode_identity(record.get("current_identity"))
        if record.get("signature") != service_signature(service):
            # If settings changed, do not take over or duplicate a still-running old command.
            candidates = [value for value in (original, current) if value is not None]
            if any(processes.verify_identity(value) is not None for value in candidates):
                return RecoveryResult(
                    uncertain=True, message="运行记录与当前组件命令不同；请先用原配置停止旧实例"
                )
        if service.key == "goqbot":
            scan = processes.find_goqbot(Path(service.command[0]), service.config_path)
            if scan.uncertain or len(scan.processes) > 1:
                return RecoveryResult(
                    uncertain=True, message=scan.message or "goqbot 存在多个匹配，不能接管"
                )
            if scan.processes:
                return RecoveryResult(
                    current=scan.processes[0],
                    owned=bool(record.get("owned")),
                    message="已重新识别 goqbot 及其自行更新后的接替进程",
                )
        if original is None:
            return RecoveryResult()
        alive = processes.verify_identity(original)
        if alive is not None:
            fingerprint = processes.describe_process(original)
            if fingerprint != record.get("fingerprint"):
                return RecoveryResult(
                    uncertain=True, message="记录进程的命令或目录已变化，不能确认归属"
                )
        group = processes.restore_group(original, record.get("group") or {})
        if group.uncertain:
            return RecoveryResult(
                uncertain=True, message=group.message or "不能确认旧组件进程组归属"
            )
        if alive is not None or group.processes:
            return RecoveryResult(
                process=RecoveredProcess(original),
                original=original,
                current=original if alive is not None else group.processes[0],
                owned=bool(record.get("owned")),
                message="已接回上次监护的组件进程",
            )
        return RecoveryResult()
    except (OSError, ValueError, processes.ProcessControlError) as exc:
        return RecoveryResult(uncertain=True, message=f"进程恢复检查失败：{exc}")


def process_record(item, previous: dict | None = None, *, capture_metadata: bool = True) -> dict:
    previous = previous or {}
    original = item.original_identity
    record = {
        "signature": service_signature(item.service),
        "desired": bool(item.desired),
        "reload": bool(item.reload_enabled),
        "owned": bool(item.owned),
        "starts": item.starts,
        "restarts": item.restarts,
        "generation": item.generation,
        "restart_requested": item.restart_requested,
        "stop_requested": item.stop_requested,
        "setup_mode": item.setup_mode,
        "needs_config": item.needs_config,
        "original_identity": asdict(original) if original else None,
        "current_identity": asdict(item.current_identity) if item.current_identity else None,
        "status": item.status,
        "reason": item.reason,
        "last_ok": item.last_ok,
        "fingerprint": None,
        "group": {},
    }
    if original is not None:
        if not capture_metadata and record["original_identity"] == previous.get(
            "original_identity"
        ):
            record["fingerprint"] = previous.get("fingerprint")
            record["group"] = previous.get("group") or {}
        else:
            try:
                record["fingerprint"] = processes.describe_process(original) or previous.get(
                    "fingerprint"
                )
                record["group"] = processes.group_snapshot(original)
            except (OSError, processes.ProcessControlError):
                record["fingerprint"] = previous.get("fingerprint")
                record["group"] = previous.get("group") or {}
    elif item.recovery_error:
        # Uncertain ownership is a reason to retain evidence, not to erase it.
        for key in (
            "signature",
            "owned",
            "original_identity",
            "current_identity",
            "fingerprint",
            "group",
        ):
            record[key] = previous.get(key)
    return record
