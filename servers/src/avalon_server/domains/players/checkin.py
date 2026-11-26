from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from avalon_server.domains.players.context import GameContext
    from avalon_server.domains.players.service import PlayerService
    from avalon_server.domains.players.state import PlayerState
    from avalon_server.domains.players.tuning import TuningPolicy
    from avalon_server.infrastructure.unit_of_work import CoreUnitOfWork
from datetime import date, timedelta

from avalon_contracts.api.game_results import CheckinResult, MakeupResult

from avalon_server.domains.players.policies import _apply_gap, _missed_days, checkin_pity
from avalon_server.domains.players.repositories import CheckinServiceRepository
from avalon_server.infrastructure.models.game import Checkin


class CheckinService:
    """完成每日签到、连续签到恢复和补签奖励的原子结算。"""

    def __init__(
        self,
        *,
        context: GameContext,
        players: PlayerService,
        state: PlayerState,
        tuning: TuningPolicy,
        uow: CoreUnitOfWork,
        repository: CheckinServiceRepository,
    ) -> None:
        self.context = context
        self.players = players
        self.state = state
        self.tuning = tuning
        self.uow = uow
        self.repository = repository

    def stamina_gain(self, level: int, count: int) -> int:
        return int(
            self.tuning.formula(
                "checkin_stamina",
                base=self.tuning.value("stamina_per_checkin"),
                level=int(level),
                count=int(count),
            )
        )

    async def _bump_daily(self, day: date) -> int:
        row = await self.repository.checkin_daily.get_or_none(day=day)
        if row is None:
            await self.repository.checkin_daily.create(day=day, count=1)
            return 1
        row.count += 1
        await self.repository.save(row, update_fields=["count"])
        return row.count

    async def _checkin_row(self, openid: str) -> Checkin:
        row = await self.repository.checkin.get_or_none(player_id=openid)
        return row if row is not None else await self.repository.checkin.create(player_id=openid)

    async def checkin(self, openid: str) -> CheckinResult:
        today = self.context.today()
        yesterday = today - timedelta(days=1)
        year_card = any(
            (kind == "year" for (kind, _) in await self.players.active_sponsor_cards(openid))
        )
        async with self.uow.transaction():
            created = await self.state.create_player_if_missing(openid)
            state = await self._checkin_row(openid)
            user = await self.repository.player.get(openid=openid)
            if state.last_date == today:
                return CheckinResult(
                    created=created,
                    already_today=True,
                    rank=0,
                    count=state.count,
                    stamina=user.stamina,
                    gained=0,
                    streak=state.streak,
                    owed=state.owed,
                )
            last = state.last_date
            (streak, owed, saved, broke) = (
                state.streak,
                state.owed,
                state.saved_streak,
                state.break_owed,
            )
            consecutive = last == yesterday
            if last is None:
                streak = 1
            elif consecutive:
                streak += 1
            else:
                (streak, owed, saved, broke) = _apply_gap(
                    streak, owed, saved, broke, _missed_days(last, today)
                )
            new_count = state.count + 1
            gained = self.stamina_gain(user.level, new_count)
            if year_card:
                gained = gained * (100 + self.tuning.value("year_checkin_stamina_pct")) // 100
            gained = max(0, min(self.tuning.value("stamina_cap") - user.stamina, gained))
            user.stamina += gained
            await self.repository.save(user, update_fields=["stamina"])
            pity_gained = checkin_pity(user.level, self.context.random) if consecutive else 0
            pity = await self.state.read_pity(openid)
            if pity_gained:
                pity = await self.state.write_pity(openid, pity + pity_gained)
            (state.count, state.last_date) = (new_count, today)
            (state.streak, state.owed, state.saved_streak, state.break_owed) = (
                streak,
                owed,
                saved,
                broke,
            )
            await self.repository.save(state)
            rank = await self._bump_daily(today)
            return CheckinResult(
                created=created,
                already_today=False,
                rank=rank,
                count=new_count,
                stamina=user.stamina,
                gained=gained,
                streak=streak,
                owed=owed,
                pity_gained=pity_gained,
                pity=pity,
            )

    async def makeup_checkin(self, openid: str, days: int | None) -> MakeupResult:
        if days is not None and days <= 0:
            return MakeupResult(ok=False, error="bad_qty")
        async with self.uow.transaction():
            return await self.apply_makeup(openid, days)

    async def apply_makeup(self, openid: str, days: int | None) -> MakeupResult:
        """补签（不开事务，补签符使用时在道具的事务里调用）。"""
        if days is not None and days <= 0:
            return MakeupResult(ok=False, error="bad_qty")
        today = self.context.today()
        yesterday = today - timedelta(days=1)
        state = await self.repository.checkin.get_or_none(player_id=openid)
        user = await self.state.get_player(openid)
        if state is None or user is None:
            return MakeupResult(ok=False, error="no_user")
        last_date = state.last_date
        (streak, owed, saved, broke) = (
            state.streak,
            state.owed,
            state.saved_streak,
            state.break_owed,
        )
        extra = _missed_days(last_date, today)
        if extra > 0 and owed == 0:
            (streak, owed, saved, broke) = _apply_gap(streak, owed, saved, broke, extra)
            if last_date is not None and last_date < yesterday:
                last_date = yesterday
        if owed <= 0:
            return MakeupResult(
                ok=False,
                error="no_owed",
                count=state.count,
                streak=streak,
                owed=0,
                stamina=user.stamina,
            )
        fill = owed if days is None else min(days, owed)
        count = state.count
        gained = 0
        for _ in range(fill):
            count += 1
            gained += self.stamina_gain(user.level, count)
            owed -= 1
        restored = False
        if owed == 0:
            signed_today = last_date == today
            streak = saved + broke + (1 if signed_today else 0)
            if not signed_today:
                last_date = yesterday
            saved = broke = 0
            restored = True
        gained = max(0, min(self.tuning.value("stamina_cap") - user.stamina, gained))
        user.stamina += gained
        await self.repository.save(user, update_fields=["stamina"])
        (state.count, state.last_date) = (count, last_date)
        (state.streak, state.owed, state.saved_streak, state.break_owed) = (
            streak,
            owed,
            saved,
            broke,
        )
        await self.repository.save(state)
        return MakeupResult(
            ok=True,
            days=fill,
            gained=gained,
            count=count,
            streak=streak,
            owed=owed,
            stamina=user.stamina,
            restored=restored,
        )
