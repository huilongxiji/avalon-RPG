from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from avalon_server.domains.adventure.catalog import AdventureRules
    from avalon_server.domains.adventure.dungeon import DungeonService
    from avalon_server.domains.players.benefits import BenefitsService
    from avalon_server.domains.players.context import GameContext
    from avalon_server.domains.players.panel import PlayerPanelService
    from avalon_server.domains.players.service import PlayerService
    from avalon_server.domains.players.state import PlayerState
    from avalon_server.domains.players.tuning import TuningPolicy
    from avalon_server.infrastructure.unit_of_work import CoreUnitOfWork
from dataclasses import replace

from avalon_contracts.rules.monster import DungeonDef, MonsterDef
from avalon_engine.battle import build_monster, fight

from avalon_server.domains.adventure.models import TowerRun
from avalon_server.domains.adventure.repositories import TowerServiceRepository


class TowerService:
    """管理爬塔次数、连续战斗与退出时的累计奖励。"""

    def __init__(
        self,
        *,
        catalog: AdventureRules,
        context: GameContext,
        dungeon: DungeonService,
        panel: PlayerPanelService,
        players: PlayerService,
        sponsor: BenefitsService,
        state: PlayerState,
        tuning: TuningPolicy,
        uow: CoreUnitOfWork,
        repository: TowerServiceRepository,
    ) -> None:
        self.catalog = catalog
        self.context = context
        self.dungeon = dungeon
        self.panel = panel
        self.players = players
        self.sponsor = sponsor
        self.state = state
        self.tuning = tuning
        self.uow = uow
        self.repository = repository

    async def tower_status(self, openid: str) -> tuple[str, int, int]:
        """今天能不能爬塔：free / paid / full / no_stamina / no_user，当前体力，今天已用次数。"""
        player = await self.state.get_player(openid)
        if player is None:
            return ("no_user", 0, 0)
        stamina = player.stamina + player.special_stamina
        row = await self.repository.tower_daily.get_or_none(
            player_id=openid, day=self.context.today()
        )
        (used, paid, bonus) = (row.used, row.paid, row.bonus_free) if row else (0, 0, 0)
        if used >= self.tuning.value("tower_daily_limit") + bonus:
            return ("full", stamina, used)
        if used - paid >= self.tuning.value("tower_free_runs") + bonus:
            return (
                "no_stamina" if stamina < self.tuning.value("tower_extra_stamina") else "paid",
                stamina,
                used,
            )
        return ("free", stamina, used)

    async def commit_tower_run(self, openid: str, paid: bool = False) -> None:
        async with self.uow.transaction():
            row = await self.repository.tower_daily.get_or_none(
                player_id=openid, day=self.context.today()
            )
            if row is None:
                await self.repository.tower_daily.create(
                    player_id=openid,
                    day=self.context.today(),
                    used=1,
                    paid=1 if paid else 0,
                    bonus_free=0,
                )
            else:
                row.used += 1
                row.paid += 1 if paid else 0
                await self.repository.save(row, update_fields=["used", "paid"])

    async def tower_free_bonus(self, openid: str) -> int:
        row = await self.repository.tower_daily.get_or_none(
            player_id=openid, day=self.context.today()
        )
        return row.bonus_free if row else 0

    def _monster_no(self, m: MonsterDef) -> int:
        return m.no if m.no is not None else -1

    def payout(self, killed: list[tuple[DungeonDef, MonsterDef]]) -> tuple[int, int]:
        if not killed:
            return (0, 0)
        bosses = [(d, m) for (d, m) in killed if m.kind == "boss"]
        if any((d.id == 1 for (d, _) in bosses)):
            (_, m) = max(bosses, key=lambda x: (x[0].id, self._monster_no(x[1])))
            return (m.exp * 3, m.coins * 3)
        (_, m) = max(killed, key=lambda x: (x[0].id, self._monster_no(x[1])))
        return (m.exp * 2, m.coins * 2)

    async def _climb(
        self, openid: str, run: TowerRun, year: bool, special_bonus: int, spec, item_drop_pct: int
    ):
        rules = self.context.rules()
        rng = self.context.game_rng()
        loot: list[str] = []
        prop_loot: list[str] = []
        killed: list[tuple[DungeonDef, MonsterDef]] = []
        mark_exp = mark_coins = 0
        hp: int | None = None
        carry: dict | None = None
        started = False
        for d in self.catalog.sorted_dungeons():
            for entry in self.catalog.sorted_encounters(d):
                m = self.catalog.monster(entry.monster_id)
                if m is None or m.kind == "hidden":
                    continue
                started = True
                result = fight(
                    rules,
                    spec,
                    build_monster(rules, m),
                    rng=rng,
                    hp=hp,
                    carry=carry,
                    entry=m.kind == "boss",
                )
                carry = result.carry
                if not result.won:
                    run.fights.append(
                        {"dungeon": d, "monster": m, "battle": result, "heal": 0, "drops": []}
                    )
                    (run.outcome, run.lost_at) = ("lost", d)
                    (exp, coins) = self.payout(killed)
                    return (exp + mark_exp, coins + mark_coins, loot, prop_loot)
                heal = (
                    (result.player_max_hp - result.player_hp)
                    * self.tuning.value("heal_percent").get(m.kind, 0)
                    // 100
                )
                hp = result.player_hp + heal
                keep = self.tuning.value("drop_keep").get(m.kind, 100)
                mark = self.panel.kill_mark_pct(spec, result.foe_stacks, result.won)
                equip = self.catalog.roll_loot(
                    m,
                    keep=keep,
                    special_bonus=special_bonus,
                    gear_bonus=item_drop_pct
                    + (self.tuning.value("year_equipment_drop_pct") if year else 0),
                    mark_bonus=mark,
                )
                props_won = self.catalog.roll_prop_loot(m, keep=keep)
                loot.extend(equip)
                prop_loot.extend(props_won)
                killed.append((d, m))
                if mark:
                    mark_exp += m.exp * mark // 100
                    mark_coins += m.coins * mark // 100
                run.fights.append(
                    {
                        "dungeon": d,
                        "monster": m,
                        "battle": result,
                        "heal": heal,
                        "drops": equip + props_won,
                    }
                )
        (exp, coins) = self.payout(killed)
        if not started:
            run.outcome = "empty"
            return (0, 0, loot, prop_loot)
        run.outcome = "cleared"
        return (exp + mark_exp, coins + mark_coins, loot, prop_loot)

    async def climb(self, openid: str, *, confirmed: bool = True) -> TowerRun:
        async with self.uow.transaction():
            '"爬塔"。需要付费进入时，confirmed=False 只返回 status=paid 让玩家确认，不扣体力。'
            if not await self.players.user_exists(openid):
                return TowerRun(ok=False, error="no_user")
            wait = await self.dungeon.cooldown_left(openid)
            if wait > 0:
                return TowerRun(ok=False, error="cooldown", cooldown_left=wait)
            self.dungeon.occupy(openid)
            (status, stamina, used) = await self.tower_status(openid)
            if status in ("no_user", "full", "no_stamina"):
                self.dungeon.release(openid)
                return TowerRun(ok=False, error=status, status=status, stamina=stamina, used=used)
            paid = status == "paid"
            if paid and (not confirmed):
                self.dungeon.release(openid)
                return TowerRun(
                    ok=False, error="confirm", status=status, stamina=stamina, used=used, paid=True
                )
            run = TowerRun(ok=True, status=status, used=used, stamina=stamina, paid=paid)
            if paid:
                (spent, error, remaining) = await self.players.spend_stamina(
                    openid, self.tuning.value("tower_extra_stamina")
                )
                if not spent:
                    self.dungeon.release(openid)
                    return TowerRun(
                        ok=False, error=error, status=status, stamina=remaining, used=used
                    )
                run.stamina = remaining
            self.dungeon.occupy(openid)
            try:
                year = await self.sponsor.year_card_active(openid)
                gem = await self.sponsor.equipped_gem(openid)
                spec = await self.panel.battle_spec(
                    openid, bless_level=2 if gem is not None and gem.bless else 0
                )
                if spec is None:
                    raise LookupError("no_user")
                item_drop_pct = self.panel.item_bonuses(await self.panel.worn_items(openid))[1]
                (exp, coins, loot, prop_loot) = await self._climb(
                    openid, run, year, self.dungeon.gem_drop(gem), spec, item_drop_pct
                )
                if year:
                    exp = exp * (100 + self.tuning.value("year_exp_bonus_pct")) // 100
                    coins = coins * (100 + self.tuning.value("year_coin_bonus_pct")) // 100
                grant = await self.dungeon.grant_dungeon_rewards(
                    openid, exp, coins, [(name, 1) for name in loot]
                )
                if not grant.ok:
                    raise LookupError("grant")
                extras = [await self.dungeon.grant_prop_drop(openid, name, 1) for name in prop_loot]
                run.grant = replace(grant, items=grant.items + tuple(extras)) if extras else grant
                await self.commit_tower_run(openid, paid)
            except BaseException:
                self.dungeon.release(openid)
                raise
            return run
