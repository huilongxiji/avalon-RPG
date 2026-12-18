from __future__ import annotations

from avalon_server.domains.repository import ModelRepository, RecordWriter
from avalon_server.infrastructure.models.game import (
    Player,
    TowerDaily,
    TowerPick,
    WorldBossDaily,
    WorldBossDamage,
    WorldBossDay,
    WorldBossSettle,
)


class TowerServiceRepository(RecordWriter):
    """Persistence access required by TowerService."""

    def __init__(self) -> None:
        self.tower_daily: ModelRepository[TowerDaily] = ModelRepository(TowerDaily)
        self.tower_pick: ModelRepository[TowerPick] = ModelRepository(TowerPick)


class WorldBossServiceRepository(RecordWriter):
    """Persistence access required by WorldBossService."""

    def __init__(self) -> None:
        self.player: ModelRepository[Player] = ModelRepository(Player)
        self.world_boss_daily: ModelRepository[WorldBossDaily] = ModelRepository(WorldBossDaily)
        self.world_boss_damage: ModelRepository[WorldBossDamage] = ModelRepository(WorldBossDamage)
        self.world_boss_settle: ModelRepository[WorldBossSettle] = ModelRepository(WorldBossSettle)
        self.world_boss_days: ModelRepository[WorldBossDay] = ModelRepository(WorldBossDay)
