"""Durable equipment identities are reserved independently of a business rollback."""

from __future__ import annotations

import os
from pathlib import Path

from .locks import FileLock


class ItemIdAllocator:
    def __init__(self, data_dir: Path, seed_floor: int = 0) -> None:
        self.path = data_dir / "sequences/item-id"
        self.lock_path = data_dir / "locks/item-id.lock"
        self.floor = seed_floor

    def reserve(self) -> int:
        with FileLock(self.lock_path, blocking=True):
            previous = int(self.path.read_text()) if self.path.exists() else 0
            value = max(previous, self.floor) + 1
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temporary = self.path.with_suffix(".tmp")
            with temporary.open("w") as stream:
                stream.write(str(value))
                stream.flush()
                os.fsync(stream.fileno())
            temporary.replace(self.path)
            if os.name != "nt":
                directory = os.open(self.path.parent, os.O_RDONLY)
                try:
                    os.fsync(directory)
                finally:
                    os.close(directory)
            return value

    async def next_item_id(self) -> int:
        return self.reserve()
