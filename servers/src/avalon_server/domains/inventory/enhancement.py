from __future__ import annotations

from typing import TYPE_CHECKING

from avalon_server.domains.inventory.repositories import EnhancementServiceRepository

if TYPE_CHECKING:
    from avalon_server.domains.adventure.catalog import AdventureRules
    from avalon_server.domains.economy.wallet import WalletService
    from avalon_server.domains.inventory.equipment import EquipmentPolicy
    from avalon_server.domains.inventory.items import InventoryService
    from avalon_server.domains.inventory.props import PropService
    from avalon_server.domains.players.context import GameContext
    from avalon_server.domains.players.service import PlayerService
    from avalon_server.domains.players.state import PlayerState
    from avalon_server.domains.players.tuning import TuningPolicy
    from avalon_server.infrastructure.unit_of_work import CoreUnitOfWork
from avalon_contracts.api.game_results import EnhanceResult, TemperResult
from avalon_server.domains.common.constants import ENHANCE_CHARM_EFFECTS, EQUIP_SLOT_LABELS
from avalon_server.domains.common.transactions import Rollback
from avalon_server.domains.inventory.models import EnhancePreview, TemperPlan
from avalon_server.domains.inventory.policies import _bad_cost


class EnhancementService:
    """原子地结算装备强化与淬炼的扣费、道具和数值变更。"""

    def __init__(
        self,
        *,
        bag: InventoryService,
        catalog: AdventureRules,
        context: GameContext,
        equipment: EquipmentPolicy,
        players: PlayerService,
        props: PropService,
        state: PlayerState,
        tuning: TuningPolicy,
        uow: CoreUnitOfWork,
        wallet: WalletService,
        repository: EnhancementServiceRepository,
    ) -> None:
        self.bag = bag
        self.catalog = catalog
        self.context = context
        self.equipment = equipment
        self.players = players
        self.props = props
        self.state = state
        self.tuning = tuning
        self.uow = uow
        self.wallet = wallet
        self.repository = repository

    async def enhance_equipped(
        self,
        openid: str,
        slot: str,
        costs: int | list[int],
        new_level: int | None = None,
        failed_at: int | None = None,
        protect_pct: int = 0,
    ) -> EnhanceResult:
        """扣代币、写入新的强化等级（判定已经由调用方做好）。"""
        if slot not in EQUIP_SLOT_LABELS:
            return EnhanceResult(ok=False, error="bad_slot")
        steps = [costs] if isinstance(costs, int) else list(costs)
        if not steps or any((_bad_cost(c) for c in steps)):
            return EnhanceResult(ok=False, error="bad_qty", slot=slot)
        total = sum(steps)
        async with self.uow.transaction():
            e = await self.bag.worn_slot(openid, slot)
            if e is None:
                return EnhanceResult(ok=False, error="no_user", slot=slot)
            if e.item_id is None:
                return EnhanceResult(ok=False, error="empty", slot=slot)
            (name, level) = (self.context.item_name(e.item_id), e.enhance)
            if slot == "gem":
                return EnhanceResult(ok=False, error="not_enhanceable", slot=slot, name=name)
            target = level + len(steps) if new_level is None else new_level
            if target < level:
                return EnhanceResult(
                    ok=False, error="bad_qty", slot=slot, name=name, old_level=level
                )
            balance = int((await self.state.wallet(openid)).coins)
            if balance < total:
                return EnhanceResult(
                    ok=False,
                    error="no_coins",
                    slot=slot,
                    name=name,
                    old_level=level,
                    cost=total,
                    coins=balance,
                )
            refund = 0
            if failed_at is not None and 0 < protect_pct <= 100:
                refund = self.equipment.enhance_step_cost(failed_at) * protect_pct // 100
            coins = await self.wallet.credit_coins(openid, refund - total)
            e.enhance = target
            await self.repository.save(e, update_fields=["enhance"])
            return EnhanceResult(
                ok=True,
                slot=slot,
                name=name,
                old_level=level,
                new_level=target,
                cost=total,
                coins=coins,
                failed_at=failed_at,
                refund=refund,
            )

    async def temper_equipped(
        self, openid: str, slot: str, gem_name: str, cost: int, added: int
    ) -> TemperResult:
        try:
            "消耗隐秘宝石 1 颗和代币，淬炼度 +added（上限 10%）。淬炼度跟着装备走，卸下时回到对应的背包格。"
            if slot not in EQUIP_SLOT_LABELS:
                return TemperResult(ok=False, error="bad_slot")
            if slot == "gem":
                return TemperResult(ok=False, error="not_temperable", slot=slot)
            if _bad_cost(cost):
                return TemperResult(ok=False, error="bad_cost", slot=slot)
            if _bad_cost(added):
                return TemperResult(ok=False, error="bad_qty", slot=slot)
            async with self.uow.transaction():
                e = await self.bag.worn_slot(openid, slot)
                if e is None:
                    return TemperResult(ok=False, error="no_user", slot=slot)
                if e.item_id is None:
                    return TemperResult(ok=False, error="empty", slot=slot)
                (name, level, old) = (self.context.item_name(e.item_id), e.enhance, e.temper)
                if old >= self.tuning.value("temper_cap_pct"):
                    return TemperResult(
                        ok=False, error="capped", slot=slot, name=name, enhance=level, temper=old
                    )
                (error, _) = await self.bag.take_from_inventory(openid, gem_name, 1)
                if error:
                    raise Rollback(
                        TemperResult(
                            ok=False,
                            error="no_gem" if error == "not_enough" else error,
                            slot=slot,
                            name=name,
                            enhance=level,
                            temper=old,
                        )
                    )
                balance = int((await self.state.wallet(openid)).coins)
                if balance < cost:
                    raise Rollback(
                        TemperResult(
                            ok=False,
                            error="no_coins",
                            slot=slot,
                            name=name,
                            enhance=level,
                            temper=old,
                            cost=cost,
                            coins=balance,
                        )
                    )
                new = min(self.tuning.value("temper_cap_pct"), old + added)
                coins = await self.wallet.credit_coins(openid, -cost)
                e.temper = new
                await self.repository.save(e, update_fields=["temper"])
                return TemperResult(
                    ok=True,
                    slot=slot,
                    name=name,
                    enhance=level,
                    temper=new,
                    added=new - old,
                    cost=cost,
                    coins=coins,
                )
        except Rollback as rollback:
            return rollback.result

    async def enhance_preview(self, openid: str, slot: str) -> EnhancePreview | None:
        worn = await self.bag.get_equipped(openid, slot)
        if worn is None:
            return None
        (name, level, _) = worn
        charms = await self.props.peek_prop_buffs(openid, ENHANCE_CHARM_EFFECTS)
        bless = charms.get("enhance_bless", (0, ""))[0]
        return EnhancePreview(
            name=name,
            level=level,
            chance=min(1.0, self.equipment.enhance_success_chance(level) + bless / 100),
            cost=self.equipment.enhance_step_cost(level),
        )

    async def enhance(self, openid: str, slot: str, target: int | None = None) -> EnhanceResult:
        async with self.uow.transaction():
            "强化到 target 级（不写就是 +1）：逐级判定，用上待生效的强化符咒，成功扣费后清掉符咒。"
            worn = await self.bag.get_equipped(openid, slot)
            if worn is None:
                return EnhanceResult(
                    ok=False,
                    error="empty" if await self.players.user_exists(openid) else "no_user",
                    slot=slot,
                )
            (name, level, _) = worn
            if slot == "gem":
                return EnhanceResult(ok=False, error="not_enhanceable", slot=slot, name=name)
            target = level + 1 if target is None else target
            if target <= level:
                return EnhanceResult(ok=False, error="bad_qty", slot=slot, old_level=level)
            planned_total = sum(self.equipment.enhance_cost_to(level, target))
            balance = int((await self.state.wallet(openid)).coins)
            if balance < planned_total:
                return EnhanceResult(
                    ok=False,
                    error="no_coins",
                    slot=slot,
                    name=name,
                    old_level=level,
                    cost=planned_total,
                    coins=balance,
                )
            charms = await self.props.peek_prop_buffs(openid, ENHANCE_CHARM_EFFECTS)
            bless = charms.get("enhance_bless", (0, ""))[0]
            protect = charms.get("enhance_protect", (0, ""))[0]
            miracle = charms.get("enhance_miracle", (0, ""))[0]
            if bless > 0:

                def roll(lv: int) -> bool:
                    return self.context.random.random() < min(
                        1.0, self.equipment.enhance_success_chance(lv) + bless / 100
                    )
            else:
                roll = self.equipment.attempt_enhance
            (new_level, spent, failed_at) = self.equipment.enhance_progress(level, target, roll)
            if failed_at is None and miracle > 0 and (self.context.random.random() * 100 < miracle):
                new_level += 1
            result = await self.enhance_equipped(
                openid, slot, spent, new_level, failed_at, protect_pct=protect
            )
            if result.ok:
                await self.props.clear_prop_buffs(openid, ENHANCE_CHARM_EFFECTS)
            return result

    def temper_plan(self, name: str) -> TemperPlan:
        dungeon = self.catalog.item_dungeon_id(name)
        if dungeon < self.tuning.value("temper_base_dungeon"):
            return TemperPlan(error="low_dungeon")
        gem = self.catalog.dungeon_hidden_gem(dungeon)
        if not gem:
            return TemperPlan(error="no_gem_config")
        crafted = self.catalog.is_crafted_item(name)
        return TemperPlan(
            gem=gem,
            baseline=self.equipment.temper_baseline_level(dungeon, crafted),
            cost=self.equipment.temper_coin_cost(dungeon, crafted),
        )

    async def temper(self, openid: str, slot: str) -> tuple[TemperResult, TemperPlan]:
        async with self.uow.transaction():
            "淬炼身上这件装备：检查副本门槛，随机 +1~5%。"
            worn = await self.bag.get_equipped(openid, slot)
            if worn is None:
                error = "empty" if await self.players.user_exists(openid) else "no_user"
                return (TemperResult(ok=False, error=error, slot=slot), TemperPlan())
            (name, level, current) = worn
            if current >= self.tuning.value("temper_cap_pct"):
                return (
                    TemperResult(
                        ok=False,
                        error="capped",
                        slot=slot,
                        name=name,
                        enhance=level,
                        temper=current,
                    ),
                    TemperPlan(),
                )
            plan = self.temper_plan(name)
            if plan.error:
                return (
                    TemperResult(
                        ok=False,
                        error=plan.error,
                        slot=slot,
                        name=name,
                        enhance=level,
                        temper=current,
                    ),
                    plan,
                )
            added = self.context.random.randint(
                self.tuning.value("temper_roll_min"), self.tuning.value("temper_roll_max")
            )
            return (await self.temper_equipped(openid, slot, plan.gem, plan.cost, added), plan)
