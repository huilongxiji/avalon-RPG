from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from avalon_server.domains.inventory.equipment import EquipmentPolicy
    from avalon_server.domains.players.context import GameContext
    from avalon_server.domains.players.state import PlayerState
from dataclasses import replace

from avalon_engine.battle import FighterSpec, build_player

from avalon_server.domains.common.constants import EQUIP_SLOTS
from avalon_server.domains.players.models import Worn
from avalon_server.domains.players.policies import _CHAR_STATS


class PlayerPanelService:
    """把角色与穿戴装备组装为战斗引擎的玩家快照。"""

    def __init__(
        self, *, context: GameContext, equipment: EquipmentPolicy, state: PlayerState
    ) -> None:
        self.context = context
        self.equipment = equipment
        self.state = state

    async def worn_items(self, openid: str) -> list[Worn]:
        eq = await self.state.equipped(openid)
        out: list[Worn] = []
        for slot in EQUIP_SLOTS:
            e = eq[slot]
            if e.item_id is not None and self.context.item(e.item_id) is not None:
                out.append(
                    Worn(slot, e.item_id, self.context.item_name(e.item_id), e.enhance, e.temper)
                )
        return out

    def item_bonuses(self, items: list[Worn]) -> tuple[int, int]:
        """身上全部装备的经验加成%、装备掉率%（各件累加，例如项链 + 宝石）。"""
        exp = drop = 0
        for w in items:
            stats = self.context.item(w.item_id).stats
            exp += int(stats.get("exp_pct", 0))
            drop += int(stats.get("drop_pct", 0))
        return (exp, drop)

    def set_counts(self, items: list[Worn]) -> dict[str, int]:
        counts: dict[str, int] = {}
        for w in items:
            for name in self.context.item(w.item_id).sets:
                counts[name] = counts.get(name, 0) + 1
        return counts

    async def battle_spec(
        self, openid: str, *, bless_level: int = 0, lifesteal_pct: int = 0, combo_chance: int = 0
    ) -> FighterSpec | None:
        """玩家打怪用的参战数据。bless_level：定制宝石祝福（等级差 -2）；后两个是副本符咒。"""
        player = await self.state.get_player(openid)
        if player is None:
            return None
        rules = self.context.rules()
        base: dict[str, float] = {k: getattr(player, k) for k in _CHAR_STATS}
        items = await self.worn_items(openid)
        (damage_type, weapon_id) = ("physical", "")
        own: list[str] = []
        for w in items:
            item = self.context.item(w.item_id)
            for key, value in self.equipment.item_stats_at(item, w.enhance, w.temper).items():
                base[key] = base.get(key, 0) + value
            own.extend(item.effects)
            if w.slot == "weapon":
                weapon_id = str(w.item_id)
                damage_type = item.damage_type or "physical"
        if bless_level:
            base["bless_level"] = base.get("bless_level", 0) + bless_level
        spec = build_player(
            rules,
            level=player.level,
            base=base,
            effects=[*own, *rules.set_effects(self.set_counts(items))],
            damage_type=damage_type,
            weapon_id=weapon_id,
        )
        if lifesteal_pct or combo_chance:
            spec = replace(spec, lifesteal_pct=lifesteal_pct, combo_chance=combo_chance)
        return spec

    def kill_mark_pct(self, spec: FighterSpec, foe_stacks: dict[str, int], won: bool) -> int:
        """沉沦：胜利时每层沉沦印记加若干 % 装备掉率、经验、代币（效果参数 kill_bonus）。"""
        if not won or not foe_stacks.get("沉沦印记"):
            return 0
        rules = self.context.rules()
        bonus = sum(
            (
                int(rules.effects[e].params.get("kill_bonus", 0))
                for (e, _) in spec.effects
                if e in rules.effects
            )
        )
        return foe_stacks["沉沦印记"] * bonus
