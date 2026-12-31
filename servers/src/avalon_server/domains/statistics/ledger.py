from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from avalon_server.domains.players.context import GameContext
    from avalon_server.domains.players.service import PlayerService
    from avalon_server.infrastructure.unit_of_work import CoreUnitOfWork
import asyncio
import logging
from collections import defaultdict, deque
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import date, datetime, timezone
from uuid import uuid4

from avalon_server.domains.statistics.repositories import LedgerServiceRepository
from avalon_server.infrastructure.tracked import record_economy

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Operation:
    source: str
    actor: str
    operation_id: str
    rules_version: int | None
    task: asyncio.Task | None


class LedgerService:
    """把游戏变更同事务写入 outbox，重试投递至独立统计库。"""

    def __init__(
        self,
        *,
        context: GameContext,
        uow: CoreUnitOfWork,
        players: PlayerService,
        repository: LedgerServiceRepository,
    ) -> None:
        self.players = players
        self.context = context
        self.uow = uow
        self.repository = repository
        self._context = ContextVar("stats_operation", default=None)

    def current(self) -> Operation | None:
        value = self._context.get()
        return value if value and value.task is asyncio.current_task() else None

    @contextmanager
    def operation(self, source: str, actor: str, operation_id: str = ""):
        token = self._context.set(
            Operation(
                source,
                actor,
                operation_id or uuid4().hex,
                self.context.rules().version_id,
                asyncio.current_task(),
            )
        )
        try:
            with record_economy(self, self.players.exp_to_next_for):
                yield
        finally:
            self._context.reset(token)

    async def emit(self, kind: str, openid: str, **data) -> None:
        context = self.current()
        if context is None:
            return
        identity = uuid4().hex
        payload = {
            "id": identity,
            "kind": kind,
            "source": context.source,
            "actor": context.actor,
            "operation_id": context.operation_id,
            "rules_version": context.rules_version,
            "openid": openid,
            "at": datetime.fromtimestamp(self.context.now(), timezone.utc).isoformat(),
            "day": self.context.today().isoformat(),
            "data": data,
        }
        await self.repository.stats_outbox.create(id=identity, payload=payload)

    async def _fight(self, owner: str, monster: dict, battle: dict, dungeon_id: int | None):
        turns = battle.get("turns", [])
        await self.emit(
            "battle",
            owner,
            dungeon_id=dungeon_id,
            monster_id=str(monster.get("id", "world_boss")),
            won=battle["won"],
            rounds=battle["rounds"],
            outcome="win"
            if battle["won"]
            else "draw"
            if battle.get("draw")
            else "timeout"
            if battle.get("timeout")
            else "loss",
            player_damage=sum(
                (max(0, t.get("total", t.get("damage", 0))) for t in turns if t["side"] == "player")
            ),
            foe_damage=sum(
                (max(0, t.get("total", t.get("damage", 0))) for t in turns if t["side"] != "player")
            ),
            effects=battle.get("triggered", {}),
        )

    async def _drop(self, owner: str, row: dict, dungeon_id: int | None, monster_id: str):
        if row.get("ok") and row.get("quantity", 0) > 0:
            await self.emit(
                "drop",
                owner,
                item_name=row["name"],
                quantity=row["quantity"],
                dungeon_id=dungeon_id,
                monster_id=str(monster_id),
                status="sold" if row.get("error") == "sold" else "stored",
            )

    async def completed(self, key: str, owner: str, data: dict) -> None:
        if self.current() is None:
            return
        run = data.get("battle") if key == "prop_use" else data
        challenge = key in ("dungeon", "sweep", "tower", "boss") or (key == "prop_use" and bool(run))
        if await self.repository.player.exists(openid=owner):
            await self.emit(
                "activity",
                owner,
                checkin=key == "checkin" and (not data.get("already_today")),
                challenge=bool(challenge),
            )
        if not challenge:
            return
        if key == "boss":
            await self._fight(owner, {"id": "world_boss"}, data["battle"], None)
        elif key == "sweep":
            dungeon_id = data["dungeon"]["id"]
            for fight in data["fights"]:
                monster = fight["monster"]
                await self._fight(owner, monster, fight["battle"], dungeon_id)
                for row in (fight["grant"] or {}).get("items", []):
                    await self._drop(owner, row, dungeon_id, monster["id"])
        elif key == "tower":
            awards = defaultdict(deque)
            for item in (data.get("grant") or {}).get("items", []):
                awards[item["name"]].append(item)
            for fight in data["fights"]:
                (d, m) = (fight["dungeon"]["id"], fight["monster"])
                await self._fight(owner, m, fight["battle"], d)
                for name in fight["drops"]:
                    if awards[name]:
                        await self._drop(owner, awards[name].popleft(), d, m["id"])
        else:
            monster = ""
            dungeon_id = run["dungeon"]["id"]
            for step in run.get("steps", []):
                if step.get("battle"):
                    monster = step["monster"]["id"]
                    await self._fight(owner, step["monster"], step["battle"], dungeon_id)
                for row in (step.get("grant") or {}).get("items", []):
                    await self._drop(owner, row, dungeon_id, monster)

    async def flush(self, limit: int = 200) -> int:
        async with self.uow.transaction():
            rows = (
                await self.repository.stats_outbox.all().order_by("created_at", "id").limit(limit)
            )
            if not rows:
                return 0
            async with self.repository.transaction():
                days = set()
                for row in rows:
                    if await self.repository.deliver(row.payload):
                        days.add(date.fromisoformat(row.payload["day"]))
                for day in days:
                    await self.repository.refresh_day(day)
            await self.repository.stats_outbox.filter(id__in=[r.id for r in rows]).delete()
            return len(rows)

    async def delivery_loop(self, interval: float = 1):
        while True:
            try:
                delivered = await self.flush()
            except Exception:
                log.exception("统计流水投递失败，待投递事件已保留")
                delivered = 0
            await asyncio.sleep(0 if delivered == 200 else interval)
