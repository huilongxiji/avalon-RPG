from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from avalon_server.domains.adventure.catalog import AdventureRules
    from avalon_server.domains.economy.wallet import WalletService
    from avalon_server.domains.inventory.items import InventoryService
    from avalon_server.domains.inventory.stock import WarehouseService
    from avalon_server.domains.players.checkin import CheckinService
    from avalon_server.domains.players.context import GameContext
    from avalon_server.domains.players.service import PlayerService
    from avalon_server.domains.players.state import PlayerState
    from avalon_server.domains.players.tuning import TuningPolicy
    from avalon_server.infrastructure.unit_of_work import CoreUnitOfWork
import hashlib
import secrets

from avalon_contracts.api.game_results import (
    BuyResult,
    GiftBoxInfo,
    PropResult,
    WarehouseRow,
    WorldShopResult,
)
from avalon_server.domains.common.constants import (
    DUNGEON_CHARM_EFFECTS,
    ENHANCE_CHARM_EFFECTS,
    LURE_KINDS,
)
from avalon_server.domains.common.transactions import Rollback
from avalon_server.domains.inventory.policies import (
    FRAGMENT_NAME,
    GIFT_BOX_NAME,
    _bad,
    _opened,
    _redeem_code_text,
)
from avalon_server.domains.inventory.repositories import PropServiceRepository


class PropService:
    """执行道具效果、限次兑换、商城购买和道具合成。"""

    def __init__(
        self,
        *,
        bag: InventoryService,
        catalog: AdventureRules,
        checkin: CheckinService,
        context: GameContext,
        players: PlayerService,
        state: PlayerState,
        stock: WarehouseService,
        tuning: TuningPolicy,
        uow: CoreUnitOfWork,
        wallet: WalletService,
        repository: PropServiceRepository,
    ) -> None:
        self.bag = bag
        self.catalog = catalog
        self.checkin = checkin
        self.context = context
        self.players = players
        self.state = state
        self.stock = stock
        self.tuning = tuning
        self.uow = uow
        self.wallet = wallet
        self.repository = repository

    async def list_warehouse(self, openid: str) -> list[WarehouseRow]:
        rows = await self.repository.warehouse_item.filter(
            player_id=openid, quantity__gt=0
        ).order_by("slot")
        return [
            WarehouseRow(
                slot=r.slot,
                name=self.context.prop(r.prop_id).name if self.context.prop(r.prop_id) else "",
                quantity=r.quantity,
            )
            for r in rows
        ]

    async def warehouse_quantity(self, openid: str, name: str) -> int:
        found = self.context.prop_by_name(name)
        return 0 if found is None else await self.stock.quantity(openid, found.id)

    async def grant_prop(self, openid: str, name: str, quantity: int) -> PropResult:
        if _bad(quantity):
            return PropResult(ok=False, error="bad_qty")
        async with self.uow.transaction():
            if not await self.repository.player.exists(openid=openid):
                return PropResult(ok=False, error="no_user")
            found = self.context.prop_by_name(name)
            if found is None:
                return PropResult(ok=False, error="unknown")
            return PropResult(
                ok=True,
                name=found.name,
                quantity=await self.stock.add_warehouse(openid, found.id, quantity),
            )

    async def remove_prop(self, openid: str, name: str, amount: int | None):
        """扣除仓库道具，最少扣到 0；amount 为 None 时清空。"""
        from avalon_contracts.api.game_results import AdjustResult

        if amount is not None and _bad(amount):
            return AdjustResult(ok=False, error="bad_qty")
        async with self.uow.transaction():
            if not await self.repository.player.exists(openid=openid):
                return AdjustResult(ok=False, error="no_user")
            found = self.context.prop_by_name(name)
            if found is None:
                return AdjustResult(ok=False, error="unknown")
            held = await self.stock.quantity(openid, found.id)
            take = held if amount is None else min(held, amount)
            if take > 0:
                await self.stock.take_quantity(openid, found.id, take)
        return AdjustResult(ok=True, removed=take, current=held - take)

    def find_gift_box(self, dungeon_name: str) -> GiftBoxInfo | None:
        """按副本名找随机礼盒道具（效果 equip、所属副本是这个副本）。"""
        found = next(
            (
                p
                for p in sorted(self.context.rules().props.values(), key=lambda p: p.id)
                if p.effect == "equip" and p.dungeon == dungeon_name
            ),
            None,
        )
        return GiftBoxInfo(name=found.name, value=found.value) if found else None

    async def buy_prop(self, openid: str, name: str, cost: int, quantity: int = 1) -> BuyResult:
        """花代币购买道具入仓库。"""
        if _bad(cost) or _bad(quantity):
            return BuyResult(ok=False, error="bad_qty")
        total_cost = cost * quantity
        async with self.uow.transaction():
            if not await self.repository.player.exists(openid=openid):
                return BuyResult(ok=False, error="no_user", name=name)
            found = self.context.prop_by_name(name)
            if found is None:
                return BuyResult(ok=False, error="unknown", name=name)
            balance = int((await self.state.wallet(openid)).coins)
            if balance < total_cost:
                return BuyResult(
                    ok=False, error="no_coins", name=name, cost=total_cost, coins=balance
                )
            coins = await self.wallet.credit_coins(openid, -total_cost)
            total = await self.stock.add_warehouse(openid, found.id, quantity)
        return BuyResult(ok=True, name=found.name, cost=total_cost, coins=coins, quantity=total)

    async def shop_exp_status(self, openid: str) -> dict:
        """世界币商城的副本经验加成：已买次数、当前等级最多可买次数（等级 ÷ 每多少级）、现在一共加成多少 %。"""
        conf = self.tuning.value("world_shop_exp")
        player = await self.state.get_player(openid)
        row = await self.repository.shop_exp.get_or_none(player_id=openid)
        bought = int(row.bought) if row else 0
        level = int(player.level) if player else 0
        return {"price": int(conf["price"]), "pct": int(conf["pct"]), "levels": int(conf["levels"]),
                "bought": bought, "limit": level // max(1, int(conf["levels"])), "level": level,
                "exp_pct": bought * int(conf["pct"])}

    async def shop_exp_pct(self, openid: str) -> int:
        """副本经验额外加成 %（世界币商城买的，永久）。"""
        row = await self.repository.shop_exp.get_or_none(player_id=openid)
        return int(row.bought) * int(self.tuning.value("world_shop_exp")["pct"]) if row else 0

    async def _buy_shop_exp(self, openid: str, quantity: int) -> WorldShopResult:
        name = "副本经验加成"
        async with self.uow.transaction():
            if not await self.repository.player.exists(openid=openid):
                return WorldShopResult(ok=False, error="no_user")
            status = await self.shop_exp_status(openid)
            detail = {"name": name, "kind": "exp", "quantity": quantity, "bought": status["bought"],
                      "limit": status["limit"], "level": status["level"], "exp_pct": status["exp_pct"],
                      "levels": status["levels"]}
            if status["bought"] + quantity > status["limit"]:
                return WorldShopResult(ok=False, error="limit", **detail)
            balance = int((await self.state.wallet(openid)).world_coins)
            cost = status["price"] * quantity
            if balance < cost:
                return WorldShopResult(ok=False, error="no_coins", cost=cost, world_coins=balance, **detail)
            await self.wallet.credit_world_coins(openid, -cost)
            row = await self.repository.shop_exp.get_or_none(player_id=openid)
            if row is None:
                row = await self.repository.shop_exp.create(player_id=openid, bought=quantity)
            else:
                row.bought = int(row.bought) + quantity
                await self.repository.save(row, update_fields=["bought"])
            bought = int(row.bought)
            return WorldShopResult(
                ok=True, name=name, kind="exp", quantity=quantity, cost=cost, world_coins=balance - cost,
                bought=bought, limit=status["limit"], level=status["level"], exp_pct=bought * status["pct"],
                levels=status["levels"],
            )

    async def buy_world_prop(self, openid: str, index: int, quantity: int = 1) -> WorldShopResult:
        """世界币商城：1=强化道具随机礼盒、2=副本道具随机礼盒（单价见设定），3=永久副本经验加成。"""
        if index not in (1, 2, 3):
            return WorldShopResult(ok=False, error="bad_index")
        if _bad(quantity):
            return WorldShopResult(ok=False, error="bad_qty")
        if index == 3:
            return await self._buy_shop_exp(openid, quantity)
        name = self.tuning.value("world_shop_items")[index - 1]
        async with self.uow.transaction():
            if not await self.repository.player.exists(openid=openid):
                return WorldShopResult(ok=False, error="no_user")
            box = self.context.prop_by_name(name)
            if box is None:
                return WorldShopResult(ok=False, error="unknown", name=name)
            w = await self.state.wallet(openid)
            balance = int(w.world_coins)
            cost = self.tuning.value("world_shop_price") * quantity
            if balance < cost:
                return WorldShopResult(
                    ok=False,
                    error="no_coins",
                    name=name,
                    quantity=quantity,
                    cost=cost,
                    world_coins=balance,
                )
            await self.wallet.credit_world_coins(openid, -cost)
            total = await self.stock.add_warehouse(openid, box.id, quantity)
            return WorldShopResult(
                ok=True, name=name, quantity=total, cost=cost, world_coins=balance - cost
            )

    async def _set_buff(self, openid: str, effect: str, amount: int, note: str = "") -> None:
        """同类符咒（强化类 / 副本类）只生效一种：新用的覆盖之前的。"""
        category = (
            ENHANCE_CHARM_EFFECTS if effect in ENHANCE_CHARM_EFFECTS else DUNGEON_CHARM_EFFECTS
        )
        await self.repository.prop_buff.filter(player_id=openid, effect__in=list(category)).delete()
        await self.repository.prop_buff.create(
            player_id=openid, effect=effect, amount=amount, note=note
        )

    async def _read_buffs(
        self, openid: str, effects: tuple[str, ...]
    ) -> dict[str, tuple[int, str]]:
        if not effects:
            return {}
        rows = await self.repository.prop_buff.filter(player_id=openid, effect__in=list(effects))
        return {r.effect: (r.amount, r.note) for r in rows}

    async def peek_prop_buffs(
        self, openid: str, effects: tuple[str, ...]
    ) -> dict[str, tuple[int, str]]:
        return await self._read_buffs(openid, effects)

    async def _take_buffs(
        self, openid: str, effects: tuple[str, ...]
    ) -> dict[str, tuple[int, str]]:
        buffs = await self._read_buffs(openid, effects)
        if buffs:
            await self.repository.prop_buff.filter(
                player_id=openid, effect__in=list(buffs)
            ).delete()
        return buffs

    async def take_prop_buffs(
        self, openid: str, effects: tuple[str, ...]
    ) -> dict[str, tuple[int, str]]:
        """读取并清除待生效符咒（副本/强化开始时调用）。"""
        async with self.uow.transaction():
            return await self._take_buffs(openid, effects)

    async def clear_prop_buffs(self, openid: str, effects: tuple[str, ...]) -> None:
        if not effects:
            return
        async with self.uow.transaction():
            await self.repository.prop_buff.filter(
                player_id=openid, effect__in=list(effects)
            ).delete()

    async def set_last_challenge(self, openid: str, dungeon_id: int, monster_id: str) -> None:
        """记录最近一次副本主战遇到的怪（锁影符重复挑战用）。"""
        async with self.uow.transaction():
            row = await self.repository.last_challenge.get_or_none(player_id=openid)
            if row is None:
                await self.repository.last_challenge.create(
                    player_id=openid, dungeon_id=dungeon_id, monster_id=monster_id
                )
            else:
                (row.dungeon_id, row.monster_id) = (dungeon_id, monster_id)
                await self.repository.save(row)

    async def get_last_challenge(self, openid: str) -> tuple[int, str] | None:
        row = await self.repository.last_challenge.get_or_none(player_id=openid)
        return (row.dungeon_id, row.monster_id) if row else None

    def _roll_equip_box(self, pools: dict[str, list[str]]) -> str | None:
        weighted = [
            (weight, names)
            for (kind, weight) in self.tuning.value("equip_kind_weights")
            if (names := pools.get(kind, []))
        ]
        if not weighted:
            return None
        total = sum((w for (w, _) in weighted))
        roll = self.context.random.randrange(total)
        acc = 0
        for weight, names in weighted:
            acc += weight
            if roll < acc:
                return self.context.random.choice(names)
        return self.context.random.choice(weighted[-1][1])

    async def prop_effect(self, openid: str, key: str) -> str:
        """仓库道具的效果代号（使用指令按效果解析参数用）。"""
        found = await self.stock.find_prop(openid, key)
        return found.effect if found else ""

    async def use_prop(
        self, openid: str, key: str, quantity: int = 1, choice: str = ""
    ) -> PropResult:
        try:
            if _bad(quantity):
                return PropResult(ok=False, error="bad_qty")
            async with self.uow.transaction():
                player = await self.state.get_player(openid)
                if player is None:
                    return PropResult(ok=False, error="no_user")
                found = await self.stock.find_prop(openid, key)
                if found is None:
                    return PropResult(ok=False, error="unknown")
                (name, effect, blurb) = (found.name, found.effect, found.blurb)

                def fail(error: str, **kw) -> Rollback:
                    return Rollback(PropResult(ok=False, error=error, name=name, blurb=blurb, **kw))

                if effect in ("fragment", "material"):
                    return PropResult(ok=False, error="material", name=name, blurb=blurb)
                if effect == "boss_choice" and (not choice.strip()):
                    return PropResult(ok=False, error="need_name", name=name, blurb=blurb)
                held = await self.stock.quantity(openid, found.id)
                if held <= 0:
                    return PropResult(ok=False, error="empty", name=name, blurb=blurb)
                if held < quantity:
                    return PropResult(
                        ok=False, error="short", name=name, quantity=held, blurb=blurb
                    )
                await self.stock.take_quantity(openid, found.id, quantity)

                def ok(detail: str, qty: int = quantity) -> PropResult:
                    return PropResult(ok=True, name=name, quantity=qty, detail=detail, blurb=blurb)

                if effect == "boss_choice":
                    picked = choice.strip()
                    if picked not in self.catalog.boss_equipment(found.dungeon or ""):
                        raise fail("bad_choice")
                    added = await self.bag.add_to_inventory(openid, picked, quantity)
                    if not added.ok:
                        raise fail(added.error or "", detail=picked)
                    return ok(f"获得 {picked} x{quantity}")
                if effect == "box":
                    choices = sorted(
                        (
                            p
                            for p in self.context.rules().props.values()
                            if p.effect in ("stamina", "exp", "coins")
                        ),
                        key=lambda p: p.id,
                    )
                    if not choices:
                        raise fail("empty")
                    counts: dict[str, int] = {}
                    for _ in range(quantity):
                        gained = self.context.random.choice(choices)
                        counts[gained.name] = counts.get(gained.name, 0) + 1
                        await self.stock.add_warehouse(openid, gained.id, 1)
                    return ok(f"开出 {_opened(counts)}")
                if effect == "equip":
                    pools = self.catalog.equipment_by_kind(found.dungeon or "")
                    if not any(pools.values()):
                        raise fail("no_equip")
                    counts = {}
                    for _ in range(quantity):
                        picked = self._roll_equip_box(pools)
                        if not picked:
                            raise fail("no_equip")
                        added = await self.bag.add_to_inventory(openid, picked, 1)
                        if not added.ok:
                            raise fail(added.error or "")
                        counts[picked] = counts.get(picked, 0) + 1
                    return ok(f"开出 {_opened(counts)}")
                if effect == "exp_pct":
                    gain = (
                        self.players.exp_to_next_for(player.level) * found.amount * quantity // 100
                    )
                    (level, _, _, gained) = await self.players.apply_experience(player, gain)
                    detail = f"获得 {gain} 经验"
                    if gained:
                        detail += f"，升级 +{gained}，当前 {level} 级"
                    return ok(detail)
                if effect == "makeup_checkin":
                    result = await self.checkin.apply_makeup(openid, quantity)
                    if not result.ok:
                        raise fail(result.error or "")
                    refund = quantity - result.days
                    if refund > 0:
                        await self.stock.add_warehouse(openid, found.id, refund)
                    detail = f"补签 {result.days} 天，获得 {result.gained} 体力"
                    if result.restored:
                        detail += "，已恢复连续签到"
                    elif result.owed > 0:
                        detail += f"，还缺 {result.owed} 天"
                    return ok(detail, result.days)
                if effect in ("box_strengthen", "box_dungeon"):
                    pool = (
                        self.tuning.value("enhance_box_pool")
                        if effect == "box_strengthen"
                        else self.tuning.value("dungeon_box_pool")
                    )
                    picks = [
                        (p, w)
                        for (pool_name, w) in pool
                        if (p := self.context.prop_by_name(pool_name)) is not None
                    ]
                    if not picks:
                        raise fail("empty")
                    counts = {}
                    for gained in self.context.random.choices(
                        [p for (p, _) in picks], weights=[w for (_, w) in picks], k=quantity
                    ):
                        counts[gained.name] = counts.get(gained.name, 0) + 1
                        await self.stock.add_warehouse(openid, gained.id, 1)
                    return ok(f"开出 {_opened(counts)}")
                if effect in ENHANCE_CHARM_EFFECTS:
                    amount = found.amount * quantity
                    await self._set_buff(openid, effect, amount)
                    return ok(
                        {
                            "enhance_bless": f"下次强化成功率+{amount}%",
                            "enhance_protect": f"下次强化失败返还{amount}%代币",
                            "enhance_miracle": f"下次强化{min(100, amount)}%概率额外升1级",
                        }[effect]
                    )
                if effect == "dungeon_lure":
                    kind = LURE_KINDS.get(choice.strip())
                    if kind is None:
                        raise fail("need_kind")
                    if quantity > 1:
                        await self.stock.add_warehouse(openid, found.id, quantity - 1)
                    await self._set_buff(openid, effect, 1, kind)
                    suffix = "（单次仅消耗1张，其余已退回）" if quantity > 1 else ""
                    return ok(f"下次副本挑战强制遇到{choice.strip()}{suffix}", 1)
                if effect == "dungeon_cross":
                    if not choice.strip():
                        raise fail("need_monster")
                    m = self.catalog.find_monster(choice.strip())
                    if m is None:
                        raise fail("bad_monster")
                    if self.catalog.cross_dungeon_for(m.id, player.level) is None:
                        raise fail("locked")
                    if quantity > 1:
                        await self.stock.add_warehouse(openid, found.id, quantity - 1)
                    suffix = "（单次仅消耗1张，其余已退回）" if quantity > 1 else ""
                    return ok(f"已选择怪物 {m.name}{suffix}", 1)
                if effect in DUNGEON_CHARM_EFFECTS:
                    if quantity > 1:
                        await self.stock.add_warehouse(openid, found.id, quantity - 1)
                    await self._set_buff(openid, effect, found.amount)
                    suffix = "（单次仅消耗1张，其余已退回）" if quantity > 1 else ""
                    return ok(f"已生效，将在下次副本挑战时消耗{suffix}", 1)
                amount = found.amount * quantity
                if effect == "stamina":
                    current = min(self.tuning.value("stamina_cap"), player.stamina + amount)
                    added_stamina = current - player.stamina
                    if added_stamina <= 0:
                        raise fail("stamina_full")
                    player.stamina = current
                    await self.repository.save(player, update_fields=["stamina"])
                    return ok(f"恢复体力 {added_stamina}，当前 {current}")
                if effect == "coins":
                    current = await self.wallet.credit_coins(openid, amount)
                    return ok(f"获得代币 {amount}，当前 {current}")
                if effect == "exp":
                    (level, current_exp, need, gained) = await self.players.apply_experience(
                        player, amount
                    )
                    extra = f"，升级 {gained}" if gained else ""
                    return ok(f"获得经验 {amount}，等级 {level}（{current_exp}/{need}）{extra}")
                raise fail("unknown")
        except Rollback as rollback:
            return rollback.result

    def list_prop_recipes(self) -> list[dict]:
        """保留旧版字段，并返回每份成品 quantity；请求数量表示合成份数。"""
        recipes = [
            {
                "id": r.id,
                "name": r.output,
                "quantity": r.quantity,
                "inputs": [{"name": i.name, "quantity": i.quantity} for i in r.inputs],
            }
            for r in sorted(self.context.rules().prop_recipes.values(), key=lambda r: r.id)
        ]
        if not any((r["name"] == GIFT_BOX_NAME for r in recipes)):
            recipes.append(
                {
                    "name": GIFT_BOX_NAME,
                    "quantity": 1,
                    "inputs": [
                        {"name": FRAGMENT_NAME, "quantity": self.tuning.value("fragment_cost")}
                    ],
                }
            )
        return recipes

    def _recipe_for(self, output_name: str) -> dict | None:
        return next((r for r in self.list_prop_recipes() if r["name"] == output_name), None)

    async def craft_prop(self, openid: str, output_name: str, quantity: int = 1) -> PropResult:
        """按配方合成道具，可以一次合成多份。"""
        recipe = self._recipe_for(output_name.strip())
        if recipe is None:
            return PropResult(ok=False, error="unknown", name=output_name)
        if _bad(quantity):
            return PropResult(ok=False, error="bad_qty", name=output_name)
        async with self.uow.transaction():
            if not await self.repository.player.exists(openid=openid):
                return PropResult(ok=False, error="no_user")
            output = self.context.prop_by_name(recipe["name"])
            if output is None:
                return PropResult(ok=False, error="unknown", name=recipe["name"])
            needed: list[tuple[int, int]] = []
            for entry in recipe["inputs"]:
                material = self.context.prop_by_name(entry["name"])
                if material is None:
                    return PropResult(ok=False, error="unknown", name=entry["name"])
                want = int(entry["quantity"]) * quantity
                held = await self.stock.quantity(openid, material.id)
                if held < want:
                    return PropResult(
                        ok=False, error="short", name=entry["name"], quantity=held, detail=str(want)
                    )
                needed.append((material.id, want))
            for prop_id, want in needed:
                await self.stock.take_quantity(openid, prop_id, want)
            total = await self.stock.add_warehouse(
                openid, output.id, quantity * int(recipe.get("quantity", 1))
            )
        return PropResult(ok=True, name=output.name, quantity=total)

    async def create_redeem_code(self, name: str, quantity: int, blocked: set[str]) -> PropResult:
        if _bad(quantity):
            return PropResult(ok=False, error="bad_qty")
        async with self.uow.transaction():
            found = self.context.prop_by_name(name)
            if found is None:
                return PropResult(ok=False, error="unknown")
            banned = {item.strip() for item in blocked if item.strip()}
            code = ""
            for _ in range(32):
                candidate = _redeem_code_text(hashlib.md5(secrets.token_bytes(32)).digest())
                if candidate in banned or await self.repository.redeem_code.exists(code=candidate):
                    continue
                code = candidate
                break
            if not code:
                return PropResult(ok=False, error="busy", name=found.name)
            await self.repository.redeem_code.create(
                code=code, prop_id=found.id, quantity=quantity, used=False
            )
        return PropResult(ok=True, name=found.name, quantity=quantity, detail=code)

    async def redeem_code(self, openid: str, code: str, easter_codes: set[str]) -> PropResult:
        text = code.strip()
        if not text:
            return PropResult(ok=False, error="unknown")
        async with self.uow.transaction():
            if not await self.repository.player.exists(openid=openid):
                return PropResult(ok=False, error="no_user")
            if text in easter_codes:
                if await self.repository.easter_redeem.exists(code=text, player_id=openid):
                    return PropResult(ok=False, error="used", name="体力药（中）")
                found = self.context.prop_by_name("体力药（中）")
                if found is None:
                    return PropResult(ok=False, error="unknown")
                await self.repository.easter_redeem.create(code=text, player_id=openid)
                return PropResult(
                    ok=True,
                    name=found.name,
                    quantity=await self.stock.add_warehouse(openid, found.id, 1),
                    detail="1",
                )
            row = await self.repository.redeem_code.get_or_none(code=text)
            found = self.context.prop(row.prop_id) if row else None
            if row is None or found is None:
                return PropResult(ok=False, error="unknown")
            if row.used:
                return PropResult(ok=False, error="used", name=found.name)
            total = await self.stock.add_warehouse(openid, row.prop_id, row.quantity)
            row.used = True
            await self.repository.save(row, update_fields=["used"])
        return PropResult(ok=True, name=found.name, quantity=total, detail=str(row.quantity))

    async def buy_gift_box(self, openid: str, dungeon_id: int, quantity: int = 1) -> BuyResult:
        """ "商城 土罐 <副本编号>"：买这个副本的随机礼盒（需要 副本号×5+2 级）。
        错误：no_dungeon、level（等级不够，name 里是需要的等级）、no_box、no_price。"""
        d = self.catalog.dungeon(dungeon_id)
        if d is None:
            return BuyResult(ok=False, error="no_dungeon")
        player = await self.state.get_player(openid)
        if player is None:
            return BuyResult(ok=False, error="no_user")
        unlock_lv = self.catalog.dungeon_unlock_level(d.id)
        if player.level < unlock_lv:
            return BuyResult(ok=False, error="level", name=str(unlock_lv), required=unlock_lv, level=player.level)
        box = self.find_gift_box(d.name)
        if box is None:
            return BuyResult(ok=False, error="no_box")
        if box.value <= 0:
            return BuyResult(ok=False, error="no_price", name=box.name)
        return await self.buy_prop(openid, box.name, box.value, quantity)

    def easter_codes(self) -> set[str]:
        raw = self.tuning.value("easter_codes")
        return {
            str(code).strip()
            for code in ([raw] if isinstance(raw, str) else raw)
            if str(code).strip()
        }
