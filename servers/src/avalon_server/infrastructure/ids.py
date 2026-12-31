"""Durable equipment identities are reserved independently of a business rollback."""

from __future__ import annotations

import os
from collections.abc import Iterable
from pathlib import Path

from avalon_contracts.errors import GameError
from avalon_contracts.rules.item import ITEM_ID_MAX, SPONSOR_ITEM_ID_START

from .locks import FileLock


class ItemIdAllocator:
    def __init__(
        self, data_dir: Path, seed_floor: int = 0, *, occupied: Iterable[int] = ()
    ) -> None:
        self.path = data_dir / "sequences/item-id"
        self.gem_path = data_dir / "sequences/sponsor-gem-id"
        self.lock_path = data_dir / "locks/item-id.lock"
        self.floor = seed_floor
        self._occupied = set(occupied)

    def register(self, item_id: int) -> None:
        """手工指定的编号只占用该号，不要把自动序列直接跳到该编号。"""
        self._occupied.add(item_id)

    def reserve(self, *, minimum: int = 0, sponsor: bool = False) -> int:
        path = self.gem_path if sponsor else self.path
        start = SPONSOR_ITEM_ID_START if sponsor else self.floor + 1
        end = ITEM_ID_MAX if sponsor else SPONSOR_ITEM_ID_START - 1
        with FileLock(self.lock_path, blocking=True):
            previous = int(path.read_text()) if path.exists() else 0
            value = max(previous + 1, start, minimum)
            while value in self._occupied:
                value += 1
            if value > end:
                raise GameError("rules_conflict", "定制宝石编号已用尽" if sponsor else "装备编号已用尽")
            path.parent.mkdir(parents=True, exist_ok=True)
            temporary = path.with_suffix(".tmp")
            with temporary.open("w") as stream:
                stream.write(str(value))
                stream.flush()
                os.fsync(stream.fileno())
            temporary.replace(path)
            if os.name != "nt":
                directory = os.open(path.parent, os.O_RDONLY)
                try:
                    os.fsync(directory)
                finally:
                    os.close(directory)
            return value

    async def next_item_id(self, *, minimum: int = 0) -> int:
        return self.reserve(minimum=minimum)

    async def next_gem_id(self, *, minimum: int = 0) -> int:
        return self.reserve(minimum=minimum, sponsor=True)
