from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from avalon_server.domains.economy.wallet import WalletService
    from avalon_server.domains.players.context import GameContext
    from avalon_server.domains.players.panel import PlayerPanelService
    from avalon_server.domains.players.service import PlayerService
    from avalon_server.domains.players.state import PlayerState
    from avalon_server.domains.players.tuning import TuningPolicy
    from avalon_server.domains.rules.runtime import RuleRuntime
    from avalon_server.domains.statistics.ledger import LedgerService
    from avalon_server.infrastructure.unit_of_work import CoreUnitOfWork
from datetime import date, timedelta

from avalon_contracts.api.game_results import WorldBossResult, WorldBossStatus
from avalon_engine.battle import build_world_boss, fight
from avalon_server.domains.adventure.models import WorldBossRun
from avalon_server.domains.adventure.repositories import WorldBossServiceRepository


class WorldBossService:
    """管理世界 BOSS 挑战、每日伤害排行和幂等奖励结算。"""

    def __init__(
        self,
        *,
        context: GameContext,
        ledger: LedgerService,
        panel: PlayerPanelService,
        players: PlayerService,
        runtime: RuleRuntime,
        state: PlayerState,
        tuning: TuningPolicy,
        uow: CoreUnitOfWork,
        wallet: WalletService,
        repository: WorldBossServiceRepository,
    ) -> None:
        self.context = context
        self.ledger = ledger
        self.panel = panel
        self.players = players
        self.runtime = runtime
        self.state = state
        self.tuning = tuning
        self.uow = uow
        self.wallet = wallet
        self.repository = repository

    async def world_boss_status(self, openid: str) -> WorldBossStatus:
        row = await self.repository.world_boss_daily.get_or_none(
            player_id=openid, day=self.context.today()
        )
        return (
            WorldBossStatus(0, 0)
            if row is None
            else WorldBossStatus(row.used, int(row.last_time or 0))
        )

    async def world_boss_challenge(
        self, openid: str, damage: int, *, superuser: bool = False
    ) -> WorldBossResult:
        """记一次挑战：次数 +1、累计当天伤害、给 5 普通体力。次数和冷却在这里再检查一次。"""
        if not isinstance(damage, int) or damage < 0:
            return WorldBossResult(ok=False, error="bad_qty")
        async with self.uow.transaction():
            player = await self.state.get_player(openid)
            if player is None:
                return WorldBossResult(ok=False, error="no_user")
            day = self.context.today()
            row = await self.repository.world_boss_daily.get_or_none(player_id=openid, day=day)
            now = int(self.context.now())
            (used, last) = (row.used, int(row.last_time or 0)) if row else (0, 0)
            if not superuser:
                if row is None:
                    row = await self.repository.world_boss_daily.create(
                        player_id=openid, day=day, used=0, last_time=0
                    )
                if used >= self.tuning.value("world_boss_daily_limit"):
                    return WorldBossResult(ok=False, error="full", used=used)
                if last and now - last < self.tuning.value("world_boss_cooldown"):
                    return WorldBossResult(
                        ok=False,
                        error="cooldown",
                        used=used,
                        cooldown_left=self.tuning.value("world_boss_cooldown") - (now - last),
                    )
                row.used += 1
                row.last_time = now
                await self.repository.save(row, update_fields=["used", "last_time"])
            total = await self.repository.world_boss_damage.get_or_none(player_id=openid, day=day)
            if not superuser and self.context.local_now().hour < self.tuning.value(
                "world_boss_settle_hour"
            ):
                if total is None:
                    total = await self.repository.world_boss_damage.create(
                        player_id=openid, day=day, damage=damage
                    )
                else:
                    total.damage = int(total.damage) + damage
                    await self.repository.save(total, update_fields=["damage"])
            old = player.stamina
            player.stamina = max(
                old,
                min(
                    self.tuning.value("stamina_cap"),
                    old + self.tuning.value("world_boss_challenge_stamina"),
                ),
            )
            await self.repository.save(player, update_fields=["stamina"])
            return WorldBossResult(
                ok=True,
                used=used + 1 if not superuser else used,
                total_damage=int(total.damage) if total else 0,
                stamina_gained=player.stamina - old,
                stamina=player.stamina,
            )

    async def world_boss_rank(
        self, day: date | str, limit: int | None = None
    ) -> list[tuple[str, int]]:
        """当天累计伤害排行（降序），最多 limit 名。"""
        day = date.fromisoformat(day) if isinstance(day, str) else day
        limit = self.tuning.value("world_boss_top_n") if limit is None else limit
        rows = (
            await self.repository.world_boss_damage.filter(day=day, damage__gt=0)
            .order_by("-damage", "player_id")
            .limit(limit)
        )
        return [(r.player_id, int(r.damage)) for r in rows]

    async def world_boss_settle_if_due(self) -> str | None:
        """结算排名奖励：结算截止日及之前所有尚未结算的历史伤害排行；已结算过的不重复。返回最新结算的日期。"""
        async with self.uow.transaction():
            if self.runtime.get() is None:
                return None
            cutoff_day = (
                self.context.today()
                if self.context.local_now().hour >= self.tuning.value("world_boss_settle_hour")
                else self.context.today() - timedelta(days=1)
            )
            damage_days = set(
                await self.repository.world_boss_damage.filter(
                    day__lte=cutoff_day, damage__gt=0
                )
                .distinct()
                .values_list("day", flat=True)
            )
            candidate_days = sorted(damage_days | {cutoff_day})
            settled_days = set(
                await self.repository.world_boss_settle.filter(
                    day__in=candidate_days, done=True
                ).values_list("day", flat=True)
            )
            due_days = [d for d in candidate_days if d not in settled_days]
            if not due_days:
                return None
            for day in due_days:
                ranked = await self.repository.world_boss_damage.filter(
                    day=day, damage__gt=0
                ).order_by("-damage", "player_id")
                with self.ledger.operation(
                    "world_boss_settle", "system", "world_boss_settle:" + day.isoformat()
                ):
                    for position, row in enumerate(ranked, start=1):
                        owner = row.player_id
                        if not await self.repository.player.exists(openid=owner):
                            continue
                        coins = next(
                            (
                                c
                                for (cap, c) in self.tuning.value("world_boss_reward_tiers")
                                if position <= cap
                            ),
                            self.tuning.value("world_boss_participation_coins"),
                        )
                        await self.wallet.credit_world_coins(owner, coins)
                existing = await self.repository.world_boss_settle.get_or_none(day=day)
                if existing is None:
                    await self.repository.world_boss_settle.create(day=day, done=True)
                else:
                    existing.done = True
                    await self.repository.save(existing, update_fields=["done"])
        return due_days[-1].isoformat()

    async def challenge(self, openid: str, *, superuser: bool = False) -> WorldBossRun:
        async with self.uow.transaction():
            "挑战一次世界BOSS（先惰性结算，再检查次数和冷却，打完记录伤害）。"
            if not await self.players.user_exists(openid):
                return WorldBossRun(ok=False, error="no_user")
            await self.world_boss_settle_if_due()
            if not superuser:
                status = await self.world_boss_status(openid)
                if status.used >= self.tuning.value("world_boss_daily_limit"):
                    return WorldBossRun(ok=False, error="full")
                if status.last_time:
                    wait = self.tuning.value("world_boss_cooldown") - int(
                        self.context.now() - status.last_time
                    )
                    if wait > 0:
                        return WorldBossRun(ok=False, error="cooldown", cooldown_left=wait)
            spec = await self.panel.battle_spec(openid)
            if spec is None:
                return WorldBossRun(ok=False, error="no_user")
            rules = self.context.rules()
            result = fight(
                rules, spec, build_world_boss(rules, spec.level), rng=self.context.game_rng()
            )
            damage = result.monster_max_hp - result.monster_hp
            record = await self.world_boss_challenge(openid, damage, superuser=superuser)
            if not record.ok:
                return WorldBossRun(
                    ok=False, error=record.error, cooldown_left=record.cooldown_left, record=record
                )
            return WorldBossRun(
                ok=True,
                damage=damage,
                record=record,
                battle=result,
                superuser=superuser,
                after_settle=self.context.local_now().hour
                >= self.tuning.value("world_boss_settle_hour"),
            )
