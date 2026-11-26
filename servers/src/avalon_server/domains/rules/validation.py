"""Pure compilation and bounded deterministic battle checks before publication."""

from __future__ import annotations

from typing import Any

from avalon_contracts.errors import GameError
from avalon_contracts.rules.item import ItemDef
from avalon_contracts.rules.monster import MonsterDef
from avalon_engine.battle import build_monster, build_player, fight
from avalon_engine.data import RuleData
from avalon_engine.ruleset import RuleError, RuleSet

_BASE = {"hp": 3000, "atk": 300, "defense": 80, "agi": 60, "mp": 300}

_DUMMY = MonsterDef(
    id="__selftest__",
    name="自检木桩",
    kind="boss",
    level=60,
    stats={"hp": 20000, "atk": 400, "defense": 150, "magic_resist": 80, "agi": 40},
)

MAX_PROBLEMS = 30


def compile_rules(data: RuleData, version_id: int | None) -> RuleSet:
    try:
        return data.compile(version_id)
    except RuleError as exc:
        raise GameError(
            "rules_invalid", "改动没有保存：" + exc.problems[0], problems=exc.problems
        ) from exc


def self_test(rules: RuleSet) -> tuple[list[str], int]:
    """套装、装备、尚未关联的效果及全部怪物，固定种子试战，捕获运行错误。"""
    monsters: list[MonsterDef] = []
    for kind in ("normal", "boss"):
        pool = sorted(
            (m for m in rules.monsters.values() if m.kind == kind), key=lambda m: (m.level, m.id)
        )
        if pool:
            monsters.append(pool[len(pool) // 2])
            if kind == "boss" and pool[-1] is not monsters[-1]:
                monsters.append(pool[-1])
    monsters = monsters or [_DUMMY]
    cases: list[tuple[str, list[ItemDef], list[Any]]] = []
    for name, spec in rules.sets.items():
        members = [i for i in rules.items.values() if name in i.sets][:6]
        own = [e for i in members for e in i.effects]
        for tier in spec.tiers:
            cases.append(
                (
                    f"套装「{name}」{tier.pieces} 件",
                    members,
                    rules.set_effects({name: tier.pieces}) + own,
                )
            )
    for item in rules.items.values():
        if item.effects:
            cases.append((f"装备「{item.name}」", [item], list(item.effects)))
    covered = {e for (_, _, effects) in cases for e in effects}
    for effect in rules.effects.values():
        if effect.id not in covered:
            cases.append((f"效果「{effect.name}」", [], [effect.id]))
    problems: list[str] = []
    battles = 0
    for label, members, effects in cases:
        weapon = next((i for i in members if i.slot == "weapon"), None)
        base = dict(_BASE)
        for member in members:
            for k, v in member.stats.items():
                base[k] = base.get(k, 0) + v
        for monster in monsters:
            battles += 1
            try:
                player = build_player(
                    rules,
                    level=60,
                    base=base,
                    effects=effects,
                    damage_type=(weapon.damage_type if weapon else None) or "physical",
                    weapon_id=str(weapon.id) if weapon else "",
                )
                fight(rules, player, build_monster(rules, monster), seed=battles)
            except Exception as exc:
                problems.append(f"{label}打「{monster.name}」时出错：{exc}")
                break
        if len(problems) >= MAX_PROBLEMS:
            problems.append(f"问题太多，只列出前 {MAX_PROBLEMS} 个")
            break
    if len(problems) < MAX_PROBLEMS:
        for monster in rules.monsters.values():
            battles += 1
            try:
                fight(
                    rules,
                    build_player(rules, level=60, base=dict(_BASE)),
                    build_monster(rules, monster),
                    seed=battles,
                )
            except Exception as exc:
                problems.append(f"怪物「{monster.name}」试战出错：{exc}")
            if len(problems) >= MAX_PROBLEMS:
                break
    return (problems, battles)
