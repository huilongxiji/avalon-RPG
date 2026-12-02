"""Serializable rule definitions shared by online and desktop engines."""

from __future__ import annotations

from dataclasses import dataclass, field, fields

from avalon_contracts.rules.effect import EffectDef
from avalon_contracts.rules.formula import FormulaDef
from avalon_contracts.rules.item import ItemDef, SetDef
from avalon_contracts.rules.monster import DungeonDef, MonsterDef
from avalon_contracts.rules.prop import PropDef, RecipeDef
from avalon_contracts.rules.setting import SettingDef
from avalon_contracts.rules.stack import StackDef
from avalon_contracts.rules.stat import StatDef

from .ruleset import RuleSet, build_ruleset


@dataclass
class RuleData:
    """一个版本的全部规则数据（和数据库里的内容一一对应）。"""

    stats: list[StatDef] = field(default_factory=list)
    stacks: list[StackDef] = field(default_factory=list)
    formulas: list[FormulaDef] = field(default_factory=list)
    effects: list[EffectDef] = field(default_factory=list)
    sets: list[SetDef] = field(default_factory=list)
    items: list[ItemDef] = field(default_factory=list)
    monsters: list[MonsterDef] = field(default_factory=list)
    dungeons: list[DungeonDef] = field(default_factory=list)
    props: list[PropDef] = field(default_factory=list)
    recipes: list[RecipeDef] = field(default_factory=list)
    prop_recipes: list[RecipeDef] = field(default_factory=list)
    settings: list[SettingDef] = field(default_factory=list)

    def compile(self, version_id: int | None = None) -> RuleSet:
        return build_ruleset(
            **{f.name: getattr(self, f.name) for f in fields(self)}, version_id=version_id
        )

    def counts(self) -> dict[str, int]:
        return {f.name: len(getattr(self, f.name)) for f in fields(self)}
