from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from avalon_server.domains.inventory.items import InventoryService
    from avalon_server.domains.players.context import GameContext
    from avalon_server.domains.players.service import PlayerService
    from avalon_server.domains.players.state import PlayerState
    from avalon_server.domains.players.tuning import TuningPolicy
    from avalon_server.domains.rules.editing import RuleEditor
    from avalon_server.infrastructure.ids import ItemIdAllocator
    from avalon_server.infrastructure.unit_of_work import CoreUnitOfWork

from avalon_contracts.errors import GameError
from avalon_contracts.rules.item import SPONSOR_ITEM_ID_START
from avalon_server.domains.common.transactions import Rollback
from avalon_server.domains.players.models import CardBonus
from avalon_server.domains.players.policies import (
    CARD_LABEL,
    FEATURE_LABEL,
)
from avalon_server.domains.players.repositories import BenefitsServiceRepository
from avalon_server.infrastructure.models.game import SponsorGem


class BenefitsService:
    """结算赞助卡片权益、定制宝石和额外挑战次数。"""

    def __init__(
        self,
        *,
        bag: InventoryService,
        context: GameContext,
        item_ids: ItemIdAllocator,
        players: PlayerService,
        rule_editor: RuleEditor,
        state: PlayerState,
        tuning: TuningPolicy,
        uow: CoreUnitOfWork,
        repository: BenefitsServiceRepository,
    ) -> None:
        self.bag = bag
        self.context = context
        self.item_ids = item_ids
        self.players = players
        self.rule_editor = rule_editor
        self.state = state
        self.tuning = tuning
        self.uow = uow
        self.repository = repository

    async def backfill_gem_item_ids(self) -> None:
        """启动时为旧定制宝石记录补齐 item_id 关联，确保改名不断连。"""
        async with self.uow.transaction():
            for gem in await self.repository.sponsor_gem.filter(item_id=None):
                found = self.context.item_by_name(gem.name)
                if found is not None:
                    gem.item_id = found.id
                    await self.repository.save(gem, update_fields=["item_id"])

    async def sponsor_gem(self, name: str, item_id: int | None = None) -> SponsorGem | None:
        if item_id is not None:
            by_id = await self.repository.sponsor_gem.get_or_none(item_id=item_id)
            if by_id is not None:
                return by_id
        by_name = await self.repository.sponsor_gem.get_or_none(name=name.strip())
        if by_name is not None and by_name.item_id is None:
            found = self.context.item_by_name(by_name.name)
            if found is not None:
                by_name.item_id = found.id
                await self.repository.save(by_name, update_fields=["item_id"])
        return by_name

    async def find_gem(self, name: str) -> SponsorGem | None:
        """按当前装备名找定制宝石（规则里改过名也能找到）。"""
        found = self.context.item_by_name(name.strip())
        return await self.sponsor_gem(name, item_id=found.id if found is not None and found.sponsor else None)

    async def ensure_ordinary_items(self, names: list[str]) -> None:
        """发放前一次检查整批装备。旧版可能只按名称登记了定制宝石。"""
        if not names:
            raise GameError("no_item")
        items = []
        for name in names:
            item = self.context.item_by_name(name)
            if item is None:
                raise GameError("no_item")
            items.append(item)
        if (
            any(item.sponsor or item.id >= SPONSOR_ITEM_ID_START for item in items)
            or await self.repository.sponsor_gem.exists(item_id__in=[i.id for i in items])
            or await self.repository.sponsor_gem.exists(name__in=[i.name for i in items])
        ):
            raise GameError("personal", "定制宝石只能通过「发放定制宝石」单独发给指定玩家")

    def feature_descriptions(self, gem: SponsorGem) -> list[str]:
        """装备卡片的功能说明来自实际宝石和当前规则，前端只负责排版。"""
        lines = []
        if gem.pity:
            (normal, reduced) = (
                self.tuning.value("pity_per_dungeon"),
                self.tuning.value("pity_gem_per_dungeon"),
            )
            lines.append(f"保底值：每个副本编号所需保底值由 {normal} 降为 {reduced}")
        if gem.stamina:
            lines.append("体力：副本战斗胜利后随机获得0~2点体力")
        if gem.boss:
            lines.append(f"必遇：每 {self.tuning.value('boss_every')} 次战斗必定遇到 1 次 BOSS")
        if gem.drop_pct or gem.hidden_pct:
            lines.append(f"掉率：隐秘遭遇率+{gem.hidden_pct}%。特殊掉率+{gem.drop_pct}%。")
        if gem.bless:
            lines.append("祝福：战斗等级差-2，获得额外副本经验（按当前祝福公式计算）")
        if gem.chain:
            lines.append(
                f"连战：副本挑战后 {self.tuning.value('chain_chance_pct')}% 概率连续战斗。"
            )
        if gem.explore:
            chance = self.tuning.value("explore_chance_pct")
            lines.append(
                f"探寻：战斗胜利后，{chance}%获得{self.tuning.value('explore_exp_pct')}%额外经验，{chance}%获得{self.tuning.value('explore_coin_pct')}%额外代币，{chance}%获得1点体力，{chance}%获得1点保底值。"
            )
        if gem.coin_pct:
            lines.append(f"金币：副本代币+{gem.coin_pct}%")
        if gem.exp_pct:
            lines.append(f"经验：副本经验+{gem.exp_pct}%")
        return lines

    async def equipped_gem(self, openid: str) -> SponsorGem | None:
        """玩家身上穿着、归属本人的定制宝石（按 item_id 优先查询，兼容改名）；没有就是 None。"""
        worn = await self.bag.worn_slot(openid, "gem")
        if worn is None or worn.item_id is None:
            return None
        name = self.context.item_name(worn.item_id)
        gem = await self.sponsor_gem(name, item_id=worn.item_id)
        return gem if gem is not None and gem.player_id == openid else None

    async def year_card_active(self, openid: str) -> bool:
        return any(
            (kind == "year" for (kind, _) in await self.players.active_sponsor_cards(openid))
        )

    async def advance_sponsor_gem_boss(
        self, name: str, every: int | None = None
    ) -> tuple[bool, int]:
        """必遇计数 +1；满 every 次时归零并返回 (True, 0)。"""
        every = self.tuning.value("boss_every") if every is None else every
        if not isinstance(every, int) or every <= 0:
            return (False, 0)
        async with self.uow.transaction():
            gem = await self.sponsor_gem(name)
            if gem is None or not gem.boss:
                return (False, 0)
            forced = gem.boss_fights + 1 >= every
            gem.boss_fights = 0 if forced else gem.boss_fights + 1
            await self.repository.save(gem, update_fields=["boss_fights"])
            return (forced, gem.boss_fights)

    async def note_main_fight(self, openid: str) -> tuple[str, int, int] | None:
        """勾了必遇时每 8 次副本主战强制遇到一次 BOSS；触发时返回 (宝石名, 0, 周期)。"""
        gem = await self.equipped_gem(openid)
        if gem is None or not gem.boss:
            return None
        (forced, fights) = await self.advance_sponsor_gem_boss(
            gem.name, self.tuning.value("boss_every")
        )
        return (gem.name, fights, self.tuning.value("boss_every")) if forced else None

    async def boss_pity_progress(self, openid: str) -> tuple[int, int] | None:
        gem = await self.equipped_gem(openid)
        if gem is None or not gem.boss:
            return None
        return (gem.boss_fights, self.tuning.value("boss_every"))

    async def on_fight_win(
        self, openid: str, refund_stamina: bool
    ) -> tuple[str, int | None, int | None] | None:
        """勾了体力时，副本战斗胜利后随机得 0~2 点体力。"""
        gem = await self.equipped_gem(openid)
        if gem is None:
            return None
        stamina_add = None
        if refund_stamina and gem.stamina:
            stamina_add = self.context.random.randrange(3)
            if stamina_add:
                stamina_add = (await self.players.grant_stamina(openid, stamina_add)).gained
        return None if stamina_add is None else (gem.name, None, stamina_add)

    async def register_sponsor_gem(
        self,
        openid: str,
        name: str,
        *,
        item_id: int | None = None,
        pity: bool,
        stamina: bool,
        boss: bool,
        hidden_pct: int = 0,
        drop_pct: int = 0,
        coin_pct: int = 0,
        exp_pct: int = 0,
        bless: bool = False,
        chain: bool = False,
        explore: bool = False,
    ) -> tuple[bool, str | None]:
        name = name.strip()
        if not name or not (
            pity
            or stamina
            or boss
            or hidden_pct
            or drop_pct
            or coin_pct
            or exp_pct
            or bless
            or chain
            or explore
        ):
            return (False, "bad_name")
        async with self.uow.transaction():
            if not await self.repository.player.exists(openid=openid):
                return (False, "no_user")
            if await self.repository.sponsor_gem.exists(name=name):
                return (False, "exists")
            await self.repository.sponsor_gem.create(
                name=name,
                item_id=item_id,
                player_id=openid,
                pity=pity,
                stamina=stamina,
                boss=boss,
                boss_fights=0,
                hidden_pct=hidden_pct,
                drop_pct=drop_pct,
                coin_pct=coin_pct,
                exp_pct=exp_pct,
                bless=bless,
                chain=chain,
                explore=explore,
            )
        return (True, None)

    async def delete_sponsor_gem(self, name: str) -> None:
        async with self.uow.transaction():
            await self.repository.sponsor_gem.filter(name=name.strip()).delete()

    async def remove_sponsor_gem(self, name: str) -> int:
        """把这颗宝石从所有玩家的背包和宝石栏里拿走，连同宝石记录一起删掉。返回拿走了几处。"""
        name = name.strip()
        gem = await self.sponsor_gem(name)
        found = self.context.item_by_name(name)
        target_id = gem.item_id if gem and gem.item_id is not None else (found.id if found else None)
        async with self.uow.transaction():
            removed = 0
            if target_id is not None:
                removed += await self.repository.inventory_item.filter(
                    item_id=target_id, quantity__gt=0
                ).count()
                await self.repository.inventory_item.filter(item_id=target_id).delete()
                removed += await self.repository.equipped.filter(
                    item_id=target_id
                ).update(item_id=None, enhance=0, temper=0)
            await self.repository.sponsor_gem.filter(name=name).delete()
            if target_id is not None:
                await self.repository.sponsor_gem.filter(item_id=target_id).delete()
        return removed

    async def _grant_daily(
        self, openid: str, stamina: int, pity: int, tower_free: int
    ) -> CardBonus:
        lines: list[str] = []
        stamina_total: int | None = None
        pity_total: int | None = None
        if stamina:
            grant = await self.players.grant_stamina(openid, stamina)
            if grant.ok and grant.gained < stamina:
                lines.append(
                    f"体力已达上限 {grant.stamina_cap}，卡片额外体力实际到账 **{grant.gained}**"
                )
            stamina = grant.gained
            stamina_total = grant.current if grant.ok else None
        if pity:
            (ok, _, stored) = await self.players.add_pity(openid, pity)
            pity_total = stored if ok else None
        if tower_free:
            await self.add_tower_free(openid, tower_free)
        return CardBonus(
            stamina=stamina,
            pity=pity,
            tower_free=tower_free,
            lines=tuple(lines),
            stamina_total=stamina_total,
            pity_total=pity_total,
        )

    async def checkin_bonus(self, openid: str) -> CardBonus:
        async with self.uow.transaction():
            "签到后发放卡片每日奖励。"
            active = dict(await self.players.active_sponsor_cards(openid))
            stamina = pity = tower_free = 0
            lines: list[str] = []
            for kind in ("week", "month", "year"):
                if kind not in active:
                    continue
                (s, p, t) = self.tuning.value("card_daily")[kind]
                stamina += s
                pity += p
                tower_free += t
                if kind == "week":
                    lines.append(f"周卡剩余 **{active[kind]}** 天，额外体力 **{s}**")
                else:
                    lines.append(
                        f"{CARD_LABEL[kind]}剩余 **{active[kind]}** 天，额外体力 **{s}**、保底 **{p}**、免费爬塔 **{t}** 次"
                    )
            granted = await self._grant_daily(openid, stamina, pity, tower_free)
            return replace(granted, lines=tuple(lines) + granted.lines)

    async def grant_card_daily_bonus(self, openid: str, kind: str) -> CardBonus:
        async with self.uow.transaction():
            return await self._grant_daily(openid, *self.tuning.value("card_daily")[kind])

    async def grant_card(self, openid: str, kind: str) -> tuple[bool, str | None, str]:
        async with self.uow.transaction():
            "发卡：顺延有效期，给特殊体力和保底；发卡前没有这张卡且今天已签到，补发当日签到奖励。"
            (stamina, pity) = self.tuning.value("card_grant")[kind]
            held_before = any(
                (k == kind for (k, _) in await self.players.active_sponsor_cards(openid))
            )
            checked_today = await self.players.checked_in_today(openid)
            (ok, error, _expires, left) = await self.players.grant_sponsor_card(
                openid, kind, self.tuning.value("card_days")[kind]
            )
            if not ok:
                return (False, error, "")
            await self.players.add_special_stamina(openid, stamina)
            await self.players.add_pity(openid, pity)
            text = f"{CARD_LABEL[kind]}剩余 **{left}** 天，体力 **{stamina}**，保底 **{pity}**"
            if not held_before and checked_today:
                daily = await self.grant_card_daily_bonus(openid, kind)
                parts = []
                if daily.stamina:
                    parts.append(f"体力 **{daily.stamina}**")
                if daily.pity:
                    parts.append(f"保底 **{daily.pity}**")
                if daily.tower_free:
                    parts.append(f"免费爬塔 **{daily.tower_free}** 次")
                text += f"，补发当日签到奖励：{'、'.join(parts)}"
            return (True, None, text)

    async def add_tower_free(self, openid: str, amount: int = 1) -> bool:
        """今天额外的免费爬塔次数。"""
        if not isinstance(amount, int) or amount <= 0:
            return False
        async with self.uow.transaction():
            if not await self.repository.player.exists(openid=openid):
                return False
            row = await self.repository.tower_daily.get_or_none(
                player_id=openid, day=self.context.today()
            )
            if row is None:
                await self.repository.tower_daily.create(
                    player_id=openid, day=self.context.today(), used=0, paid=0, bonus_free=amount
                )
            else:
                row.bonus_free += amount
                await self.repository.save(row, update_fields=["bonus_free"])
        return True

    async def grant_named_gem(
        self, openid: str, name: str, flags: dict[str, bool]
    ) -> tuple[bool, str | None, str]:
        name = name.strip()
        try:
            async with self.uow.rules_transaction():
                if not await self.repository.player.exists(openid=openid):
                    return (False, "no_user", "")
                if self.context.item_by_name(name) is not None:
                    return (False, "dup_item", "")
                if await self.sponsor_gem(name) is not None:
                    return (False, "exists", "")
                try:
                    gem_item = await self.rule_editor.add_sponsor_gem_item(name, actor="定制宝石")
                except GameError as exc:
                    return (
                        False,
                        "dup_item" if exc.code == "rules_conflict" else "bad_name",
                        "",
                    )
                (ok, error) = await self.register_sponsor_gem(
                    openid,
                    name,
                    item_id=gem_item.id,
                    pity=flags["pity"],
                    stamina=flags["stamina"],
                    boss=flags["boss"],
                    hidden_pct=self.tuning.value("gem_bonus")["drop_pct"]
                    if flags["drop_pct"]
                    else 0,
                    drop_pct=self.tuning.value("gem_bonus")["drop_pct"] if flags["drop_pct"] else 0,
                    coin_pct=self.tuning.value("gem_bonus")["coin_pct"] if flags["coin_pct"] else 0,
                    exp_pct=self.tuning.value("gem_bonus")["exp_pct"] if flags["exp_pct"] else 0,
                    bless=flags["bless"],
                    chain=flags["chain"],
                    explore=flags["explore"],
                )
                if not ok:
                    raise Rollback((False, error, ""))
                result = await self.bag.add_item(openid, name, 1)
                if not result.ok:
                    raise Rollback((False, result.error or "write", ""))
                labels = [label for (key, label) in FEATURE_LABEL.items() if flags[key]]
                return (
                    True,
                    None,
                    f"**{name}** 已放入背包，功能 {'、'.join(labels)}。穿上后生效，不能上架",
                )
        except Rollback as rollback:
            return rollback.result

    # ---- 定制宝石管理：创建、修改、发放、删除（网站「定制宝石」页面和超管指令共用）

    def _gem_values(self, flags: dict[str, bool]) -> dict:
        """功能开关 → 宝石记录里的数值（掉率、金币、经验按当前设定 gem_bonus 记入）。"""
        bonus = self.tuning.value("gem_bonus")
        return {
            "pity": flags.get("pity", False), "stamina": flags.get("stamina", False),
            "boss": flags.get("boss", False), "bless": flags.get("bless", False),
            "chain": flags.get("chain", False), "explore": flags.get("explore", False),
            "hidden_pct": bonus["drop_pct"] if flags.get("drop_pct") else 0,
            "drop_pct": bonus["drop_pct"] if flags.get("drop_pct") else 0,
            "coin_pct": bonus["coin_pct"] if flags.get("coin_pct") else 0,
            "exp_pct": bonus["exp_pct"] if flags.get("exp_pct") else 0,
        }

    @staticmethod
    def gem_features(gem: SponsorGem) -> list[str]:
        return [key for key in FEATURE_LABEL if getattr(gem, key)]

    async def gem_view(self, gem: SponsorGem) -> dict:
        found = self.context.rules().items.get(gem.item_id) if gem.item_id is not None else None
        name = found.name if found is not None else gem.name
        target_id = found.id if found is not None else None
        held = 0
        if target_id is not None:
            held = await self.repository.inventory_item.filter(item_id=target_id, quantity__gt=0).count()
            held += await self.repository.equipped.filter(item_id=target_id).count()
        owner = gem.player_id
        return {
            "name": name, "item_id": target_id, "owner": owner,
            "owner_name": (await self.players.account_name(openid=owner) or "") if owner else "",
            "features": self.gem_features(gem),
            "labels": [FEATURE_LABEL[key] for key in self.gem_features(gem)],
            "descriptions": self.feature_descriptions(gem), "held": held,
        }

    async def list_gems(self) -> list[dict]:
        return [await self.gem_view(gem) for gem in await self.repository.sponsor_gem.all().order_by("name")]

    async def create_gem(self, name: str, flags: dict[str, bool], *, actor: str) -> dict:
        """创建定制宝石：写入规则（宝石栏、没有属性、不能上架）并登记功能，先不发给任何人。"""
        name = name.strip()
        if not name or name == "无" or not any(flags.values()):
            raise GameError("invalid", "需要宝石名和至少一项功能")
        async with self.uow.rules_transaction():
            if await self.find_gem(name) is not None:
                raise GameError("exists", "已有同名定制宝石")
            if self.context.item_by_name(name) is not None:
                raise GameError("dup_item", "宝石名和已有装备重复")
            try:
                item = await self.rule_editor.add_sponsor_gem_item(name, actor=actor)
            except GameError as exc:
                raise GameError("dup_item" if exc.code == "rules_conflict" else "bad_name") from exc
            gem = await self.repository.sponsor_gem.create(
                name=name, item_id=item.id, player_id=None, boss_fights=0, **self._gem_values(flags)
            )
            return await self.gem_view(gem)

    async def update_gem(self, name: str, flags: dict[str, bool]) -> dict:
        """修改定制宝石的功能，立即对穿着它的玩家生效。"""
        if not any(flags.values()):
            raise GameError("invalid", "至少保留一项功能")
        async with self.uow.transaction():
            gem = await self.find_gem(name)
            if gem is None:
                raise GameError("no_gem", "没有这颗定制宝石")
            for key, value in self._gem_values(flags).items():
                setattr(gem, key, value)
            if not gem.boss:
                gem.boss_fights = 0
            await self.repository.save(gem)
            return await self.gem_view(gem)

    async def grant_gem(self, name: str, openid: str) -> dict:
        """发放定制宝石：放进玩家背包 1 颗，宝石归属这位玩家（专属，已归属别人时不能再发）。"""
        async with self.uow.transaction():
            gem = await self.find_gem(name)
            if gem is None:
                raise GameError("no_gem", "没有这颗定制宝石")
            if not await self.repository.player.exists(openid=openid):
                raise GameError("no_user", "找不到这个玩家")
            if gem.player_id and gem.player_id != openid:
                raise GameError("owned", "这颗定制宝石已发放给其他玩家", owner=gem.player_id)
            view = await self.gem_view(gem)
            if view["held"]:
                raise GameError("held", "玩家的背包或宝石栏里已经有这颗定制宝石")
            result = await self.bag.add_item(openid, view["name"], 1)
            if not result.ok:
                raise GameError(result.error or "invalid", max_kinds=await self.players.max_item_kinds(openid))
            if gem.player_id != openid:
                gem.player_id = openid
                await self.repository.save(gem, update_fields=["player_id"])
            return {**await self.gem_view(gem), "quantity": result.quantity}

    async def remove_named_gem(self, name: str) -> tuple[bool, str | None, str]:
        name = name.strip()
        async with self.uow.rules_transaction():
            gem = await self.find_gem(name)
            if gem is None:
                return (False, "no_gem", "")
            found = (
                self.context.rules().items.get(gem.item_id)
                if gem.item_id is not None
                else None
            ) or self.context.item_by_name(gem.name)
            taken = await self.remove_sponsor_gem(gem.name)
            if found is not None:
                await self.rule_editor.delete_item(found.id, actor="定制宝石")
            return (True, None, f"**{gem.name}** 已删除，从 **{taken}** 处背包/宝石栏拿走")
