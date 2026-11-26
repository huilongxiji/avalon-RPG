"""Pure differences between immutable rule versions."""

from __future__ import annotations

from dataclasses import fields
from typing import Any

from avalon_contracts.rules.version import DiffEntry
from avalon_engine.data import RuleData
from avalon_engine.ruleset import RuleSet


def _dump(obj):
    return (
        obj.model_dump(mode="json", by_alias=True, exclude_none=True) if obj is not None else None
    )


CATEGORY_LABELS = {
    "stats": "属性",
    "stacks": "层数",
    "formulas": "公式",
    "effects": "效果",
    "sets": "套装",
    "items": "装备",
    "monsters": "怪物",
    "dungeons": "副本",
    "props": "道具",
    "recipes": "合成配方",
    "prop_recipes": "道具配方",
    "settings": "设定",
}

_KEY_FIELD = {
    "stats": "key",
    "stacks": "key",
    "formulas": "name",
    "sets": "name",
    "settings": "key",
}

FIELD_LABELS = {
    "name": "名称",
    "title": "中文名称",
    "slot": "部位",
    "price": "价格",
    "stats": "属性",
    "damage_type": "伤害类型",
    "sets": "套装",
    "effects": "效果",
    "sponsor": "赞助宝石",
    "expr": "原式",
    "params": "变量",
    "description": "说明",
    "tiers": "档位",
    "value": "数值",
}


def _key(category: str, obj: Any) -> str:
    return str(getattr(obj, _KEY_FIELD.get(category, "id")))


def _show(value: Any) -> str:
    if value is None or value == "":
        return "无"
    if isinstance(value, bool):
        return "是" if value else "否"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def _details(category: str, old: dict, new: dict, rules: RuleSet | None) -> list[str]:
    out: list[str] = []
    for field in sorted(set(old) | set(new), key=lambda f: (f not in FIELD_LABELS, f)):
        (a, b) = (old.get(field), new.get(field))
        if a == b:
            continue
        label = FIELD_LABELS.get(field, field)
        if isinstance(a, dict) or isinstance(b, dict):
            (a, b) = (a or {}, b or {})
            for k in sorted(set(a) | set(b)):
                if a.get(k) != b.get(k):
                    name = (
                        rules.stats[k].name
                        if category == "items" and rules and (k in rules.stats)
                        else k
                    )
                    out.append(f"{label} · {name}：{_show(a.get(k))} → {_show(b.get(k))}")
        elif (
            isinstance(a, (str, int, float, bool))
            or isinstance(b, (str, int, float, bool))
            or a is None
            or (b is None)
        ):
            out.append(f"{label}：{_show(a)} → {_show(b)}")
        else:
            out.append(f"{label}有改动")
    return out


def diff(old: RuleData | None, new: RuleData, rules: RuleSet | None = None) -> list[DiffEntry]:
    entries: list[DiffEntry] = []
    for f in fields(RuleData):
        before = {_key(f.name, x): x for x in (getattr(old, f.name) if old else [])}
        after = {_key(f.name, x): x for x in getattr(new, f.name)}
        label = CATEGORY_LABELS.get(f.name, f.name)

        def name_of(obj: Any, category: str = f.name) -> str:
            return getattr(obj, "title", "") or getattr(obj, "name", "") or _key(category, obj)

        for key, obj in after.items():
            if key not in before:
                entries.append(
                    DiffEntry(
                        category=f.name,
                        category_label=label,
                        key=key,
                        name=name_of(obj),
                        change="added",
                    )
                )
            elif _dump(obj) != _dump(before[key]):
                entries.append(
                    DiffEntry(
                        category=f.name,
                        category_label=label,
                        key=key,
                        name=name_of(obj),
                        change="changed",
                        details=_details(f.name, _dump(before[key]), _dump(obj), rules),
                    )
                )
        for key, obj in before.items():
            if key not in after:
                entries.append(
                    DiffEntry(
                        category=f.name,
                        category_label=label,
                        key=key,
                        name=name_of(obj),
                        change="removed",
                    )
                )
    return entries
