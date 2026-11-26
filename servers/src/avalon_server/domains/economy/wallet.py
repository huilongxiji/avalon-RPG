from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from avalon_server.domains.players.state import PlayerState
    from avalon_server.infrastructure.unit_of_work import CoreUnitOfWork
from avalon_contracts.api.game_results import AdjustResult

from avalon_server.domains.economy.repositories import WalletServiceRepository
from avalon_server.domains.players.policies import Ok, _bad_amount


class WalletService:
    """管理玩家代币与世界币的余额和原子收支。"""

    def __init__(
        self, *, state: PlayerState, uow: CoreUnitOfWork, repository: WalletServiceRepository
    ) -> None:
        self.state = state
        self.uow = uow
        self.repository = repository

    async def credit_coins(self, openid: str, amount: int) -> int:
        w = await self.state.wallet(openid)
        w.coins = int(w.coins) + amount
        await self.repository.save(w, update_fields=["coins"])
        return int(w.coins)

    async def add_coins(self, openid: str, amount: int) -> Ok:
        if _bad_amount(amount):
            return (False, "bad_qty", 0)
        async with self.uow.transaction():
            if not await self.repository.player.exists(openid=openid):
                return (False, "no_user", 0)
            return (True, None, await self.credit_coins(openid, amount))

    async def remove_coins(self, openid: str, amount: int | None) -> AdjustResult:
        if amount is not None and _bad_amount(amount):
            return AdjustResult(ok=False, error="bad_qty")
        async with self.uow.transaction():
            if not await self.repository.player.exists(openid=openid):
                return AdjustResult(ok=False, error="no_user")
            w = await self.state.wallet(openid)
            take = int(w.coins) if amount is None else min(int(w.coins), amount)
            w.coins = int(w.coins) - take
            await self.repository.save(w, update_fields=["coins"])
            return AdjustResult(ok=True, removed=take, current=int(w.coins))

    async def credit_world_coins(self, openid: str, amount: int) -> int:
        w = await self.state.wallet(openid)
        w.world_coins = int(w.world_coins) + amount
        await self.repository.save(w, update_fields=["world_coins"])
        return int(w.world_coins)

    async def add_world_coins(self, openid: str, amount: int) -> Ok:
        """加世界币（世界BOSS排名奖励等），无上限。"""
        if _bad_amount(amount):
            return (False, "bad_qty", 0)
        async with self.uow.transaction():
            if not await self.repository.player.exists(openid=openid):
                return (False, "no_user", 0)
            return (True, None, await self.credit_world_coins(openid, amount))

    async def remove_world_coins(self, openid: str, amount: int | None) -> AdjustResult:
        """扣除世界币，最少扣到 0；amount 为 None 时清零。"""
        if amount is not None and _bad_amount(amount):
            return AdjustResult(ok=False, error="bad_qty")
        async with self.uow.transaction():
            if not await self.repository.player.exists(openid=openid):
                return AdjustResult(ok=False, error="no_user")
            w = await self.state.wallet(openid)
            take = int(w.world_coins) if amount is None else min(int(w.world_coins), amount)
            w.world_coins = int(w.world_coins) - take
            await self.repository.save(w, update_fields=["world_coins"])
        return AdjustResult(ok=True, removed=take, current=int(w.world_coins))
