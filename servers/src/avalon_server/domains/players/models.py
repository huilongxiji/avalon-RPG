from __future__ import annotations

from dataclasses import dataclass

from avalon_engine.ruleset import RuleSet


class RuleIndex:
    def __init__(self, rules: RuleSet) -> None:
        self.items_by_name = {i.name: i for i in rules.items.values()}
        self.props_by_name = {p.name: p for p in rules.props.values()}
        self.dungeons_by_name = {d.name: d for d in rules.dungeons.values()}


@dataclass(frozen=True)
class Worn:
    slot: str
    item_id: int
    name: str
    enhance: int
    temper: int


@dataclass(frozen=True)
class StaminaGrant:
    ok: bool
    error: str | None = None
    current: int = 0
    gained: int = 0
    stamina_cap: int = 0


@dataclass(frozen=True)
class CardBonus:
    stamina: int = 0
    pity: int = 0
    tower_free: int = 0
    lines: tuple[str, ...] = ()
    stamina_total: int | None = None
    pity_total: int | None = None
