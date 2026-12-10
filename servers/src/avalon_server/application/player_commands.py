from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from avalon_server.domains.adventure.tower import TowerService
    from avalon_server.domains.adventure.world_boss import WorldBossService
    from avalon_server.domains.players.benefits import BenefitsService
    from avalon_server.domains.players.checkin import CheckinService
    from avalon_server.domains.players.context import GameContext
    from avalon_server.domains.players.service import PlayerService
    from avalon_server.domains.players.tuning import TuningPolicy
from dataclasses import asdict
from typing import Any

from avalon_contracts.api.game import RequestBody
from avalon_contracts.errors import GameError
from avalon_server.application.player_views import PlayerViews
from avalon_server.application.repositories import GameApplicationRepository
from avalon_server.application.validation import checked


class PlayerCommands:
    def __init__(
        self,
        *,
        checkin: CheckinService,
        context: GameContext,
        players: PlayerService,
        repository: GameApplicationRepository,
        sponsor: BenefitsService,
        tower: TowerService,
        tuning: TuningPolicy,
        views: PlayerViews,
        world_boss: WorldBossService,
    ) -> None:
        self.checkin = checkin
        self.context = context
        self.players = players
        self.repository = repository
        self.sponsor = sponsor
        self.tower = tower
        self.tuning = tuning
        self.views = views
        self.world_boss = world_boss

    async def _handle_panel(
        self,
        key: str,
        openid: str,
        path: dict,
        query: dict,
        body: RequestBody | None,
        superuser: bool,
    ) -> Any:
        return await self.views.player_panel(openid)

    async def _handle_profile_sync(
        self,
        key: str,
        openid: str,
        path: dict,
        query: dict,
        body: RequestBody | None,
        superuser: bool,
    ) -> Any:
        account = await self.players.touch_account(openid, body.user_id, body.name)
        if body.group_id:
            await self.players.remember_group(body.group_id)
        return account

    async def _handle_profile(
        self,
        key: str,
        openid: str,
        path: dict,
        query: dict,
        body: RequestBody | None,
        superuser: bool,
    ) -> Any:
        row = await self.repository.account.get_or_none(openid=openid)
        if row is None:
            raise GameError("not_found")
        return {
            "openid": row.openid,
            "user_id": row.user_id,
            "name": row.name,
            "created_at": int(row.created_at.timestamp()),
        }

    async def _handle_checkin(
        self,
        key: str,
        openid: str,
        path: dict,
        query: dict,
        body: RequestBody | None,
        superuser: bool,
    ) -> Any:
        result = await self.checkin.checkin(openid)
        bonus = await self.sponsor.checkin_bonus(openid) if not result.already_today else None
        return {**asdict(result), "bonus": bonus}

    async def _handle_makeup(
        self,
        key: str,
        openid: str,
        path: dict,
        query: dict,
        body: RequestBody | None,
        superuser: bool,
    ) -> Any:
        return checked(await self.checkin.makeup_checkin(openid, body.days))

    async def _handle_tower_status(
        self,
        key: str,
        openid: str,
        path: dict,
        query: dict,
        body: RequestBody | None,
        superuser: bool,
    ) -> Any:
        (status, stamina, used) = await self.tower.tower_status(openid)
        return {
            "status": status,
            "stamina": stamina,
            "used": used,
            "bonus": await self.tower.tower_free_bonus(openid),
        }

    async def _handle_boss_status(
        self,
        key: str,
        openid: str,
        path: dict,
        query: dict,
        body: RequestBody | None,
        superuser: bool,
    ) -> Any:
        if not await self.players.user_exists(openid):
            raise GameError("no_user")
        status = await self.world_boss.world_boss_status(openid)
        boss = await self.world_boss.boss_day(self.context.today(), create=False)
        return {
            **asdict(status),
            "boss_hp": int(boss.hp),
            "boss_max_hp": int(boss.max_hp),
            "limit": self.tuning.value("world_boss_daily_limit"),
            "cooldown_left": max(
                0,
                self.tuning.value("world_boss_cooldown")
                - int(self.context.now() - status.last_time),
            ),
        }

    def handlers(self):
        return {
            "panel": self._handle_panel,
            "profile_sync": self._handle_profile_sync,
            "profile": self._handle_profile,
            "checkin": self._handle_checkin,
            "makeup": self._handle_makeup,
            "tower_status": self._handle_tower_status,
            "boss_status": self._handle_boss_status,
        }
