"""规则数据补丁：线上规则需要整体调整、网站逐条修改又容易出现中间状态时，用维护命令一次性原子应用。

用法（后端停止时，在 servers 目录）：uv run app.py apply-rule-patch <补丁名>
补丁通过校验后直接写入当前规则，已经应用过的补丁会跳过。
"""

from __future__ import annotations

import copy
from collections.abc import Callable
from dataclasses import dataclass, replace

from avalon_contracts.rules.effect import EffectDef
from avalon_contracts.rules.item import SetTier
from avalon_engine.builtin import FORMULAS, SETTINGS
from avalon_engine.data import RuleData

# ---------------------------------------------------------------- 2026-12-07 群星之子按武器拆分、周期攻击改为替换普通攻击

_QUNXING_WEAPONS = (138, 181, 139, 182, 140, 183)


def _weapon_is(*ids: int) -> str:
    return " or ".join(f"weapon.id == {i}" for i in ids)


_QUNXING = {
    "qunxing_zhizi_2": {  # 星之子、千星狱火矛
        "id": "qunxing_zhizi_2",
        "name": "群星之子·2件（星之子）",
        "desc": "提升{reduce}%免伤。攻击后额外造成（{def_pct:coef}*防御）物理伤害。"
        "第{true_round:cn}回合开始时，造成（{true_hp_pct:coef}*生命）真实伤害。",
        "when": _weapon_is(138, 181),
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
    "qunxing_zhizi_2_yu": {  # 星之语、千星熔烬弓
        "id": "qunxing_zhizi_2_yu",
        "name": "群星之子·2件（星之语）",
        "desc": "提升{crit}%暴击率，攻击变成二连击，第一段攻击造成（{hit1_atk_pct:coef}*攻击+{hit1_agi_pct:coef}*敏捷）物理伤害，"
        "第二段攻击造成（{hit2_atk_pct:coef}*攻击+{hit2_agi_pct:coef}*敏捷）物理伤害。",
        "when": _weapon_is(139, 182),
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
    "qunxing_zhizi_2_yan": {  # 星之言、千星唤龙权（法力系数不同）
        "id": "qunxing_zhizi_2_yan",
        "name": "群星之子·2件（星之言）",
        "desc": "提升{dodge}%闪避率和{ignore_resist_pct}%无视法抗。攻击造成（{word_mp_pct:coef}*法力）法术伤害"
        "（千星唤龙权为（{dragon_mp_pct:coef}*法力））并施加1层星印，目标回合开始时，"
        "每层星印使目标伤害降低{star_reduce}%，上限{star_max}层",
        "when": _weapon_is(140, 183),
        "params": {
            "dodge": 10,
            "ignore_resist_pct": 17,
            "word_mp_pct": 125,
            "dragon_mp_pct": 115,
            "star_max": 3,
            "star_reduce": 5,
        },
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
                "do": [
                    {
                        "action": "replace_hit",
                        "hits": [
                            {
                                "kind": "magic",
                                "value": "self.panel.mp * (word_mp_pct if weapon.id == 140 else dragon_mp_pct) // 100",
                            }
                        ],
                    }
                ],
            },
            {
                "on": "compute_hit",
                "if": "hit.by.qunxing_zhizi_2_yan and not hit.dodged and hit.damage > 0",
                "cooldown": 0,
                "priority": 5,
                "do": [{"action": "stack", "name": "星印", "op": "set", "value": "min(star_max, foe.stacks.星印 + 1)"}],
            },
        ],
    },
    "qunxing_zhizi_2_any": {  # 没有穿上述武器时，身上的套装效果只显示这句说明
        "id": "qunxing_zhizi_2_any",
        "name": "群星之子·2件",
        "desc": "根据武器种类提供对应套装效果",
        "when": f"not ({_weapon_is(*_QUNXING_WEAPONS)})",
        "params": {},
        "static": [],
        "auras": [],
        "triggers": [],
    },
}
_RETIRED = {"qunxing_zhizi_2_long"}  # 早期拆分方案用过的效果，补丁会移除
# 周期攻击：原来在普通攻击上追加，改为这一回合用它替换普通攻击（效果代号 → 法力系数参数）
_CYCLE_REPLACE = {"suikong_4": "magic_mp_pct", "cangxing": "cycle_mp_pct"}


def _dump(effect: EffectDef) -> dict:
    return effect.model_dump(mode="json", by_alias=True, exclude_none=True)


def _weapon_sets(data: RuleData) -> tuple[RuleData, list[str], list[str]]:
    effects = {e.id: e for e in data.effects}
    if "qunxing_zhizi_2" not in effects or not any(s.name == "群星之子" for s in data.sets):
        raise ValueError("当前规则里没有群星之子套装或效果 qunxing_zhizi_2，补丁不适用")
    # 历史补丁使用发布时的固定编号，不能覆盖管理端已经迁移过的武器条件。
    weapons = {item.id: item.name for item in data.items if item.slot == "weapon"}
    expected = ("星之子", "千星狱火矛", "星之语", "千星熔烬弓", "星之言", "千星唤龙权")
    if any(weapons.get(i) != name for i, name in zip(_QUNXING_WEAPONS, expected, strict=True)):
        raise ValueError("群星之子武器编号或名称已变化，不能套用旧补丁，请在管理端核对效果条件")
    changed: dict[str, dict] = {}
    for effect_id, doc in _QUNXING.items():
        if effect_id not in effects or _dump(effects[effect_id]) != _dump(EffectDef.model_validate(doc)):
            changed[effect_id] = doc
    for effect_id, param in _CYCLE_REPLACE.items():
        if effect_id not in effects:
            raise ValueError(f"当前规则里没有效果 {effect_id}，补丁不适用")
        doc = copy.deepcopy(_dump(effects[effect_id]))
        first = doc["triggers"][0]
        if first["on"] == "attack" and first["do"][0]["action"] == "replace_hit":
            continue  # 已经改过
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
    tiers = [SetTier(pieces=2, effects=list(_QUNXING))]
    retired = _RETIRED & set(effects)
    set_changed = any(s.name == "群星之子" and s.tiers != tiers for s in data.sets)
    if not changed and not retired and not set_changed:
        return data, [], []
    new_effects = [
        EffectDef.model_validate(changed[e.id]) if e.id in changed else e
        for e in data.effects
        if e.id not in retired
    ]
    new_effects += [EffectDef.model_validate(doc) for key, doc in changed.items() if key not in effects]
    sets = [s.model_copy(update={"tiers": tiers}) if s.name == "群星之子" else s for s in data.sets]
    return (
        replace(data, effects=new_effects, sets=sets),
        ["effects", "sets"],
        sorted([*changed, *(f"移除 {r}" for r in retired)]),
    )


# ---------------------------------------------------------------- 2026-12-09 女妖悲鸣在爆发回合开始时就降低攻击力

_NVYAO_OLD_IF = "entry and round_no == burst_round + 1 and not foe.is_world_boss"
_NVYAO_NEW_IF = "entry and round_no == burst_round and not foe.is_world_boss"


def _nvyao_round(data: RuleData) -> tuple[RuleData, list[str], list[str]]:
    effect = next((e for e in data.effects if e.id == "nvyao_beiming"), None)
    if effect is None:
        raise ValueError("当前规则里没有效果 nvyao_beiming（女妖悲鸣），补丁不适用")
    doc = copy.deepcopy(_dump(effect))
    conds = [t.get("if") for t in doc["triggers"] if t["on"] == "round_start"]
    if _NVYAO_NEW_IF in conds:
        return data, [], []  # 已经改过
    if _NVYAO_OLD_IF not in conds:
        raise ValueError("女妖悲鸣“回合开始降低攻击力”的条件已被改过，补丁不适用，请在网站上手动调整")
    for trigger in doc["triggers"]:
        if trigger["on"] == "round_start" and trigger.get("if") == _NVYAO_OLD_IF:
            trigger["if"] = _NVYAO_NEW_IF
    new = EffectDef.model_validate(doc)
    effects = [new if e.id == effect.id else e for e in data.effects]
    return replace(data, effects=effects), ["effects"], [effect.id]


# ---------------------------------------------------------------- 2026-12-09 说明写“降低法抗”的效果改为真正降低目标法抗

_PEN = {"action": "modify_stat", "stat": "ignore_magic_resist", "op": "add",
        "value": "resist_down", "rounds": "rounds"}  # 旧写法：给自己加法术穿透


def _resist_down(target: str) -> dict:
    return {"action": "modify_stat", "target": target, "stat": "magic_resist", "op": "down",
            "value": "resist_down", "rounds": "rounds"}


def _shred_aura(stack: str) -> tuple[dict, dict]:
    """（旧写法 无视法抗，新写法 降低目标法抗百分比）"""
    value = f"foe.stacks.{stack} * shred_pct"
    return (
        {"target": "self", "stat": "ignore_resist_pct", "op": "add", "value": value},
        {"target": "foe", "stat": "magic_resist", "op": "down_pct_each", "value": value},
    )


# 效果 → （旧动作, 新动作列表）；终末时刻降低敌方，女妖悲鸣按说明降低双方
_RESIST_ACTIONS = {
    "zhongmo_shike_4": (_PEN, [_resist_down("foe")]),
    "nvyao_beiming": (_PEN, [_resist_down("foe"), _resist_down("self")]),
}
_RESIST_AURAS = {"yuansu_zhixin": _shred_aura("削抗"), "wanxiang_xingpan": _shred_aura("星盘削抗")}


def _magic_resist(data: RuleData) -> tuple[RuleData, list[str], list[str]]:
    effects = {e.id: e for e in data.effects}
    changed: dict[str, EffectDef] = {}
    for effect_id, (old, new) in _RESIST_ACTIONS.items():
        if effect_id not in effects:
            raise ValueError(f"当前规则里没有效果 {effect_id}，补丁不适用")
        doc = copy.deepcopy(_dump(effects[effect_id]))
        start = next((t for t in doc["triggers"] if t["on"] == "battle_start"), None)
        if start is None:
            raise ValueError(f"效果 {effect_id} 没有战斗开始时的触发，补丁不适用，请在网站上手动调整")
        if all(a in start["do"] for a in new):
            continue  # 已经改过
        if old not in start["do"]:
            raise ValueError(f"效果 {effect_id} 降低法抗的写法已被改过，补丁不适用，请在网站上手动调整")
        i = start["do"].index(old)
        start["do"][i:i + 1] = new
        changed[effect_id] = EffectDef.model_validate(doc)
    for effect_id, (old, new) in _RESIST_AURAS.items():
        if effect_id not in effects:
            raise ValueError(f"当前规则里没有效果 {effect_id}，补丁不适用")
        doc = copy.deepcopy(_dump(effects[effect_id]))
        if new in doc["auras"]:
            continue
        if old not in doc["auras"]:
            raise ValueError(f"效果 {effect_id} 降低法抗的写法已被改过，补丁不适用，请在网站上手动调整")
        doc["auras"][doc["auras"].index(old)] = new
        changed[effect_id] = EffectDef.model_validate(doc)
    if not changed:
        return data, [], []
    new_effects = [changed.get(e.id, e) for e in data.effects]
    return replace(data, effects=new_effects), ["effects"], sorted(changed)


# ---------------------------------------------------------------- 2026-12-10 世界BOSS：每 10 回合攻击 +100% 并降低治疗，共用血量与击杀奖励

_WB_OLD_EXPR = "atk * (100 + growth * (round_no - 1)) // 100"
_WB_NEW_KEYS = {"atk_growth_pct": 100, "growth_rounds": 10, "heal_down_pct": 2, "hp_rank_pct": 120, "kill_exp_pct": 5}


def _world_boss(data: RuleData) -> tuple[RuleData, list[str], list[str]]:
    builtin = next(f for f in FORMULAS if f.name == "world_boss_atk")
    setting_def = next(d for d in SETTINGS if d.key == "world_boss")
    formula = next((f for f in data.formulas if f.name == "world_boss_atk"), None)
    setting = next((x for x in data.settings if x.key == "world_boss"), None)
    if formula is None or setting is None or not isinstance(setting.value, dict):
        raise ValueError("当前规则里没有公式 world_boss_atk 或设定 world_boss，补丁不适用")
    changed: list[str] = []
    formulas = data.formulas
    if formula.expr != builtin.expr:
        if formula.expr != _WB_OLD_EXPR:
            raise ValueError("公式 world_boss_atk 已被改过，补丁不适用，请在网站上手动调整")
        new_formula = formula.model_copy(
            update={"expr": builtin.expr, "params": dict(builtin.params), "description": builtin.description}
        )
        formulas = [new_formula if f.name == formula.name else f for f in data.formulas]
        changed.append("公式 world_boss_atk")
    settings = data.settings
    if any(k not in setting.value for k in _WB_NEW_KEYS):
        # 已有的生命、基础攻击保留；每回合 +5% 改为每 10 回合 +100%
        value = {**setting.value, **_WB_NEW_KEYS}
        new_setting = setting.model_copy(update={"value": value, "description": setting_def.description})
        settings = [new_setting if x.key == setting.key else x for x in data.settings]
        changed.append("设定 world_boss")
    if not changed:
        return data, [], []
    categories = (["formulas"] if formulas is not data.formulas else []) + (
        ["settings"] if settings is not data.settings else []
    )
    return replace(data, formulas=formulas, settings=settings), categories, changed


def _world_boss_hp(data: RuleData) -> tuple[RuleData, list[str], list[str]]:
    setting = next((x for x in data.settings if x.key == "world_boss"), None)
    if setting is None or not isinstance(setting.value, dict):
        raise ValueError("当前规则里没有设定 world_boss，补丁不适用")
    if setting.value.get("hp") == 1_200_000:
        return data, [], []
    if setting.value.get("hp", 10**12) != 10**12:
        raise ValueError("设定 world_boss 的生命已被改过，补丁不适用，请在网站上手动调整")
    setting_def = next(d for d in SETTINGS if d.key == "world_boss")
    value = {**setting.value, "hp": 1_200_000}
    new_setting = setting.model_copy(update={"value": value, "description": setting_def.description})
    settings = [new_setting if x.key == setting.key else x for x in data.settings]
    return replace(data, settings=settings), ["settings"], ["设定 world_boss（初始生命 120 万）"]


def _tower_drop(data: RuleData) -> tuple[RuleData, list[str], list[str]]:
    setting = next((x for x in data.settings if x.key == "drop_keep"), None)
    target = {"normal": 50, "elite": 50, "boss": 50}
    if setting is None or setting.value == target:
        return data, [], []
    if setting.value != {"normal": 20, "elite": 30, "boss": 50}:
        raise ValueError("设定 drop_keep 已被改过，补丁不适用，请在网站上手动调整")
    setting_def = next((d for d in SETTINGS if d.key == "drop_keep"), None)
    update = {"value": target} | ({"description": setting_def.description} if setting_def else {})
    settings = [setting.model_copy(update=update) if x.key == "drop_keep" else x for x in data.settings]
    return replace(data, settings=settings), ["settings"], ["设定 drop_keep（爬塔掉率统一保留 50%）"]


@dataclass(frozen=True)
class RulePatch:
    title: str
    apply: Callable[[RuleData], tuple[RuleData, list[str], list[str]]]


PATCHES: dict[str, RulePatch] = {
    "2026-12-07-weapon-sets": RulePatch(
        "群星之子按星之子、星之语、星之言拆分为 3 个效果（千星系列武器对应同类），未穿这些武器时显示“根据武器种类提供对应套装效果”；"
        "碎空·4件、苍星的周期攻击改为替换普通攻击",
        _weapon_sets,
    ),
    "2026-12-09-nvyao-round": RulePatch(
        "女妖悲鸣的降低攻击力从爆发回合的下一回合开始，改为爆发回合（第四回合）开始时生效",
        _nvyao_round,
    ),
    "2026-12-09-magic-resist": RulePatch(
        "说明写“降低法抗”的效果改为真正降低目标法抗（原来是给自己加法术穿透或无视法抗）："
        "终末时刻·4件、女妖悲鸣（双方）、元素之心、万象星盘",
        _magic_resist,
    ),
    "2026-12-10-world-boss": RulePatch(
        "世界BOSS攻击改为每 10 回合增加 100% 基础攻击并降低对手 2% 治疗量（累计）；"
        "设定补上共用血量倍率（历史最高前十总伤害的 120%）和击杀奖励（当前等级经验的 5%）",
        _world_boss,
    ),
    "2026-12-15-world-boss-hp": RulePatch(
        "世界BOSS初始生命设为 120 万：每天生命取它与历史最高前十总伤害 120% 中较大的一个",
        _world_boss_hp,
    ),
    "2026-12-18-tower-drop": RulePatch(
        "爬塔掉率衰减统一为 -50%：普通、精英、首领的掉率都保留 50%，在最终掉率上独立相乘",
        _tower_drop,
    ),
}
