from __future__ import annotations

from typing import TYPE_CHECKING

from avalon_server.infrastructure.models.game import RuntimeOverride

if TYPE_CHECKING:
    from avalon_server.domains.players.context import GameContext
    from avalon_server.infrastructure.unit_of_work import CoreUnitOfWork

_FESTIVAL_KEY = "festival"
_FORCE_PREFIX = "force_hidden:"


class RuntimeOverrides:
    """持有并持久化超管节日掉落与强制遇怪开关；启动自动恢复，失败事务同步回滚内存缓存。"""

    def __init__(self, *, context: GameContext, uow: CoreUnitOfWork) -> None:
        self.context = context
        self.uow = uow
        self._forced_boss_hidden: set[str] = set()
        self._festival: tuple[str, int] | None = None

    async def initialize(self) -> None:
        """服务启动时从 core.db 恢复尚未关闭的节日掉落与强制隐秘设置。"""
        forced: set[str] = set()
        festival: tuple[str, int] | None = None
        for row in await RuntimeOverride.all():
            if row.key == _FESTIVAL_KEY and isinstance(row.value, dict):
                name = str(row.value.get("name") or "").strip()
                max_qty = int(row.value.get("max_qty") or 0)
                if name and max_qty > 0:
                    festival = (name, max_qty)
            elif row.key.startswith(_FORCE_PREFIX) and row.value:
                openid = row.key[len(_FORCE_PREFIX) :]
                if openid:
                    forced.add(openid)
        self._forced_boss_hidden = forced
        self._festival = festival

    async def force_boss_hidden(self, openid: str) -> None:
        previous = openid in self._forced_boss_hidden
        async with self.uow.transaction():
            await RuntimeOverride.update_or_create(
                key=f"{_FORCE_PREFIX}{openid}", defaults={"value": True}
            )
            self.uow.on_rollback(
                lambda: (
                    self._forced_boss_hidden.add(openid)
                    if previous
                    else self._forced_boss_hidden.discard(openid)
                )
            )
            self._forced_boss_hidden.add(openid)

    async def clear_boss_hidden(self, openid: str) -> None:
        previous = openid in self._forced_boss_hidden
        async with self.uow.transaction():
            await RuntimeOverride.filter(key=f"{_FORCE_PREFIX}{openid}").delete()
            self.uow.on_rollback(
                lambda: (
                    self._forced_boss_hidden.add(openid)
                    if previous
                    else self._forced_boss_hidden.discard(openid)
                )
            )
            self._forced_boss_hidden.discard(openid)

    def boss_hidden_forced(self, openid: str) -> bool:
        return openid in self._forced_boss_hidden

    async def set_festival(self, name: str, max_qty: int) -> None:
        previous = self._festival
        async with self.uow.transaction():
            await RuntimeOverride.update_or_create(
                key=_FESTIVAL_KEY, defaults={"value": {"name": name, "max_qty": int(max_qty)}}
            )

            def undo():
                self._festival = previous

            self.uow.on_rollback(undo)
            self._festival = (name, int(max_qty))

    async def clear_festival(self) -> None:
        previous = self._festival
        async with self.uow.transaction():
            await RuntimeOverride.filter(key=_FESTIVAL_KEY).delete()

            def undo():
                self._festival = previous

            self.uow.on_rollback(undo)
            self._festival = None

    def festival_drop(self) -> tuple[str, int] | None:
        if self._festival is None:
            return None
        (name, cap) = self._festival
        return (name, self.context.random.randint(1, cap))
