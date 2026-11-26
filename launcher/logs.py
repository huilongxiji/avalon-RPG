"""Separate append-only component output; viewing a log never controls its process."""

from __future__ import annotations

import os
import time
from datetime import datetime
from pathlib import Path
from typing import BinaryIO

KEYS = {"launcher", "servers", "nonebot", "goqbot", "web"}


class LogStore:
    def __init__(self, root: Path, *, rotate_bytes: int = 20 * 1024 * 1024, backups: int = 3):
        self.directory = root / "data" / "logs"
        self.rotate_bytes = rotate_bytes
        self.backups = backups

    def path(self, key: str) -> Path:
        if key not in KEYS:
            raise ValueError(f"没有这个日志：{key}")
        return self.directory / f"{key}.log"

    def open_component(self, key: str) -> BinaryIO:
        path = self.path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        # Rotate only before starting a new writer. An existing process retains its
        # own stdout descriptor, so no pipe or logging thread can die with the CLI.
        if path.exists() and path.stat().st_size >= self.rotate_bytes:
            for number in range(self.backups, 0, -1):
                source = path if number == 1 else path.with_name(f"{path.name}.{number - 1}")
                target = path.with_name(f"{path.name}.{number}")
                if source.exists():
                    source.replace(target)
        flags = os.O_WRONLY | os.O_CREAT | os.O_APPEND | getattr(os, "O_NOFOLLOW", 0)
        descriptor = os.open(path, flags, 0o600)
        return os.fdopen(descriptor, "ab", buffering=0)

    @staticmethod
    def event(message: str) -> None:
        print(f"{datetime.now().astimezone().isoformat(timespec='seconds')} {message}", flush=True)

    def tail(self, key: str, lines: int = 100) -> str:
        path = self.path(key)
        if not path.is_file():
            return ""
        with path.open("rb") as stream:
            stream.seek(0, os.SEEK_END)
            position = stream.tell()
            blocks = []
            count = 0
            while position > 0 and count <= lines:
                size = min(position, 8192)
                position -= size
                stream.seek(position)
                block = stream.read(size)
                count += block.count(b"\n")
                blocks.append(block)
            return "".join(
                b"".join(reversed(blocks))
                .decode("utf-8", errors="replace")
                .splitlines(keepends=True)[-lines:]
            )

    def show(self, key: str, *, lines: int = 100, follow: bool = False) -> None:
        path = self.path(key)
        content = self.tail(key, lines)
        print(content, end="", flush=True)
        if not follow:
            if not path.exists():
                print(f"尚无日志：{path}")
            return
        position = path.stat().st_size if path.exists() else 0
        inode = path.stat().st_ino if path.exists() else None
        try:
            while True:
                if path.exists():
                    stat = path.stat()
                    if stat.st_ino != inode or stat.st_size < position:
                        position = 0
                        inode = stat.st_ino
                    if stat.st_size > position:
                        with path.open("rb") as stream:
                            stream.seek(position)
                            text = stream.read(65536)
                            position = stream.tell()
                        print(text.decode("utf-8", errors="replace"), end="", flush=True)
                time.sleep(0.25)
        except KeyboardInterrupt:
            pass
