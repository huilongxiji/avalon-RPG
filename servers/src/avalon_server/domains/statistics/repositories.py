from __future__ import annotations

from collections import Counter
from datetime import date, datetime

from avalon_contracts.api.stats import StatsFilter, StatsKind
from tortoise.functions import Avg, Count, Sum
from tortoise.transactions import in_transaction

from avalon_server.domains.repository import ModelRepository, RecordWriter
from avalon_server.infrastructure.models.game import Player, StatsOutbox
from avalon_server.infrastructure.models.stats import (
    BattleLog,
    DailyActivity,
    DailySummary,
    DropLog,
    EconomyLog,
    StatsEvent,
)


class LedgerServiceRepository(RecordWriter):
    """Persistence access required by LedgerService."""

    def __init__(self) -> None:
        self.battle_log: ModelRepository[BattleLog] = ModelRepository(BattleLog)
        self.daily_activity: ModelRepository[DailyActivity] = ModelRepository(DailyActivity)
        self.daily_summary: ModelRepository[DailySummary] = ModelRepository(DailySummary)
        self.drop_log: ModelRepository[DropLog] = ModelRepository(DropLog)
        self.economy_log: ModelRepository[EconomyLog] = ModelRepository(EconomyLog)
        self.player: ModelRepository[Player] = ModelRepository(Player)
        self.stats_event: ModelRepository[StatsEvent] = ModelRepository(StatsEvent)
        self.stats_outbox: ModelRepository[StatsOutbox] = ModelRepository(StatsOutbox)

    def transaction(self):
        return in_transaction("stats")

    async def deliver(self, payload: dict) -> bool:
        identity = payload["id"]
        if await self.stats_event.filter(id=identity).exists():
            return False
        at = datetime.fromisoformat(payload["at"])
        day = date.fromisoformat(payload["day"])
        await self.stats_event.create(
            id=identity, at=at, day=day, kind=payload["kind"], operation_id=payload["operation_id"]
        )
        common = {
            "event_id": identity,
            "at": at,
            "day": day,
            "openid": payload["openid"],
            "operation_id": payload["operation_id"],
            "source": payload["source"],
            "rules_version": payload["rules_version"],
        }
        data = payload["data"]
        if payload["kind"] == "economy":
            await self.economy_log.create(**common, actor=payload["actor"], **data)
        elif payload["kind"] == "battle":
            await self.battle_log.create(**common, **data)
        elif payload["kind"] == "drop":
            await self.drop_log.create(**common, **data)
        elif payload["kind"] == "activity":
            (row, _) = await self.daily_activity.get_or_create(day=day, openid=payload["openid"])
            row.checkin = row.checkin or data["checkin"]
            row.challenges += int(data["challenge"])
            await self.save(row, update_fields=["checkin", "challenges"])
        else:
            raise ValueError("未知的统计流水类型")
        return True

    async def refresh_day(self, day):
        total = (
            await self.daily_activity.filter(day=day)
            .annotate(total=Sum("challenges"))
            .values("total")
        )
        await self.daily_summary.update_or_create(
            day=day,
            defaults={
                "active_players": await self.daily_activity.filter(day=day).count(),
                "checkins": await self.daily_activity.filter(day=day, checkin=True).count(),
                "battles": await self.battle_log.filter(day=day).count(),
                "data": {"challenges": (total[0]["total"] if total else 0) or 0},
            },
        )


class StatisticsServiceRepository(RecordWriter):
    """Persistence access required by StatisticsService."""

    def __init__(self) -> None:
        self.battle_log: ModelRepository[BattleLog] = ModelRepository(BattleLog)
        self.daily_activity: ModelRepository[DailyActivity] = ModelRepository(DailyActivity)
        self.daily_summary: ModelRepository[DailySummary] = ModelRepository(DailySummary)
        self.drop_log: ModelRepository[DropLog] = ModelRepository(DropLog)
        self.economy_log: ModelRepository[EconomyLog] = ModelRepository(EconomyLog)
        self.player: ModelRepository[Player] = ModelRepository(Player)
        self.stats_event: ModelRepository[StatsEvent] = ModelRepository(StatsEvent)
        self.stats_outbox: ModelRepository[StatsOutbox] = ModelRepository(StatsOutbox)

    def filtered(self, model, f: StatsFilter, start, end):
        query = model.filter(day__gte=start, day__lte=end)
        for key in ("openid", "source", "currency", "dungeon_id", "monster_id", "item_name"):
            value = getattr(f, key)
            if value not in ("", None) and key in model.field_names:
                query = query.filter(**{key: value})
        return query

    async def query(self, kind: StatsKind, f: StatsFilter, start, end) -> dict:
        result = {"from": start, "to": end, "page": f.page, "size": f.size}
        if kind == "overview":
            activity = self.filtered(self.daily_activity, f, start, end)
            challenges = await activity.annotate(amount=Sum("challenges")).values("amount")
            first = await self.stats_event.all().order_by("at").first()
            daily = (
                await self.daily_summary.filter(day__gte=start, day__lte=end)
                .order_by("day")
                .values()
            )
            if f.openid:
                days = await activity.order_by("day").values("day", "checkin", "challenges")
                daily = [
                    dict(
                        day=r["day"],
                        active_players=1,
                        checkins=int(r["checkin"]),
                        battles=await self.battle_log.filter(day=r["day"], openid=f.openid).count(),
                        data={"challenges": r["challenges"]},
                    )
                    for r in days
                ]
            result.update(
                players=await self.player.all().count(),
                active_players=len(await activity.distinct().values_list("openid", flat=True)),
                checkins=await activity.filter(checkin=True).count(),
                challenges=(challenges[0]["amount"] if challenges else 0) or 0,
                battles=await self.filtered(self.battle_log, f, start, end).count(),
                economy=await economy_totals(self.filtered(self.economy_log, f, start, end)),
                pending=await self.stats_outbox.all().count(),
                recorded_since=first.at if first else None,
                daily=daily,
            )
            return result
        model = {
            "economy": self.economy_log,
            "battles": self.battle_log,
            "drops": self.drop_log,
            "effects": self.battle_log,
        }[kind]
        rows = self.filtered(model, f, start, end)
        result["total"] = await rows.count()
        if kind == "effects":
            counts = Counter()
            cursor = 0
            while batch := (
                await rows.filter(id__gt=cursor).order_by("id").limit(500).values("id", "effects")
            ):
                for row in batch:
                    counts.update({k: int(v) for (k, v) in row["effects"].items()})
                cursor = batch[-1]["id"]
            result["items"] = [
                {"effect": key, "triggers": value} for (key, value) in counts.most_common()
            ]
            return result
        result["items"] = (
            await rows.order_by("-at", "-id").offset((f.page - 1) * f.size).limit(f.size).values()
        )
        if kind == "economy":
            result["totals"] = await economy_totals(rows)
        elif kind == "battles":
            result["outcomes"] = (
                await rows.annotate(count=Count("id"))
                .group_by("outcome")
                .values("outcome", "count")
            )
            result["damage"] = await rows.annotate(
                player=Sum("player_damage"), foe=Sum("foe_damage"), rounds=Avg("rounds")
            ).values("player", "foe", "rounds")
        else:
            result["totals"] = (
                await rows.annotate(quantity_sum=Sum("quantity"))
                .group_by("status")
                .values("status", "quantity_sum")
            )
        return result

    def transaction(self):
        return in_transaction("stats")


async def economy_totals(query):
    totals = {}
    for label, sign in (("income", "gt"), ("expense", "lt")):
        rows = (
            await query.filter(**{f"delta__{sign}": 0})
            .annotate(amount=Sum("delta"))
            .group_by("currency")
            .values("currency", "amount")
        )
        for row in rows:
            entry = totals.setdefault(
                row["currency"], {"currency": row["currency"], "income": 0, "expense": 0}
            )
            entry[label] = abs(row["amount"] or 0)
    return [dict(row, net=row["income"] - row["expense"]) for (_, row) in sorted(totals.items())]
