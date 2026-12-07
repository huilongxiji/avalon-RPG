"""规则数据补丁：线上规则需要整体调整、网站逐条修改又容易出现中间状态时，用维护命令一次性原子应用。

用法（后端停止时，在 servers 目录）：uv run app.py apply-rule-patch <补丁名>
应用前自动归档当前规则作为备份快照，可在网站“版本”里回滚；已经应用过的补丁会跳过。
"""

from __future__ import annotations

import copy
from collections.abc import Callable
from dataclasses import dataclass, replace

from avalon_contracts.rules.effect import EffectDef
from avalon_contracts.rules.item import SetTier
from avalon_engine.data import RuleData

# ---------------------------------------------------------------- 2026-12-07 按武器拆分群星之子、周期攻击改为替换普通攻击

_STAR_DESC = (
    "提升{dodge}%闪避率和{ignore_resist_pct}%无视法抗。攻击造成（{mp_pct:coef}*法力）法术伤害并施加1层星印，"
    "目标回合开始时，每层星印使目标伤害降低{star_reduce}%，上限{star_max}层"
)


def _star(effect_id: str, label: str, weapon_id: int, mp_pct: int) -> dict:
    return {
        "id": effect_id,
        "name": f"群星之子·2件（{label}）",
        "desc": _STAR_DESC,
        "when": f"weapon.id == {weapon_id}",
        "params": {"dodge": 10, "ignore_resist_pct": 17, "mp_pct": mp_pct, "star_max": 3, "star_reduce": 5},
        "static": [
            {"stat": "dodge", "op": "add", "value": "dodge"},
            {"stat": "ignore_resist_pct", "op": "max", "value": "ignore_resist_pct"},
        ],
        "auras": [
            {
                "target": "foe",
                "stat": "atk",
                "op": "down_pct_each",
                "value": "min(100, foe.stacks.星印 * star_reduce) if not foe.is_world_boss else 0",
            }
        ],
        "triggers": [
            {
                "on": "attack",
                "cooldown": 0,
                "priority": 55,
                "do": [{"action": "replace_hit", "hits": [{"kind": "magic", "value": "self.panel.mp * mp_pct // 100"}]}],
            },
            {
                "on": "compute_hit",
                "if": f"hit.by.{effect_id} and not hit.dodged and hit.damage > 0",
                "cooldown": 0,
                "priority": 5,
                "do": [{"action": "stack", "name": "星印", "op": "set", "value": "min(star_max, foe.stacks.星印 + 1)"}],
            },
        ],
    }


_QUNXING = {
    "qunxing_zhizi_2": {
        "id": "qunxing_zhizi_2",
        "name": "群星之子·2件（星之子）",
        "desc": "提升{reduce}%免伤。攻击后额外造成（{def_pct:coef}*防御）物理伤害。"
        "第{true_round:cn}回合开始时，造成（{true_hp_pct:coef}*生命）真实伤害。",
        "when": "weapon.id == 138 or weapon.id == 181",
        "params": {"reduce": 10, "def_pct": 40, "true_round": 7, "true_hp_pct": 20},
        "static": [{"stat": "dmg_reduce", "op": "add", "value": "reduce"}],
        "auras": [],
        "triggers": [
            {
                "on": "compute_hit",
                "if": "not hit.dodged",
                "cooldown": 0,
                "priority": 100,
                "do": [{"action": "set_hit", "part": "physical", "value": "self.panel.defense * def_pct // 100"}],
            },
            {
                "on": "round_start",
                "if": "round_no == true_round",
                "cooldown": 0,
                "priority": 70,
                "do": [{"action": "damage", "kind": "true", "label": "群星之子", "value": "self.panel.hp * true_hp_pct // 100"}],
            },
        ],
    },
    "qunxing_zhizi_2_yu": {
        "id": "qunxing_zhizi_2_yu",
        "name": "群星之子·2件（星之语）",
        "desc": "提升{crit}%暴击率，攻击变成二连击，第一段攻击造成（{hit1_atk_pct:coef}*攻击+{hit1_agi_pct:coef}*敏捷）物理伤害，"
        "第二段攻击造成（{hit2_atk_pct:coef}*攻击+{hit2_agi_pct:coef}*敏捷）物理伤害。",
        "when": "weapon.id == 139 or weapon.id == 182",
        "params": {"crit": 10, "hit1_atk_pct": 50, "hit1_agi_pct": 20, "hit2_atk_pct": 10, "hit2_agi_pct": 80},
        "static": [{"stat": "crit", "op": "add", "value": "crit"}],
        "auras": [],
        "triggers": [
            {
                "on": "attack",
                "cooldown": 0,
                "priority": 50,
                "do": [
                    {
                        "action": "replace_hit",
                        "hits": [
                            {"kind": "physical", "value": "(self.panel.atk * hit1_atk_pct + self.panel.agi * hit1_agi_pct) // 100"},
                            {"kind": "physical", "value": "(self.panel.atk * hit2_atk_pct + self.panel.agi * hit2_agi_pct) // 100"},
                        ],
                    }
                ],
            }
        ],
    },
    "qunxing_zhizi_2_yan": _star("qunxing_zhizi_2_yan", "星之言", 140, 125),
    "qunxing_zhizi_2_long": _star("qunxing_zhizi_2_long", "千星唤龙权", 183, 115),
}
# 周期攻击：原来在普通攻击上追加，改为这一回合用它替换普通攻击（效果代号 → 法力系数参数）
_CYCLE_REPLACE = {"suikong_4": "magic_mp_pct", "cangxing": "cycle_mp_pct"}


def _weapon_sets(data: RuleData) -> tuple[RuleData, list[str], list[str]]:
    effects = {e.id: e for e in data.effects}
    if "qunxing_zhizi_2_yu" in effects:
        return data, [], []
    if "qunxing_zhizi_2" not in effects or not any(s.name == "群星之子" for s in data.sets):
        raise ValueError("当前规则里没有群星之子套装或效果 qunxing_zhizi_2，补丁不适用")
    changed: dict[str, dict] = dict(_QUNXING)
    for effect_id, param in _CYCLE_REPLACE.items():
        if effect_id not in effects:
            raise ValueError(f"当前规则里没有效果 {effect_id}，补丁不适用")
        doc = copy.deepcopy(effects[effect_id].model_dump(mode="json", by_alias=True, exclude_none=True))
        first = doc["triggers"][0]
        if first["on"] != "compute_hit" or first["do"][0]["action"] != "set_hit":
            raise ValueError(f"效果 {effect_id} 的第一段触发已被改过，补丁不适用，请在网站上手动调整")
        doc["triggers"][0] = {
            "on": "attack",
            "if": "round_no % cycle_rounds == 0",
            "cooldown": 0,
            "priority": 40,
            "do": [{"action": "replace_hit", "hits": [{"kind": "magic", "value": f"self.panel.mp * {param} // 100"}]}],
        }
        changed[effect_id] = doc
    new_effects = [EffectDef.model_validate(changed[e.id]) if e.id in changed else e for e in data.effects]
    new_effects += [EffectDef.model_validate(doc) for key, doc in changed.items() if key not in effects]
    sets = [
        s.model_copy(update={"tiers": [SetTier(pieces=2, effects=list(_QUNXING))]}) if s.name == "群星之子" else s
        for s in data.sets
    ]
    return replace(data, effects=new_effects, sets=sets), ["effects", "sets"], sorted(changed)


@dataclass(frozen=True)
class RulePatch:
    title: str
    apply: Callable[[RuleData], tuple[RuleData, list[str], list[str]]]


PATCHES: dict[str, RulePatch] = {
    "2026-12-07-weapon-sets": RulePatch(
        "群星之子按武器拆分为 4 个效果（只显示和启用当前武器对应的效果）；碎空·4件、苍星的周期攻击改为替换普通攻击",
        _weapon_sets,
    ),
}
