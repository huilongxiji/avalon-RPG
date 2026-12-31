from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from avalon_server.domains.players.context import GameContext
    from avalon_server.domains.players.state import PlayerState
    from avalon_server.domains.players.tuning import TuningPolicy
    from avalon_server.infrastructure.unit_of_work import CoreUnitOfWork
from datetime import date, timedelta

from avalon_contracts.api.game_results import Account as AccountView
from avalon_contracts.api.game_results import AdjustResult, ExpResult, Panel, UserRow
from avalon_server.domains.common.constants import EQUIP_SLOTS
from avalon_server.domains.players.models import StaminaGrant
from avalon_server.domains.players.policies import _CARD_KIND_BONUS, Ok, _bad_amount
from avalon_server.domains.players.repositories import PlayerServiceRepository
from avalon_server.infrastructure.models.game import Player


class PlayerService:
    """管理角色登记、经验升级、体力、保底和卡片有效期。"""

    def __init__(
        self,
        *,
        context: GameContext,
        state: PlayerState,
        tuning: TuningPolicy,
        uow: CoreUnitOfWork,
        repository: PlayerServiceRepository,
    ) -> None:
        self.context = context
        self.state = state
        self.tuning = tuning
        self.uow = uow
        self.repository = repository

    async def touch_account(self, openid: str, user_id: str, name: str) -> AccountView:
        shown = name.strip() or "未知"
        async with self.uow.transaction():
            row = await self.repository.account.get_or_none(openid=openid)
            if row is None:
                row = await self.repository.account.create(
                    openid=openid, user_id=user_id, name=shown
                )
            else:
                (row.user_id, row.name) = (user_id, shown)
                await self.repository.save(row, update_fields=["user_id", "name"])
        return AccountView(
            openid=openid, user_id=user_id, name=shown, created_at=int(row.created_at.timestamp())
        )

    async def remember_account(self, openid: str, user_id: str, name: str) -> None:
        """每条消息顺手登记：没有记录就新建；名称只在拿到非空昵称时更新。"""
        shown = name.strip()
        async with self.uow.transaction():
            row = await self.repository.account.get_or_none(openid=openid)
            if row is None:
                await self.repository.account.create(
                    openid=openid, user_id=user_id, name=shown or "未知"
                )
            else:
                row.user_id = user_id
                if shown:
                    row.name = shown
                await self.repository.save(row, update_fields=["user_id", "name"])

    async def remember_group(self, group_id: int) -> None:
        async with self.uow.transaction():
            await self.repository.known_group.get_or_create(group_id=int(group_id))

    async def list_known_groups(self) -> list[int]:
        return [
            int(g)
            for g in await self.repository.known_group.all()
            .order_by("group_id")
            .values_list("group_id", flat=True)
        ]

    async def account_name(self, user_id: str = "", openid: str = "") -> str | None:
        """按用户 ID 反查登记的名称；用户 ID 查不到时再按 openid 查。"""
        for column, value in (("user_id", user_id), ("openid", openid)):
            if not value:
                continue
            row = await self.repository.account.filter(**{column: value}).first()
            if row is not None and row.name.strip():
                return row.name.strip()
        return None

    def exp_to_next_for(self, level: int) -> int:
        previous = 0
        for current_level in range(1, level + 1):
            previous = max(
                1, int(self.tuning.formula("exp_to_next", level=current_level, previous=previous))
            )
        return previous

    async def get_panel(self, openid: str) -> Panel | None:
        player = await self.state.get_player(openid)
        if player is None:
            return None
        w = await self.state.wallet(openid)
        eq = await self.state.equipped(openid)
        slots: dict[str, object] = {}
        for slot in EQUIP_SLOTS:
            e = eq[slot]
            slots[slot] = self.context.item_name(e.item_id) or "无"
            slots[f"{slot}_enhance"] = e.enhance if e.item_id is not None else 0
            slots[f"{slot}_temper"] = e.temper if e.item_id is not None else 0
        return Panel(
            openid=openid,
            level=player.level,
            exp=player.exp,
            exp_to_next=self.exp_to_next_for(player.level),
            hp=player.hp,
            atk=player.atk,
            defense=player.defense,
            agi=player.agi,
            mp=player.mp,
            penetration=player.penetration,
            stamina=player.stamina,
            stamina_cap=self.tuning.stamina_cap(player.level),
            special_stamina=player.special_stamina,
            coins=int(w.coins),
            world_coins=int(w.world_coins),
            **slots,
        )

    async def user_exists(self, openid: str) -> bool:
        return await self.repository.player.exists(openid=openid)

    async def list_user_qqs(self) -> list[str]:
        return list(
            await self.repository.player.all().order_by("openid").values_list("openid", flat=True)
        )

    async def list_users(self) -> list[UserRow]:
        players = await self.repository.player.all().order_by("-level", "openid")
        coins = dict(await self.repository.wallet.all().values_list("player_id", "coins"))
        return [
            UserRow(
                openid=p.openid,
                level=p.level,
                coins=int(coins.get(p.openid, 0)),
                stamina=p.stamina,
                stamina_cap=self.tuning.stamina_cap(p.level),
                special_stamina=p.special_stamina,
            )
            for p in players
        ]

    async def add_stamina(self, openid: str, amount: int) -> Ok:
        """兼容只读取普通体力余额的调用。"""
        grant = await self.grant_stamina(openid, amount)
        return grant.ok, grant.error, grant.current

    async def grant_stamina(self, openid: str, amount: int) -> StaminaGrant:
        """一次读取角色并结算普通体力，返回实到数量。特殊体力不受等级上限影响。"""
        if _bad_amount(amount):
            return StaminaGrant(False, "bad_qty")
        async with self.uow.transaction():
            p = await self.state.get_player(openid)
            if p is None:
                return StaminaGrant(False, "no_user")
            gained = self.tuning.stamina_gain(p.level, p.stamina, amount)
            if gained:
                p.stamina += gained
                await self.repository.save(p, update_fields=["stamina"])
            return StaminaGrant(
                True, current=p.stamina, gained=gained, stamina_cap=self.tuning.stamina_cap(p.level)
            )

    async def add_special_stamina(self, openid: str, amount: int) -> Ok:
        """加特殊体力（周卡/月卡/年卡），无上限。"""
        if _bad_amount(amount):
            return (False, "bad_qty", 0)
        async with self.uow.transaction():
            p = await self.state.get_player(openid)
            if p is None:
                return (False, "no_user", 0)
            p.special_stamina += amount
            await self.repository.save(p, update_fields=["special_stamina"])
            return (True, None, p.special_stamina)

    async def refund_available_stamina(self, p: Player, amount: int) -> int:
        to_normal = self.tuning.stamina_gain(p.level, p.stamina, amount)
        p.stamina += to_normal
        p.special_stamina += amount - to_normal
        await self.repository.save(p, update_fields=["stamina", "special_stamina"])
        return p.stamina + p.special_stamina

    async def refund_stamina(self, openid: str, amount: int) -> Ok:
        """退回体力时先补满普通体力，超出部分退回特殊体力。"""
        if _bad_amount(amount):
            return (False, "bad_qty", 0)
        async with self.uow.transaction():
            p = await self.state.get_player(openid)
            if p is None:
                return (False, "no_user", 0)
            return (True, None, await self.refund_available_stamina(p, amount))

    async def spend_available_stamina(self, p: Player, amount: int) -> Ok:
        total = p.stamina + p.special_stamina
        if total < amount:
            return (False, "no_stamina", total)
        take_normal = min(p.stamina, amount)
        p.stamina -= take_normal
        p.special_stamina -= amount - take_normal
        await self.repository.save(p, update_fields=["stamina", "special_stamina"])
        return (True, None, total - amount)

    async def spend_stamina(self, openid: str, amount: int) -> Ok:
        """消耗体力：先扣普通体力，不足部分用特殊体力补足。返回剩余总量。"""
        if _bad_amount(amount):
            return (False, "bad_qty", 0)
        async with self.uow.transaction():
            p = await self.state.get_player(openid)
            if p is None:
                return (False, "no_user", 0)
            return await self.spend_available_stamina(p, amount)

    async def remove_stamina(self, openid: str, amount: int | None) -> AdjustResult:
        if amount is not None and _bad_amount(amount):
            return AdjustResult(ok=False, error="bad_qty")
        async with self.uow.transaction():
            p = await self.state.get_player(openid)
            if p is None:
                return AdjustResult(ok=False, error="no_user")
            total = p.stamina + p.special_stamina
            take = total if amount is None else min(total, amount)
            take_normal = min(p.stamina, take)
            p.stamina -= take_normal
            p.special_stamina -= take - take_normal
            await self.repository.save(p, update_fields=["stamina", "special_stamina"])
            return AdjustResult(ok=True, removed=take, current=total - take)

    async def apply_experience(self, p: Player, exp: int) -> tuple[int, int, int, int]:
        """加经验并升级（每级 +5 生命、+1 攻击）。返回（等级，当前经验，升级所需，升了几级）。"""
        level = p.level
        current_exp = p.exp + exp
        need = self.exp_to_next_for(level)
        gained = 0
        while current_exp >= need:
            current_exp -= need
            level += 1
            gained += 1
            p.hp += self.tuning.value("hp_per_level")
            p.atk += self.tuning.value("atk_per_level")
            need = self.exp_to_next_for(level)
        (p.level, p.exp) = (level, current_exp)
        await self.repository.save(p, update_fields=["level", "exp", "hp", "atk"])
        return (level, current_exp, need, gained)

    async def add_exp(self, openid: str, amount: int) -> ExpResult:
        if _bad_amount(amount):
            return ExpResult(ok=False, error="bad_qty")
        async with self.uow.transaction():
            p = await self.state.get_player(openid)
            if p is None:
                return ExpResult(ok=False, error="no_user")
            (level, current_exp, need, gained) = await self.apply_experience(p, amount)
        return ExpResult(
            ok=True,
            exp=amount,
            level=level,
            current_exp=current_exp,
            exp_to_next=need,
            levels_gained=gained,
        )

    async def remove_exp(self, openid: str, amount: int | None) -> ExpResult:
        if amount is not None and _bad_amount(amount):
            return ExpResult(ok=False, error="bad_qty")
        async with self.uow.transaction():
            p = await self.state.get_player(openid)
            if p is None:
                return ExpResult(ok=False, error="no_user")
            (level, current_exp) = (p.level, p.exp)
            taken = lost = 0
            if amount is None:
                taken = sum((self.exp_to_next_for(lv) for lv in range(1, level))) + current_exp
                lost = max(0, level - 1)
                p.hp -= self.tuning.value("hp_per_level") * lost
                p.atk -= self.tuning.value("atk_per_level") * lost
                (level, current_exp) = (1, 0)
            else:
                remain = amount
                while remain > 0:
                    if current_exp > 0:
                        take = min(current_exp, remain)
                        current_exp -= take
                        remain -= take
                        taken += take
                        continue
                    if level <= 1:
                        break
                    level -= 1
                    lost += 1
                    p.hp -= self.tuning.value("hp_per_level")
                    p.atk -= self.tuning.value("atk_per_level")
                    current_exp = self.exp_to_next_for(level)
            (p.level, p.exp) = (level, current_exp)
            await self.repository.save(p, update_fields=["level", "exp", "hp", "atk"])
        return ExpResult(
            ok=True,
            exp=taken,
            level=level,
            current_exp=current_exp,
            exp_to_next=self.exp_to_next_for(level),
            levels_lost=lost,
        )

    async def get_pity(self, openid: str) -> int:
        return await self.state.read_pity(openid)

    async def set_pity(self, openid: str, value: int) -> int:
        async with self.uow.transaction():
            if not await self.repository.player.exists(openid=openid):
                return 0
            return await self.state.write_pity(openid, value)

    async def adjust_pity(self, openid: str, delta: int) -> int:
        """在当前保底值上加减 delta（最低 0）：副本结算按增量写回，不覆盖战斗期间别处的改动。"""
        async with self.uow.transaction():
            if not await self.repository.player.exists(openid=openid):
                return 0
            return await self.state.write_pity(
                openid, await self.state.read_pity(openid) + int(delta)
            )

    async def add_pity(self, openid: str, amount: int) -> Ok:
        if _bad_amount(amount):
            return (False, "bad_qty", 0)
        async with self.uow.transaction():
            if not await self.repository.player.exists(openid=openid):
                return (False, "no_user", 0)
            return (
                True,
                None,
                await self.state.write_pity(openid, await self.state.read_pity(openid) + amount),
            )

    async def remove_pity(self, openid: str, amount: int | None) -> AdjustResult:
        """扣除副本保底，最少扣到 0；amount 为 None 时清零。"""
        if amount is not None and _bad_amount(amount):
            return AdjustResult(ok=False, error="bad_qty")
        async with self.uow.transaction():
            if not await self.repository.player.exists(openid=openid):
                return AdjustResult(ok=False, error="no_user")
            held = await self.state.read_pity(openid)
            take = held if amount is None else min(held, amount)
            stored = await self.state.write_pity(openid, held - take)
        return AdjustResult(ok=True, removed=take, current=stored)

    async def grant_sponsor_card(
        self, openid: str, kind: str, days: int
    ) -> tuple[bool, str | None, str, int]:
        """顺延有效期。返回是否成功、错误、到期日、含今天在内的剩余天数。"""
        if kind not in _CARD_KIND_BONUS or _bad_amount(days):
            return (False, "bad_qty", "", 0)
        today = self.context.today()
        async with self.uow.transaction():
            if not await self.repository.player.exists(openid=openid):
                return (False, "no_user", "", 0)
            row = await self.repository.sponsor_card.get_or_none(player_id=openid, kind=kind)
            if row is not None:
                start = row.expires_on if row.expires_on >= today else today - timedelta(days=1)
                expires = start + timedelta(days=days)
                row.expires_on = expires
                await self.repository.save(row, update_fields=["expires_on"])
            else:
                expires = today + timedelta(days=days - 1)
                await self.repository.sponsor_card.create(
                    player_id=openid, kind=kind, expires_on=expires
                )
        return (True, None, expires.isoformat(), (expires - today).days + 1)

    async def checked_in_today(self, openid: str) -> bool:
        row = await self.repository.checkin.get_or_none(player_id=openid)
        return row is not None and row.last_date == self.context.today()

    async def active_sponsor_cards(self, openid: str) -> list[tuple[str, int]]:
        today: date = self.context.today()
        rows = await self.repository.sponsor_card.filter(player_id=openid).order_by("id")
        return [(r.kind, (r.expires_on - today).days + 1) for r in rows if r.expires_on >= today]

    async def bag_expand_count(self, openid: str) -> int:
        return await self.repository.bag_expand.filter(player_id=openid).count()

    async def max_item_kinds(self, openid: str) -> int:
        """背包种类上限：基础 50，周卡 +20，月卡 +50，年卡不限，每次隐秘宝石扩容 +2。"""
        extra = sum(
            (
                self.tuning.value(_CARD_KIND_BONUS[kind])
                for (kind, _) in await self.active_sponsor_cards(openid)
                if kind in _CARD_KIND_BONUS
            )
        )
        return (
            self.tuning.value("max_item_kinds")
            + extra
            + await self.bag_expand_count(openid) * self.tuning.value("bag_expand_slots")
        )
