from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from avalon_server.domains.players.context import GameContext
    from avalon_server.infrastructure.unit_of_work import CoreUnitOfWork


class RuntimeOverrides:
    """持有当前应用的临时节日和强制遇怪设置；失败事务自动恢复。"""

    def __init__(self, *, context: GameContext, uow: CoreUnitOfWork) -> None:
        self.context = context
        self.uow = uow
        self._forced_boss_hidden = set()
        self._festival = None

    def force_boss_hidden(self, openid: str) -> None:
        previous = openid in self._forced_boss_hidden
        self.uow.on_rollback(
            lambda: (
                self._forced_boss_hidden.add(openid)
                if previous
                else self._forced_boss_hidden.discard(openid)
            )
        )
        self._forced_boss_hidden.add(openid)

    def clear_boss_hidden(self, openid: str) -> None:
        previous = openid in self._forced_boss_hidden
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

    def set_festival(self, name: str, max_qty: int) -> None:
        previous = self._festival

        def undo():
            self._festival = previous

        self.uow.on_rollback(undo)
        self._festival = (name, max_qty)

    def clear_festival(self) -> None:
        previous = self._festival

        def undo():
            self._festival = previous

        self.uow.on_rollback(undo)
        self._festival = None

    def festival_drop(self) -> tuple[str, int] | None:
        if self._festival is None:
            return None
        (name, cap) = self._festival
        return (name, self.context.random.randint(1, cap))
