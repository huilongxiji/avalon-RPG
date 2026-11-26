from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from avalon_server.domains.players.context import GameContext
from avalon_contracts.rules.prop import PropDef

from avalon_server.domains.inventory.repositories import WarehouseServiceRepository


class WarehouseService:
    """管理道具库存数量、显示序号和名称查询；由调用方组合业务事务。"""

    def __init__(self, *, context: GameContext, repository: WarehouseServiceRepository) -> None:
        self.context = context
        self.repository = repository

    async def quantity(self, openid: str, prop_id: int) -> int:
        row = await self.repository.warehouse_item.get_or_none(player_id=openid, prop_id=prop_id)
        return row.quantity if row else 0

    async def add_warehouse(self, openid: str, prop_id: int, quantity: int) -> int:
        row = await self.repository.warehouse_item.get_or_none(player_id=openid, prop_id=prop_id)
        if row is None:
            slots = await self.repository.warehouse_item.filter(player_id=openid).values_list(
                "slot", flat=True
            )
            await self.repository.warehouse_item.create(
                player_id=openid, prop_id=prop_id, quantity=quantity, slot=max(slots, default=0) + 1
            )
            return quantity
        row.quantity += quantity
        await self.repository.save(row, update_fields=["quantity"])
        return row.quantity

    async def _renumber(self, openid: str) -> None:
        rows = await self.repository.warehouse_item.filter(player_id=openid).order_by(
            "slot", "prop_id"
        )
        for index, row in enumerate(rows, start=1):
            if row.slot != index:
                row.slot = index
                await self.repository.save(row, update_fields=["slot"])

    async def take_quantity(self, openid: str, prop_id: int, quantity: int) -> None:
        row = await self.repository.warehouse_item.get_or_none(player_id=openid, prop_id=prop_id)
        if row is None:
            return
        left = row.quantity - quantity
        if left <= 0:
            await self.repository.delete(row)
            await self._renumber(openid)
        else:
            row.quantity = left
            await self.repository.save(row, update_fields=["quantity"])

    async def find_prop(self, openid: str, key: str) -> PropDef | None:
        """按仓库格子编号或道具名找道具。"""
        text = key.strip()
        if text.isdigit():
            row = await self.repository.warehouse_item.get_or_none(player_id=openid, slot=int(text))
            return self.context.prop(row.prop_id) if row else None
        return self.context.prop_by_name(text)
