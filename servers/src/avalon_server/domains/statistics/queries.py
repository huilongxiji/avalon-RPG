from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from avalon_server.domains.players.context import GameContext
    from avalon_server.infrastructure.unit_of_work import CoreUnitOfWork
from avalon_contracts.api.stats import StatsFilter, StatsKind
from avalon_contracts.errors import GameError
from avalon_server.domains.statistics.repositories import StatisticsServiceRepository


class StatisticsService:
    """校验统计范围，并在完整提交的快照中查询流水和汇总。"""

    def __init__(
        self, *, context: GameContext, uow: CoreUnitOfWork, repository: StatisticsServiceRepository
    ) -> None:
        self.context = context
        self.uow = uow
        self.repository = repository

    def dates(self, f: StatsFilter):
        (start, end) = (f.from_date or self.context.today(), f.to_date or self.context.today())
        if start > end or (end - start).days > 365:
            raise GameError("invalid", "起止日期需要按先后顺序填写，最多查询 366 天")
        return (start, end)

    async def query(self, kind: StatsKind, f: StatsFilter) -> dict:
        (start, end) = self.dates(f)
        # 统计查询仅对 stats.db 和 WAL 模式下的 core.db 执行无锁只读查询，绝不占用 CoreUnitOfWork 全局写锁。
        return await self.repository.query(kind, f, start, end)
