from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from avalon_server.domains.inventory.equipment import EquipmentPolicy
    from avalon_server.domains.inventory.items import InventoryService
    from avalon_server.domains.players.benefits import BenefitsService
    from avalon_server.domains.players.context import GameContext
    from avalon_server.domains.players.panel import PlayerPanelService
    from avalon_server.domains.players.service import PlayerService
    from avalon_server.domains.players.tuning import TuningPolicy
from dataclasses import asdict

from avalon_contracts.errors import GameError
from avalon_engine.battle import weapon_flags
from avalon_server.domains.players.policies import damage_label
from avalon_server.domains.rules.views import item_detail


class PlayerViews:
    def __init__(
        self,
        *,
        bag: InventoryService,
        context: GameContext,
        equipment: EquipmentPolicy,
        panel: PlayerPanelService,
        players: PlayerService,
        sponsor: BenefitsService,
        tuning: TuningPolicy,
    ) -> None:
        self.bag = bag
        self.context = context
        self.equipment = equipment
        self.panel = panel
        self.players = players
        self.sponsor = sponsor
        self.tuning = tuning

    async def owned_item(self, name: str, level: int, temper: int) -> dict:
        item = self.context.item_by_name(name)
        if item is None:
            raise GameError("no_item")
        gem = await self.sponsor.sponsor_gem(name) if item.slot == "gem" else None
        return {
            "item": item,
            "enhance": level,
            "temper": temper,
            "stats": self.equipment.item_stats_at(item, level, temper),
            "stat_meta": self.stat_meta(),
            "base_stats": self.equipment.item_stats_at(item, 0, temper),
            "next_stats": self.equipment.item_stats_at(item, level + 1, temper),
            "next_cost": self.equipment.enhance_step_cost(level),
            "total_cost": self.equipment.enhance_total_cost(level),
            "refund": self.equipment.enhance_refund(level),
            "temper_cap": self.tuning.value("temper_cap_pct"),
            "sponsor_features": self.sponsor.feature_descriptions(gem) if gem else [],
            "detail": item_detail(self.context.rules(), item.id),
        }

    def stat_meta(self) -> list[dict]:
        return [
            {"key": k, "name": s.name, "percent": s.percent}
            for (k, s) in self.context.rules().stats.items()
            if s.show
        ]

    def boss_rules(self) -> dict:
        return {
            "settle_hour": self.tuning.value("world_boss_settle_hour"),
            "reward_tiers": self.tuning.value("world_boss_reward_tiers"),
            "participation_coins": self.tuning.value("world_boss_participation_coins"),
            "kill_exp_pct": (self.context.rules().setting("world_boss", {}) or {}).get("kill_exp_pct", 5),
        }

    async def player_panel(self, openid: str) -> dict:
        base = await self.players.get_panel(openid)
        if base is None:
            raise GameError("no_user")
        spec = await self.panel.battle_spec(openid)
        counts = self.panel.set_counts(await self.panel.worn_items(openid))
        weapon = weapon_flags(spec.damage_type, spec.weapon_id)
        rules = self.context.rules()
        sets = [
            {
                "name": name,
                "count": count,
                "total": max(
                    (t.pieces for t in self.context.rules().sets[name].tiers), default=count
                ),
                "tiers": [
                    {
                        "pieces": t.pieces,
                        "active": count >= t.pieces,
                        "descriptions": [
                            rules.effects[e].desc
                            for e in rules.shown_effects(t.effects, weapon, count)
                        ],
                    }
                    for t in self.context.rules().sets[name].tiers
                ],
            }
            for (name, count) in counts.items()
            if name in self.context.rules().sets
        ]
        return {
            **asdict(base),
            "stats": dict(spec.panel),
            "stat_meta": self.stat_meta(),
            "damage_label": damage_label(spec),
            "base_stats": dict(spec.base),
            "stat_bonus": {k: v - spec.base.get(k, 0) for (k, v) in spec.panel.items()},
            "set_details": sets,
            "pity": await self.players.get_pity(openid),
            "sets": counts,
            "cards": await self.players.active_sponsor_cards(openid),
            "capacity": await self.players.max_item_kinds(openid),
        }

    async def inventory(self, openid: str) -> dict:
        if not await self.players.user_exists(openid):
            raise GameError("no_user")
        return {
            "capacity": await self.players.max_item_kinds(openid),
            "items": [
                {
                    "index": n,
                    "name": name,
                    "quantity": qty,
                    "enhance": level,
                    "temper": temper,
                    "slot": self.context.item_slot(name),
                    "item_id": self.context.item_by_name(name).id,
                }
                for (n, (name, qty, level, temper)) in enumerate(
                    await self.bag.list_inventory(openid), 1
                )
            ],
        }
