from __future__ import annotations

import random
from dataclasses import replace
from datetime import date

from avalon_contracts.rules.item import DAMAGE_LABELS, ItemDef
from avalon_engine.battle import FighterSpec
from avalon_engine.data import RuleData

Ok = tuple[bool, str | None, int]
_CARD_KIND_BONUS = {
    "week": "week_card_extra_kinds",
    "month": "month_card_extra_kinds",
    "year": "year_card_extra_kinds",
}
FEATURE_KEY = {
    "保底": "pity",
    "减少副本体力消耗": "stamina",
    "体力": "stamina",
    "必遇": "boss",
    "掉率": "drop_pct",
    "装备掉率": "drop_pct",
    "祝福": "bless",
    "金币": "coin_pct",
    "副本金币": "coin_pct",
    "经验": "exp_pct",
    "副本经验": "exp_pct",
    "连战": "chain",
    "探寻": "explore",
}
FEATURE_LABEL = {
    "pity": "保底值",
    "stamina": "体力",
    "boss": "必遇",
    "drop_pct": "掉率",
    "bless": "祝福",
    "chain": "连战",
    "explore": "探寻",
    "coin_pct": "金币",
    "exp_pct": "经验",
}
CARD_LABEL = {"week": "周卡", "month": "月卡", "year": "年卡"}
_CHAR_STATS = ("hp", "atk", "defense", "agi", "mp", "penetration")


def checkin_pity(level: int, rng: random.Random) -> int:
    center = int(level) // 2
    return max(0, rng.randint(center - 3, center + 3))


def _missed_days(last: date | None, today: date) -> int:
    return 0 if last is None else max(0, (today - last).days - 1)


def _apply_gap(
    streak: int, owed: int, saved: int, broke: int, extra: int
) -> tuple[int, int, int, int]:
    if extra <= 0:
        return (streak, owed, saved, broke)
    if owed == 0:
        (saved, owed, broke) = (streak, extra, extra)
    else:
        owed += extra
        broke += extra
    return (1, owed, saved, broke)


def _bad_amount(amount: object) -> bool:
    return not isinstance(amount, int) or isinstance(amount, bool) or amount <= 0


def parse_gem_args(tokens: list[str]) -> tuple[str, dict[str, bool]] | str:
    """从末尾往回读功能，剩下的就是宝石名。返回 (名字, 功能) 或错误说明。"""
    tokens = list(tokens)
    picked: list[str] = []
    while tokens and tokens[-1] in FEATURE_KEY:
        key = FEATURE_KEY[tokens.pop()]
        if key in picked:
            return f"功能重复：{FEATURE_LABEL[key]}"
        picked.append(key)
    name = " ".join(tokens).strip()
    if not name or not picked or name == "无":
        return "用法: 定制宝石 <@/openid> <宝石名> <功能> [功能] ...（功能不填数量）"
    return (name, {key: key in picked for key in FEATURE_LABEL})


def _with_item(name: str, item_id: int):

    def mutate(data: RuleData) -> RuleData:
        item = ItemDef(id=item_id, name=name, slot="gem", price=0, sponsor=True)
        return replace(data, items=[*data.items, item])

    return mutate


def _without_item(name: str):

    def mutate(data: RuleData) -> RuleData:
        return replace(data, items=[i for i in data.items if i.name != name])

    return mutate


def damage_label(spec: FighterSpec) -> str:
    return DAMAGE_LABELS.get(spec.damage_type, "物理")
