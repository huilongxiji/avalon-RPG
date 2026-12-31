from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from avalon_server.domains.adventure.dungeon import DungeonService
    from avalon_server.domains.adventure.tower import TowerService
    from avalon_server.domains.adventure.world_boss import WorldBossService
    from avalon_server.domains.players.context import GameContext
    from avalon_server.domains.players.service import PlayerService
    from avalon_server.domains.players.tuning import TuningPolicy
from dataclasses import asdict
from datetime import date
from typing import Any

from avalon_contracts.api.game import RequestBody
from avalon_contracts.errors import GameError
from avalon_server.application.player_views import PlayerViews
from avalon_server.application.validation import checked, positive


class AdventureCommands:
    def __init__(
        self,
        *,
        context: GameContext,
        dungeon: DungeonService,
        players: PlayerService,
        tower: TowerService,
        tuning: TuningPolicy,
        views: PlayerViews,
        world_boss: WorldBossService,
    ) -> None:
        self.context = context
        self.dungeon = dungeon
        self.players = players
        self.tower = tower
        self.tuning = tuning
        self.views = views
        self.world_boss = world_boss

    async def _handle_dungeon(
        self,
        key: str,
        openid: str,
        path: dict,
        query: dict,
        body: RequestBody | None,
        superuser: bool,
    ) -> Any:
        return checked(await self.dungeon.challenge(openid, positive(path["id"])))

    async def _handle_sweep(
        self,
        key: str,
        openid: str,
        path: dict,
        query: dict,
        body: RequestBody | None,
        superuser: bool,
    ) -> Any:
        return await self.dungeon.sweep(openid, positive(path["id"]))

    async def _handle_tower(
        self,
        key: str,
        openid: str,
        path: dict,
        query: dict,
        body: RequestBody | None,
        superuser: bool,
    ) -> Any:
        result = await self.tower.climb(openid, confirmed=body.confirmed)
        if not result.ok and result.error == "confirm":
            raise GameError(
                "confirm",
                used=result.used,
                stamina=result.stamina,
                cost=self.tuning.value("tower_extra_stamina"),
            )
        return {
            **asdict(checked(result)),
            "cost": self.tuning.value("tower_extra_stamina") if result.paid else 0,
        }

    async def _handle_boss(
        self,
        key: str,
        openid: str,
        path: dict,
        query: dict,
        body: RequestBody | None,
        superuser: bool,
    ) -> Any:
        result = checked(await self.world_boss.challenge(openid, superuser=superuser))
        return {
            **asdict(result),
            "remaining_attempts": max(
                0, self.tuning.value("world_boss_daily_limit") - result.record.used
            ),
            "cooldown": self.tuning.value("world_boss_cooldown"),
            "rules": self.views.boss_rules(),
        }

    async def _handle_rank(
        self,
        key: str,
        openid: str,
        path: dict,
        query: dict,
        body: RequestBody | None,
        superuser: bool,
    ) -> Any:
        try:
            day = date.fromisoformat(query["day"]) if query.get("day") else self.context.today()
        except ValueError as exc:
            raise GameError("invalid", "日期格式应为 YYYY-MM-DD") from exc
        rows = await self.world_boss.world_boss_rank(
            day, min(100, positive(query.get("limit"), self.tuning.value("world_boss_top_n")))
        )
        items = [
            {
                "openid": owner,
                "name": await self.players.account_name(openid=owner) or owner,
                "damage": damage,
            }
            for (owner, damage) in rows
        ]
        return (
            {"items": items, "rules": self.views.boss_rules()}
            if query.get("with_rules") == "true"
            else items
        )

    async def _handle_tower_pick(
        self,
        key: str,
        openid: str,
        path: dict,
        query: dict,
        body: RequestBody | None,
        superuser: bool,
    ) -> Any:
        return await self.tower.pick(openid, body.dungeon_id, body.index)

    def handlers(self):
        return {
            "dungeon": self._handle_dungeon,
            "sweep": self._handle_sweep,
            "tower": self._handle_tower,
            "tower_pick": self._handle_tower_pick,
            "boss": self._handle_boss,
            "rank": self._handle_rank,
        }
