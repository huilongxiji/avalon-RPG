"""在同一个规则事务内检查及迁移装备编号。"""

import ast
from typing import Any

from avalon_contracts.errors import GameError
from avalon_contracts.rules.effect import EffectDef
from avalon_engine.expr import compile_expr
from avalon_server.infrastructure.models.game import (
    Equipped,
    InventoryItem,
    MarketListing,
    SponsorGem,
)

# 已完成的交易、审计和模拟报告是当时的快照，只迁移仍参与游戏的引用。
LIVE_ITEM_REFERENCES = (InventoryItem, Equipped, MarketListing, SponsorGem)


async def ensure_unowned(ids: set[int]) -> None:
    """遇到规则缺失但玩家仍有存档的编号时，禁止将旧资产暗中改成新装备。"""
    if not ids:
        return
    for model in LIVE_ITEM_REFERENCES:
        used = await model.filter(item_id__in=list(ids)).first().values_list("item_id", flat=True)
        if used is not None:
            raise GameError("rules_conflict", f"装备编号 {used} 仍被玩家资产或市场记录占用")


async def move_item_references(old: int, new: int) -> None:
    for model in LIVE_ITEM_REFERENCES:
        await model.filter(item_id=old).update(item_id=new)


def _weapon_id(node: ast.AST) -> bool:
    return (
        isinstance(node, ast.Attribute)
        and node.attr == "id"
        and isinstance(node.value, ast.Name)
        and node.value.id == "weapon"
    )


def _unchanged(expr: ast.Compare, params: dict[str, float], old: int, new: int) -> bool:
    """对参数、范围及链式比较，只有能证明改号不影响结果时才保留原式。"""
    try:
        check = compile_expr(ast.unparse(expr), allowed_names={"weapon", *params})
        if any(path[0] == "weapon" and path != ("weapon", "id") for path in check.paths):
            return False
        return check({**params, "weapon": {"id": old}}) == check({**params, "weapon": {"id": new}})
    except (ArithmeticError, TypeError, ValueError):
        return False


def _rewrite(value: Any, old: int, new: int, effect: EffectDef) -> Any:
    """只重写 weapon.id 的独立等值判断，避免误改同值的技能数值或共用参数。"""
    if isinstance(value, dict):
        return {k: _rewrite(v, old, new, effect) if k != "label" else v for k, v in value.items()}
    if isinstance(value, list):
        return [_rewrite(v, old, new, effect) for v in value]
    if not isinstance(value, str) or "weapon" not in value:
        return value
    try:
        tree = ast.parse(value.strip(), mode="eval")
    except SyntaxError:
        # 动作参数也可以是普通文本。真正的表达式会在提交时由引擎校验。
        return value
    unchecked = {node for node in ast.walk(tree) if _weapon_id(node)}
    changed = False
    for expr in ast.walk(tree):
        if not isinstance(expr, ast.Compare):
            continue
        direct = unchecked.intersection([expr.left, *expr.comparators])
        if not direct:
            continue
        if len(expr.ops) == 1 and isinstance(expr.ops[0], (ast.Eq, ast.NotEq)):
            literal = expr.comparators[0] if _weapon_id(expr.left) else expr.left
            while isinstance(literal, ast.UnaryOp) and isinstance(literal.op, ast.UAdd):
                literal = literal.operand
            if isinstance(literal, ast.Constant) and type(literal.value) in (int, float):
                if literal.value == old:
                    literal.value = new
                    changed = True
                unchecked.difference_update(direct)
                continue
        if _unchanged(expr, effect.params, old, new):
            unchecked.difference_update(direct)
    if unchecked:
        raise GameError(
            "rules_invalid",
            f"效果「{effect.name}」含无法安全迁移的武器编号，请先调整表达式：{value}",
            effect_id=effect.id,
        )
    return ast.unparse(tree) if changed else value


def move_weapon_effects(effects: list[EffectDef], old: int, new: int) -> list[EffectDef]:
    updated = []
    for effect in effects:
        raw = effect.model_dump(mode="json", by_alias=True, exclude_none=True)
        fields = {
            k: _rewrite(raw[k], old, new, effect)
            for k in ("when", "static", "auras", "triggers")
            if k in raw
        }
        if any(raw[k] != v for k, v in fields.items()):
            effect = EffectDef.model_validate({**raw, **fields})
        updated.append(effect)
    return updated
