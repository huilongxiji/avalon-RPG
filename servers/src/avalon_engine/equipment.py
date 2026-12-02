"""Shared equipment arithmetic; explicit immutable rules, no runtime or database."""

import math

from avalon_contracts.errors import GameError
from avalon_contracts.rules.item import ItemDef

from .expr import ExprRuntimeError, compile_expr
from .game_defaults import DEFAULTS, FORMULAS
from .ruleset import RuleSet

ENHANCEABLE_SLOTS = ("weapon", "armor", "bracelet", "necklace")
BASIC_STAT_KEYS = ("hp", "atk", "defense", "agi", "mp")


def item_stats_at(item: ItemDef, level: int, temper: int, rules: RuleSet) -> dict[str, int]:
    if level < 0:
        raise ValueError("强化等级不能为负")
    try:
        if "enhance_stat_mult" in rules.formulas:
            multiplier = float(rules.formulas["enhance_stat_mult"](level=level))
        else:
            definition = next(f for f in FORMULAS if f.name == "enhance_stat_mult")
            multiplier = float(
                compile_expr(definition.expr, frozenset(definition.params)).number({"level": level})
            )
    except (ExprRuntimeError, ArithmeticError) as exc:
        raise GameError(
            "rules_invalid", "游戏公式计算失败，请联系管理员检查规则", formula="enhance_stat_mult"
        ) from exc
    if multiplier < 0:
        raise GameError("rules_invalid", "游戏公式不能返回负数", formula="enhance_stat_mult")
    cap = rules.setting("temper_cap_pct", DEFAULTS["temper_cap_pct"])
    result = {}
    for key, raw in item.stats.items():
        value = int(raw)
        if key in BASIC_STAT_KEYS:
            value = (value * (100 + min(cap, max(0, temper))) / 100 if temper > 0 else float(value)) * multiplier
            if level > 0:
                value = (
                    math.ceil(value - 1e-9)
                    if value > 0
                    else math.floor(value + 1e-9)
                    if value < 0
                    else 0
                )
        result[key] = int(value)
    return result
