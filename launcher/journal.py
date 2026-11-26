"""Durable component intent and verified process identities, independent of IPC lifetime."""

from __future__ import annotations

import json
import math
import os
import stat
import tempfile
import time
from pathlib import Path
from typing import Any

VERSION = 2
MAX_JOURNAL = 4 * 1024 * 1024
COMPONENTS = frozenset({"servers", "nonebot", "goqbot", "web"})


def _identity(value) -> None:
    if value is None:
        return
    if not isinstance(value, dict) or set(value) != {"pid", "created"}:
        raise ValueError("identity")
    pid, created = value["pid"], value["created"]
    if (
        type(pid) is not int
        or pid <= 0
        or type(created) not in (int, float)
        or not math.isfinite(created)
        or not 0 < created <= time.time() + 60
    ):
        raise ValueError("identity")


def _arguments(value) -> None:
    if (
        not isinstance(value, list)
        or len(value) > 1024
        or any(not isinstance(argument, str) or len(argument) > 65536 for argument in value)
    ):
        raise ValueError("arguments")


def _records(value) -> None:
    if not isinstance(value, dict) or set(value) - COMPONENTS:
        raise ValueError("components")
    for row in value.values():
        if not isinstance(row, dict):
            raise ValueError("record")
        for key in (
            "desired",
            "reload",
            "owned",
            "restart_requested",
            "stop_requested",
            "setup_mode",
            "needs_config",
        ):
            if key in row and type(row[key]) is not bool:
                raise ValueError(key)
        for key in ("starts", "restarts", "generation"):
            if key in row and (type(row[key]) is not int or row[key] < 0):
                raise ValueError(key)
        for key in ("original_identity", "current_identity"):
            _identity(row.get(key))
        for key in ("status", "reason", "last_ok"):
            if key in row and row[key] is not None and not isinstance(row[key], str):
                raise ValueError(key)
        signature = row.get("signature")
        if signature is not None:
            if (
                not isinstance(signature, dict)
                or set(signature) != {"cwd", "command", "config"}
                or not isinstance(signature["cwd"], str)
                or signature["config"] is not None
                and not isinstance(signature["config"], str)
            ):
                raise ValueError("signature")
            _arguments(signature["command"])
        fingerprint = row.get("fingerprint")
        if fingerprint is not None:
            if (
                not isinstance(fingerprint, dict)
                or set(fingerprint) != {"exe", "cmdline", "cwd"}
                or not isinstance(fingerprint["exe"], str)
                or not isinstance(fingerprint["cwd"], str)
            ):
                raise ValueError("fingerprint")
            _arguments(fingerprint["cmdline"])
        group = row.get("group")
        if group is not None and not isinstance(group, dict):
            raise ValueError("group")
        if group:
            if (
                not isinstance(group, dict)
                or set(group) != {"version", "pgid", "sid", "members"}
                or type(group["version"]) is not int
                or group["version"] != 1
                or type(group["pgid"]) is not int
                or group["pgid"] <= 0
                or type(group["sid"]) is not int
                or group["sid"] <= 0
                or not isinstance(group["members"], list)
                or len(group["members"]) > 4096
            ):
                raise ValueError("group")
            for member in group["members"]:
                if member is None:
                    raise ValueError("group member")
                _identity(member)


def service_signature(service) -> dict:
    return {
        "cwd": str(service.cwd.resolve()),
        "command": list(service.command),
        "config": str(service.config_path.resolve()) if service.config_path else None,
    }


class StateJournal:
    def __init__(self, root: Path):
        self.root = root.resolve()
        self.path = self.root / "data/run/services.json"

    def load(self) -> dict[str, dict[str, Any]]:
        try:
            flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
            descriptor = os.open(self.path, flags)
            with os.fdopen(descriptor, "rb") as stream:
                info = os.fstat(stream.fileno())
                if (
                    not stat.S_ISREG(info.st_mode)
                    or info.st_size > MAX_JOURNAL
                    or os.name != "nt"
                    and info.st_mode & 0o077
                ):
                    raise ValueError("private regular journal required")
                payload = json.loads(stream.read(MAX_JOURNAL + 1))
            if not isinstance(payload, dict):
                raise ValueError("journal object required")
            if (
                type(payload.get("version")) is not int
                or payload["version"] != VERSION
                or payload.get("root") != str(self.root)
            ):
                raise ValueError("journal version or root mismatch")
            rows = payload.get("services")
            _records(rows)
        except FileNotFoundError:
            return {}
        except (OSError, ValueError, UnicodeError, TypeError) as exc:
            raise RuntimeError("无法读取组件运行记录，拒绝猜测启动第二份进程") from exc
        return rows

    def save(self, records: dict[str, dict[str, Any]]) -> None:
        _records(records)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"version": VERSION, "root": str(self.root), "services": records}
        serialized = (
            json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
        ).encode("utf-8")
        if len(serialized) > MAX_JOURNAL:
            raise RuntimeError("组件运行记录超过大小限制，未覆盖已有记录")
        descriptor, filename = tempfile.mkstemp(
            prefix=".services-", suffix=".tmp", dir=self.path.parent
        )
        temporary = Path(filename)
        try:
            with os.fdopen(descriptor, "wb") as stream:
                stream.write(serialized)
                stream.flush()
                os.fsync(stream.fileno())
            temporary.replace(self.path)
            if os.name != "nt":
                directory = os.open(self.path.parent, os.O_RDONLY)
                try:
                    os.fsync(directory)
                finally:
                    os.close(directory)
        finally:
            temporary.unlink(missing_ok=True)
