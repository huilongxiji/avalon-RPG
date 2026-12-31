from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from avalon_server.domains.adventure.catalog import AdventureRules
    from avalon_server.domains.adventure.overrides import RuntimeOverrides
    from avalon_server.domains.economy.wallet import WalletService
    from avalon_server.domains.inventory.items import InventoryService
    from avalon_server.domains.inventory.props import PropService
    from avalon_server.domains.players.benefits import BenefitsService
    from avalon_server.domains.players.context import GameContext
    from avalon_server.domains.players.panel import PlayerPanelService
    from avalon_server.domains.players.service import PlayerService
    from avalon_server.domains.players.state import PlayerState
    from avalon_server.domains.players.tuning import TuningPolicy
    from avalon_server.infrastructure.unit_of_work import CoreUnitOfWork
from collections import Counter
from dataclasses import replace
from typing import Any

from avalon_contracts.api.game_results import DropGrant, DungeonRewardResult
from avalon_contracts.errors import GameError
from avalon_contracts.rules.monster import DungeonDef, MonsterDef
from avalon_engine.battle import FighterSpec, build_monster, fight
from avalon_server.domains.adventure.models import DungeonRun, SweepEncounter
from avalon_server.domains.adventure.policies import (
    _gem_pct,
    apply_percent,
    bless_active,
    bless_exp_pct,
    received_loot,
)
from avalon_server.domains.common.constants import DUNGEON_CHARM_EFFECTS
from avalon_server.domains.inventory.policies import FRAGMENT_NAME

SWEEP_STAMINA = 200


def _sweep_summary(fights: list[SweepEncounter]) -> dict[str, Any]:
    grants = [f.grant for f in fights if f.grant is not None]
    stored: Counter[str] = Counter()
    sold: Counter[str] = Counter()
    sold_coins = 0
    for grant in grants:
        for item in grant.items:
            if item.error == "sold":
                sold[item.name] += item.quantity
                sold_coins += item.payout
            else:
                stored[item.name] += item.quantity
    return {
        "wins": sum(f.battle.won for f in fights if f.role == "main"),
        "hidden_fights": sum(f.role == "hidden" for f in fights),
        "hidden_wins": sum(f.battle.won for f in fights if f.role == "hidden"),
        "exp": sum(g.exp for g in grants),
        "coins": sum(g.coins for g in grants),
        "sold_coins": sold_coins,
        "levels_gained": sum(g.levels_gained for g in grants),
        "stored": dict(stored),
        "sold": dict(sold),
    }


class DungeonService:
    """管理副本冷却、战斗流程、道具效果和奖励结算。"""

    def __init__(
        self,
        *,
        bag: InventoryService,
        catalog: AdventureRules,
        context: GameContext,
        overrides: RuntimeOverrides,
        panel: PlayerPanelService,
        players: PlayerService,
        props: PropService,
        sponsor: BenefitsService,
        state: PlayerState,
        tuning: TuningPolicy,
        uow: CoreUnitOfWork,
        wallet: WalletService,
    ) -> None:
        self.bag = bag
        self.catalog = catalog
        self.context = context
        self.overrides = overrides
        self.panel = panel
        self.players = players
        self.props = props
        self.sponsor = sponsor
        self.state = state
        self.tuning = tuning
        self.uow = uow
        self.wallet = wallet
        self._last_challenge = {}

    async def _grant(
        self, openid: str, exp: int, coins: int, items: list[tuple[str, int]]
    ) -> DungeonRewardResult:
        player = await self.state.get_player(openid)
        if player is None:
            return DungeonRewardResult(ok=False, error="no_user")
        (level, current_exp, need, gained) = await self.players.apply_experience(player, exp)
        balance = (
            await self.wallet.credit_coins(openid, coins)
            if coins > 0
            else int((await self.state.wallet(openid)).coins)
        )
        granted: list[DropGrant] = []
        for name, quantity in items:
            added = await self.bag.add_to_inventory(openid, name, quantity)
            if (
                not added.ok
                and added.error in ("kinds_full", "stack_full")
                and ((price := self.catalog.equipment_price(name)) is not None)
            ):
                payout = price * quantity
                if payout > 0:
                    balance = await self.wallet.credit_coins(openid, payout)
                granted.append(
                    DropGrant(name=name, quantity=quantity, ok=True, error="sold", payout=payout)
                )
                continue
            granted.append(
                DropGrant(
                    name=name,
                    quantity=quantity if added.ok else 0,
                    ok=added.ok,
                    error=added.error,
                    current=added.current,
                )
            )
        return DungeonRewardResult(
            ok=True,
            exp=exp,
            coins=coins,
            coin_balance=balance,
            levels_gained=gained,
            level=level,
            current_exp=current_exp,
            exp_to_next=need,
            items=tuple(granted),
        )

    async def grant_dungeon_rewards(
        self, openid: str, exp: int, coins: int, items: list[tuple[str, int]]
    ) -> DungeonRewardResult:
        if exp < 0 or coins < 0:
            return DungeonRewardResult(ok=False, error="bad_qty")
        async with self.uow.transaction():
            return await self._grant(openid, exp, coins, items)

    async def grant_prop_drop(self, openid: str, name: str, quantity: int) -> DropGrant:
        result = await self.props.grant_prop(openid, name, quantity)
        return DropGrant(
            name=name,
            quantity=quantity if result.ok else 0,
            ok=result.ok,
            error=None if result.ok else result.error or "unknown",
        )

    async def settle(
        self,
        openid: str,
        monster: MonsterDef,
        loot: list[str],
        prop_names: list[str],
        gem: Any,
        exp_bonus: int = 0,
        coin_bonus: int = 0,
        festival: bool = True,
    ) -> DungeonRewardResult | None:
        async with self.uow.transaction():
            "一场胜利的奖励：经验、代币（加成按百分比）、掉落；节日福利每次挑战只在主战、隐秘战各发一次。"
            items: list[tuple[str, int]] = [(name, 1) for name in loot]
            bonus = self.overrides.festival_drop() if festival else None
            fragment = None
            if bonus is not None and bonus[0] == FRAGMENT_NAME:
                fragment = bonus
            elif bonus is not None:
                items.append(bonus)
            exp = apply_percent(monster.exp, _gem_pct(gem, "exp_pct") + exp_bonus)
            coins = apply_percent(monster.coins, _gem_pct(gem, "coin_pct") + coin_bonus)
            grant = await self.grant_dungeon_rewards(openid, exp, coins, items)
            if not grant.ok:
                return None
            extras: list[DropGrant] = []
            if fragment is not None:
                extras.append(await self.grant_prop_drop(openid, *fragment))
            for name in prop_names:
                extras.append(await self.grant_prop_drop(openid, name, 1))
            return replace(grant, items=grant.items + tuple(extras)) if extras else grant

    def gem_drop(self, gem: Any) -> int:
        """宝石的掉率加成（隐秘遇怪和装备掉落都用），老宝石两列取大值。"""
        return max(_gem_pct(gem, "drop_pct"), _gem_pct(gem, "hidden_pct")) if gem is not None else 0

    def bless_exp_pct(self, gem: Any, level: int, monster_level: int) -> int:
        if gem is None or not gem.bless:
            return 0
        dungeons = self.catalog.sorted_dungeons()
        return bless_exp_pct(dungeons[-1].id if dungeons else 0, level, monster_level)

    async def cooldown_left(self, openid: str) -> int:
        last = self._last_challenge.get(openid)
        if last is None:
            return 0
        cooldown = (
            self.tuning.value("challenge_cooldown")
            * (100 - self.tuning.value("year_cooldown_reduction_pct"))
            // 100
            if await self.sponsor.year_card_active(openid)
            else self.tuning.value("challenge_cooldown")
        )
        remain = cooldown - (self.context.now() - last)
        if remain <= 0:
            self._last_challenge.pop(openid, None)
            return 0
        return int(remain + 0.999)

    def occupy(self, openid: str) -> None:
        previous = self._last_challenge.get(openid)

        def undo():
            if previous is None:
                self._last_challenge.pop(openid, None)
            else:
                self._last_challenge[openid] = previous

        self.uow.on_rollback(undo)
        self._last_challenge[openid] = self.context.now()

    def release(self, openid: str) -> None:
        self._last_challenge.pop(openid, None)

    def _monster_spec(self, m: MonsterDef) -> FighterSpec:
        return build_monster(self.context.rules(), m)

    async def sweep(self, openid: str, dungeon_id: int) -> dict[str, Any]:
        """一次扣费、一次冷却。清扫不进入普通挑战的遇怪、符咒、保底和连战流程。"""
        async with self.uow.transaction():
            dungeon = self.catalog.dungeon(dungeon_id)
            if dungeon is None:
                raise GameError("no_dungeon")
            player = await self.state.get_player(openid)
            if player is None:
                raise GameError("no_user")
            wait = await self.cooldown_left(openid)
            if wait:
                raise GameError("cooldown", cooldown_left=wait)
            plan = self.catalog.sweep_bosses(dungeon)
            spent, error, remaining = await self.players.spend_available_stamina(player, SWEEP_STAMINA)
            if not spent:
                raise GameError(
                    error or "no_stamina", stamina=SWEEP_STAMINA,
                    extra_stamina=SWEEP_STAMINA, remaining=remaining,
                )
            self.occupy(openid)
            fights = await self._sweep_fights(openid, dungeon, plan, player.level)
            return {
                "ok": True,
                "dungeon": dungeon,
                "stamina": SWEEP_STAMINA,
                "remaining": remaining,
                "pity": await self.players.get_pity(openid),
                "fights": fights,
                "summary": _sweep_summary(fights),
            }

    async def _sweep_fights(
        self, openid: str, dungeon: DungeonDef, plan: list[MonsterDef], level: int
    ) -> list[SweepEncounter]:
        """同一入场面板，每场独立开战；主战获胜后才有一次隐秘判定。"""
        gem = await self.sponsor.equipped_gem(openid)
        spec = await self.panel.battle_spec(openid, bless_level=2 if gem and gem.bless else 0)
        if spec is None:
            raise GameError("no_user")
        item_exp, gear_drop = self.panel.item_bonuses(await self.panel.worn_items(openid))
        item_exp += await self.props.shop_exp_pct(openid)
        year = await self.sponsor.year_card_active(openid)
        if year:
            item_exp += self.tuning.value("year_exp_bonus_pct")
            gear_drop += self.tuning.value("year_equipment_drop_pct")
        year_coin = self.tuning.value("year_coin_bonus_pct") if year else 0
        special_drop = self.gem_drop(gem)
        pinned = self.overrides.boss_hidden_forced(openid)
        rules, rng = self.context.rules(), self.context.game_rng()

        async def run(slot: int, monster: MonsterDef, *, hidden: bool) -> SweepEncounter:
            battle = fight(rules, spec, self._monster_spec(monster), rng=rng)
            grant = None
            if battle.won:
                mark = self.panel.kill_mark_pct(spec, battle.foe_stacks, battle.won)
                # 隐秘战使用基础掉率。两种战斗均不触发保底必掉。
                loot = self.catalog.roll_loot(monster) if hidden else self.catalog.roll_loot(
                    monster, special_bonus=special_drop, gear_bonus=gear_drop, mark_bonus=mark
                )
                grant = await self.settle(
                    openid, monster, loot, self.catalog.roll_prop_loot(monster), gem,
                    exp_bonus=item_exp + mark + self.bless_exp_pct(gem, level, monster.level),
                    coin_bonus=year_coin + mark,
                )
                if grant is None or not grant.ok or any(not item.ok for item in grant.items):
                    raise GameError("unavailable", "清扫奖励结算失败", slot=slot)
            return SweepEncounter(slot, "hidden" if hidden else "main", monster, battle, grant)

        fights: list[SweepEncounter] = []
        for slot, boss in enumerate(plan, 1):
            main = await run(slot, boss, hidden=False)
            fights.append(main)
            if main.battle.won:
                hidden = self.catalog.roll_hidden(dungeon, certain=pinned, hidden_bonus=special_drop)
                if hidden is not None:
                    fights.append(await run(slot, hidden, hidden=True))
        return fights

    async def challenge(
        self, openid: str, dungeon_id: int, forced_monster: MonsterDef | None = None
    ) -> DungeonRun:
        async with self.uow.transaction():
            "完整挑战原子提交；任何中途异常或取消都撤销扣费、符咒、奖励和保底。"
            d = self.catalog.dungeon(dungeon_id)
            if d is None:
                return DungeonRun(ok=False, error="no_dungeon")
            if not await self.players.user_exists(openid):
                return DungeonRun(ok=False, error="no_user")
            wait = await self.cooldown_left(openid)
            if wait > 0:
                return DungeonRun(ok=False, error="cooldown", cooldown_left=wait)
            self.occupy(openid)
            (spent, error, remaining) = await self.players.spend_stamina(openid, d.stamina)
            if not spent:
                self.release(openid)
                return DungeonRun(ok=False, error=error, remaining=remaining, stamina=d.stamina)
            run = DungeonRun(ok=True, dungeon=d, stamina=d.stamina, remaining=remaining)
            try:
                await self._run(openid, d, run, forced_monster)
            except BaseException:
                self.release(openid)
                raise
            return run

    async def _run(
        self, openid: str, d: DungeonDef, run: DungeonRun, forced_monster: MonsterDef | None
    ) -> None:
        steps = run.steps
        player = await self.state.get_player(openid)
        if player is None:
            (run.ok, run.error) = (False, "no_user")
            return
        pity = await self.players.get_pity(openid)
        pinned = self.overrides.boss_hidden_forced(openid)
        gem = await self.sponsor.equipped_gem(openid)
        gem_pity = gem is not None and bool(gem.pity)
        threshold = (
            self.catalog.gem_pity_threshold(d) if gem_pity else self.catalog.pity_threshold(d)
        )
        run.threshold = threshold
        pity_ready = pity >= threshold
        gem_boss = await self.sponsor.note_main_fight(openid)
        year = await self.sponsor.year_card_active(openid)
        year_drop = self.tuning.value("year_equipment_drop_pct") if year else 0
        year_exp = self.tuning.value("year_exp_bonus_pct") if year else 0
        year_coin = self.tuning.value("year_coin_bonus_pct") if year else 0
        charms = await self.props.take_prop_buffs(openid, DUNGEON_CHARM_EFFECTS)
        charm_gear = 100 if "dungeon_lucky" in charms else 0
        charm_exp = charms.get("dungeon_exp_bonus", (0, ""))[0]
        charm_coin = charms.get("dungeon_coin_bonus", (0, ""))[0]
        spec = await self.panel.battle_spec(
            openid,
            bless_level=2 if gem is not None and gem.bless else 0,
            lifesteal_pct=charms.get("dungeon_lifesteal", (0, ""))[0],
            combo_chance=charms.get("dungeon_combo", (0, ""))[0],
        )
        assert spec is not None
        (item_exp_pct, item_drop_pct) = self.panel.item_bonuses(await self.panel.worn_items(openid))
        item_exp_pct += await self.props.shop_exp_pct(openid)  # 世界币商城买的永久副本经验加成
        rules = self.context.rules()
        rng = self.context.game_rng()
        monster: MonsterDef | None = None
        note = ""
        if forced_monster is not None:
            (monster, note) = (forced_monster, "cross")
        if monster is None and "dungeon_repeat" in charms:
            last = await self.props.get_last_challenge(openid)
            if last is not None and last[0] == d.id:
                (monster, note) = (self.catalog.monster(last[1]), "repeat")
        if monster is None and "dungeon_lure" in charms:
            (monster, note) = (
                self.catalog.pick_encounter(d, reduce_normal=year, kind=charms["dungeon_lure"][1]),
                "lure",
            )
        if monster is None:
            monster = (
                self.catalog.pick_boss(d)
                if pity_ready or pinned or gem_boss
                else self.catalog.pick_encounter(d, reduce_normal=year)
            )
            note = ""
        # 仅当实际遇怪为 BOSS 时才触发保底必掉并扣除保底；若符咒指定了普通/精英怪则保留保底不触发
        forced = pity_ready and monster.kind == "boss"
        await self.props.set_last_challenge(openid, d.id, monster.id)
        first = fight(rules, spec, self._monster_spec(monster), rng=rng)
        if forced:
            steps.append({"kind": "pity_forced"})
        elif pinned:
            steps.append({"kind": "pinned"})
        elif gem_boss:
            steps.append({"kind": "gem_boss"})
        if note:
            steps.append({"kind": "charm", "charm": note, "monster": monster.name})
        first_mark = self.panel.kill_mark_pct(spec, first.foe_stacks, first.won)
        steps.append({"kind": "fight", "role": "main", "monster": monster, "battle": first})
        bless_exp = self._bless_step(steps, gem, player.level, monster.level)
        if not first.won:
            run.pity = pity
            return
        loot = self.catalog.roll_loot(
            monster,
            guarantee_equip=forced,
            special_bonus=self.gem_drop(gem),
            gear_bonus=item_drop_pct + year_drop + charm_gear,
            mark_bonus=first_mark,
        )
        prop_loot = self.catalog.roll_prop_loot(monster)
        (explore_exp, explore_coin, explore_pity) = await self._explore(steps, gem, openid)
        exp_bonus = item_exp_pct + first_mark + year_exp + bless_exp + explore_exp + charm_exp
        coin_bonus = first_mark + year_coin + explore_coin + charm_coin
        grant = await self.settle(openid, monster, loot, prop_loot, gem, exp_bonus, coin_bonus)
        new_pity = self.catalog.next_pity(
            pity, monster, received_loot(loot, grant), d, forced=forced, gem_pity=gem_pity
        )
        pity = await self.players.adjust_pity(openid, new_pity - pity + explore_pity)
        pity = await self._win_bonus(steps, openid, pity)
        steps.append(
            {
                "kind": "grant",
                "grant": grant,
                "exp_pct": _gem_pct(gem, "exp_pct") + exp_bonus,
                "coin_pct": _gem_pct(gem, "coin_pct") + coin_bonus,
            }
        )

        async def chain_fight(
            m: MonsterDef, hp: int, carry: dict, role: str
        ) -> tuple[int, dict, bool]:
            """连战 / 连战符的额外战斗：状态保留、不触发开场效果、不耗体力，只结算经验、代币和掉落。"""
            result = fight(
                rules, spec, self._monster_spec(m), rng=rng, hp=hp, carry=carry, entry=False
            )
            steps.append({"kind": "fight", "role": role, "monster": m, "battle": result})
            if not result.won:
                return (result.player_hp, result.carry, False)
            mark = self.panel.kill_mark_pct(spec, result.foe_stacks, result.won)
            fight_loot = self.catalog.roll_loot(
                m,
                special_bonus=self.gem_drop(gem),
                gear_bonus=item_drop_pct + year_drop + charm_gear,
                mark_bonus=mark,
            )
            fight_props = self.catalog.roll_prop_loot(m)
            e_bonus = item_exp_pct + mark + year_exp + bless_exp + charm_exp
            c_bonus = mark + year_coin + charm_coin
            fight_grant = await self.settle(
                openid, m, fight_loot, fight_props, gem, e_bonus, c_bonus, festival=False
            )
            steps.append(
                {
                    "kind": "grant",
                    "grant": fight_grant,
                    "exp_pct": _gem_pct(gem, "exp_pct") + e_bonus,
                    "coin_pct": _gem_pct(gem, "coin_pct") + c_bonus,
                }
            )
            return (result.player_hp, result.carry, True)

        async def run_chain(hp: int, carry: dict) -> None:
            """连战：胜利后 20% 概率再打一次主怪，每次挑战最多 2 次，输了就停。"""
            if gem is None or not gem.chain or hp <= 0:
                return
            count = 0
            while count < self.tuning.value(
                "chain_max_triggers"
            ) and self.context.random.random() * 100 < self.tuning.value("chain_chance_pct"):
                count += 1
                (hp, carry, won) = await chain_fight(monster, hp, carry, "chain")
                if not won:
                    return

        (chain_hp, chain_carry) = (first.player_hp, first.carry)
        if "dungeon_double" in charms:
            extra = self.catalog.pick_encounter(d, reduce_normal=year)
            (chain_hp, chain_carry, _) = await chain_fight(extra, chain_hp, chain_carry, "double")
        if monster.kind != "boss":
            await run_chain(chain_hp, chain_carry)
            run.pity = pity
            return
        hidden = self.catalog.roll_hidden(d, certain=pinned, hidden_bonus=self.gem_drop(gem))
        await run_chain(chain_hp, chain_carry)
        if hidden is None:
            steps.append({"kind": "hidden_miss"})
            run.pity = pity
            return
        second = fight(rules, spec, self._monster_spec(hidden), rng=rng)
        steps.append({"kind": "hidden_appear", "pinned": pinned, "monster": hidden})
        steps.append({"kind": "fight", "role": "hidden", "monster": hidden, "battle": second})
        hidden_bless = self._bless_step(steps, gem, player.level, hidden.level)
        if second.won:
            mark = self.panel.kill_mark_pct(spec, second.foe_stacks, second.won)
            # 隐秘BOSS只按基础掉率：装备掉率（装备、年卡、幸运符、沉沦印记）和特殊掉率（定制宝石）都不加成
            hidden_loot = self.catalog.roll_loot(hidden)
            hidden_props = self.catalog.roll_prop_loot(hidden)
            e_bonus = item_exp_pct + mark + year_exp + hidden_bless + charm_exp
            c_bonus = mark + year_coin + charm_coin
            hidden_grant = await self.settle(
                openid, hidden, hidden_loot, hidden_props, gem, e_bonus, c_bonus
            )
            gems = [
                n
                for n in received_loot(hidden_loot, hidden_grant)
                if self.context.item_slot(n) == "gem"
            ]
            hidden_gain = int(self.tuning.value("pity_gain")["hidden"])
            hidden_cut = d.id * int(self.tuning.value("hidden_gem_pity_per_dungeon"))
            if gems:
                steps.append({"kind": "hidden_gem", "cut": hidden_cut})
            pity = await self.players.adjust_pity(
                openid, hidden_gain - hidden_cut if gems else hidden_gain
            )
            steps.append(
                {
                    "kind": "grant",
                    "grant": hidden_grant,
                    "exp_pct": _gem_pct(gem, "exp_pct") + e_bonus,
                    "coin_pct": _gem_pct(gem, "coin_pct") + c_bonus,
                }
            )
        run.pity = pity

    def _bless_step(
        self, steps: list[dict[str, Any]], gem: Any, level: int, monster_level: int
    ) -> int:
        exp = self.bless_exp_pct(gem, level, monster_level)
        if bless_active(gem, level, monster_level) or exp:
            steps.append(
                {"kind": "bless", "active": bless_active(gem, level, monster_level), "exp_pct": exp}
            )
        return exp

    async def _explore(
        self, steps: list[dict[str, Any]], gem: Any, openid: str
    ) -> tuple[int, int, int]:
        """探寻：胜利后四项各 25% 独立判定（经验 +20%、代币 +40%、体力 +1、保底 +1）。"""
        if gem is None or not gem.explore:
            return (0, 0, 0)
        bits: list[str] = []
        exp_bonus = coin_bonus = pity_gain = 0
        if self.context.random.random() * 100 < self.tuning.value("explore_chance_pct"):
            exp_bonus = self.tuning.value("explore_exp_pct")
            bits.append(f"经验 +{self.tuning.value('explore_exp_pct')}%")
        if self.context.random.random() * 100 < self.tuning.value("explore_chance_pct"):
            coin_bonus = self.tuning.value("explore_coin_pct")
            bits.append(f"代币 +{self.tuning.value('explore_coin_pct')}%")
        if self.context.random.random() * 100 < self.tuning.value("explore_chance_pct"):
            if (await self.players.grant_stamina(openid, 1)).gained:
                bits.append("体力 +1")
        if self.context.random.random() * 100 < self.tuning.value("explore_chance_pct"):
            pity_gain = 1
            bits.append("保底值 +1")
        if bits:
            steps.append({"kind": "explore", "bits": bits})
        return (exp_bonus, coin_bonus, pity_gain)

    async def _win_bonus(self, steps: list[dict[str, Any]], openid: str, pity: int) -> int:
        """胜利后：定制宝石的体力、必遇进度。"""
        gain = await self.sponsor.on_fight_win(openid, True)
        if gain is not None:
            (_name, pity_add, stamina_add) = gain
            if pity_add:
                pity += pity_add
            if pity_add or stamina_add:
                steps.append(
                    {"kind": "gem_gain", "pity": pity_add or 0, "stamina": stamina_add or 0}
                )
        progress = await self.sponsor.boss_pity_progress(openid)
        if progress is not None:
            steps.append({"kind": "boss_progress", "fights": progress[0], "every": progress[1]})
        return pity

    async def cross_challenge(self, openid: str, monster_name: str) -> DungeonRun:
        """跨界符：使用成功后立即挑战选定的怪物（体力和冷却同副本挑战）。"""
        m = self.catalog.find_monster(monster_name)
        player = await self.state.get_player(openid)
        if m is None or player is None:
            return DungeonRun(ok=False, error="bad_monster" if player else "no_user")
        d = self.catalog.cross_dungeon_for(m.id, player.level)
        if d is None:
            return DungeonRun(ok=False, error="locked")
        return await self.challenge(openid, d.id, m)
