"""One atomic boundary for identity, rules, players and the statistics outbox."""

from __future__ import annotations

import asyncio
import inspect
import logging
from collections.abc import Callable
from contextlib import asynccontextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field

from tortoise import connections
from tortoise.transactions import in_transaction

log = logging.getLogger(__name__)


@dataclass
class TransactionFrame:
    owner: asyncio.Task
    rollback: list[Callable] = field(default_factory=list)
    committed: list[Callable] = field(default_factory=list)


class CoreUnitOfWork:
    def __init__(self, runtime=None) -> None:
        self.runtime = runtime
        self._lock = asyncio.Lock()
        self._frame: ContextVar[TransactionFrame | None] = ContextVar(
            "core_transaction", default=None
        )
        self._connection = connections.get("core")

    def on_rollback(self, callback: Callable) -> None:
        frame = self._frame.get()
        if frame is not None and frame.owner is asyncio.current_task():
            frame.rollback.append(callback)

    def on_commit(self, callback: Callable) -> None:
        frame = self._frame.get()
        if frame is None or frame.owner is not asyncio.current_task():
            raise RuntimeError("提交回调必须注册在当前任务的 CoreUnitOfWork 内")
        frame.committed.append(callback)

    async def _callbacks(self, callbacks: list[Callable]) -> None:
        for callback in callbacks:
            try:
                result = callback()
                if inspect.isawaitable(result):
                    await result
            except Exception:
                log.exception("事务内存状态回调失败")

    @asynccontextmanager
    async def _savepoint(self, parent: TransactionFrame | None):
        frame = TransactionFrame(asyncio.current_task())
        token = self._frame.set(frame)
        try:
            async with in_transaction("core"):
                yield frame
        except BaseException:
            await self._callbacks(list(reversed(frame.rollback)))
            raise
        else:
            if parent is not None:
                parent.rollback.extend(frame.rollback)
                parent.committed.extend(frame.committed)
        finally:
            self._frame.reset(token)

    @asynccontextmanager
    async def transaction(self):
        parent = self._frame.get()
        if parent is not None and parent.owner is asyncio.current_task():
            if self.runtime is None:
                async with self._savepoint(parent):
                    yield
            else:
                with self.runtime.staged():
                    async with self._savepoint(parent):
                        yield
            return
        # Child tasks inherit ContextVars, including ORM connection wrappers. They must wait
        # for their own transaction and start with the base connection, never a parent's savepoint.
        async with self._lock:
            token = connections.set("core", self._connection)
            try:
                if self.runtime is None:
                    async with self._savepoint(None) as frame:
                        yield
                else:
                    with self.runtime.staged(), self.runtime.pinned():
                        async with self._savepoint(None) as frame:
                            yield
            finally:
                connections.reset(token)
        # A post-commit callback may open a separate transaction. The original
        # frame, connection wrapper and writer lock must have been released first.
        await self._callbacks(frame.committed)

    def rules_transaction(self):
        return self.transaction()
