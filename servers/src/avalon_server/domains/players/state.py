from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from avalon_server.infrastructure.unit_of_work import CoreUnitOfWork
from avalon_server.domains.common.constants import DEFAULT_PLAYER, EQUIP_SLOTS
from avalon_server.domains.players.repositories import PlayerStateRepository
from avalon_server.infrastructure.models.game import Equipped, Player, Wallet


class PlayerState:
    """角色聚合的创建和持久化访问。"""

    def __init__(self, *, uow: CoreUnitOfWork, repository: PlayerStateRepository) -> None:
        self.uow = uow
        self.repository = repository

    async def get_player(self, openid: str, *, lock: bool = False) -> Player | None:
        q = self.repository.player.filter(openid=openid)
        if lock:
            q = q.select_for_update()
        return await q.first()

    async def create_player_if_missing(self, openid: str) -> bool:
        """没有角色就建一个（默认属性、钱包、签到记录、空装备栏）。返回是否新建。"""
        if await self.repository.player.exists(openid=openid):
            return False
        player = await self.repository.player.create(openid=openid, **DEFAULT_PLAYER)
        await self.repository.wallet.create(player=player)
        await self.repository.checkin.create(player=player)
        await self.repository.equipped.bulk_create(
            [self.repository.equipped.new(player=player, slot=slot) for slot in EQUIP_SLOTS]
        )
        return True

    async def ensure_player(self, openid: str) -> bool:
        async with self.uow.transaction():
            return await self.create_player_if_missing(openid)

    async def wallet(self, openid: str) -> Wallet:
        w = await self.repository.wallet.get_or_none(player_id=openid)
        if w is None:
            w = await self.repository.wallet.create(player_id=openid)
        return w

    async def equipped(self, openid: str) -> dict[str, Equipped]:
        rows = {e.slot: e for e in await self.repository.equipped.filter(player_id=openid)}
        for slot in EQUIP_SLOTS:
            if slot not in rows:
                rows[slot] = await self.repository.equipped.create(player_id=openid, slot=slot)
        return rows

    async def read_pity(self, openid: str) -> int:
        row = await self.repository.pity.get_or_none(player_id=openid)
        return int(row.value) if row else 0

    async def write_pity(self, openid: str, value: int) -> int:
        stored = max(0, int(value))
        row = await self.repository.pity.get_or_none(player_id=openid)
        if row is None:
            await self.repository.pity.create(player_id=openid, value=stored)
        else:
            row.value = stored
            await self.repository.save(row, update_fields=["value"])
        return stored
