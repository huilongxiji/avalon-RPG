from __future__ import annotations

import math
from collections.abc import Callable
from typing import Any

from avalon_contracts.api.game_results import DungeonRewardResult
from avalon_contracts.rules.monster import DungeonDef, Encounter, MonsterDef


def received_loot(loot: list[str], grant: DungeonRewardResult | None) -> list[str]:
    """真正放进背包（或自动卖掉）的掉落：算保底扣减用。"""
    if grant is None:
        return []
    pending = [item.name for item in grant.items if item.ok]
    kept: list[str] = []
    for name in loot:
        if name in pending:
            pending.remove(name)
            kept.append(name)
    return kept


def _gem_pct(gem: Any, key: str) -> int:
    return int(getattr(gem, key, 0) or 0) if gem is not None else 0


def bless_active(gem: Any, level: int, monster_level: int) -> bool:
    return gem is not None and bool(gem.bless) and (level < monster_level)


def _round_half_up(value: float) -> int:
    return int(math.floor(value + 0.5))


def bosses_from(
    dungeons: list[DungeonDef],
    monsters: dict[str, MonsterDef],
    box_equipment: Callable[[str], bool],
) -> list[tuple[str, tuple[str, ...]]]:
    """首领自选礼盒内容：先按怪物信息归属，没有首领归属的掉落按掉落表兜底（迁移工具导入道具时也用它）。"""
    owned: set[str] = set()
    bosses: list[tuple[int, MonsterDef]] = []
    for d in sorted(dungeons, key=lambda x: x.id):
        for entry in d.encounters:
            m = monsters.get(entry.monster_id)
            if m is None or m.kind != "boss":
                continue
            owned.update(m.info_rewards)
            bosses.append((d.id, m))
    rows: list[tuple[int, str, tuple[str, ...]]] = []
    for dungeon_id, m in bosses:
        names: list[str] = []
        seen: set[str] = set()
        for name in m.info_rewards:
            if name in seen or not box_equipment(name):
                continue
            seen.add(name)
            names.append(name)
        for reward in m.rewards:
            if reward.name in owned or reward.name in seen or (not box_equipment(reward.name)):
                continue
            seen.add(reward.name)
            names.append(reward.name)
        rows.append((dungeon_id, m.name, tuple(names)))
    rows.sort(key=lambda row: (row[0], row[1]))
    return [(name, equips) for (_, name, equips) in rows]


def bless_exp_pct(highest_dungeon: int, level: int, monster_level: int) -> int:
    """定制宝石祝福的经验加成：(5 + 4×最高本 − 0.8×等级)% 向下取整，最低 0；平级或高于目标时减半；
    等级 ≥ 最高本×5−5 时打低等级怪没有加成。"""
    if level >= highest_dungeon * 5 - 5 and level > monster_level:
        return 0
    full = 5 + 4 * highest_dungeon - (8 * level + 9) // 10
    if full <= 0:
        return 0
    return full // 2 if level >= monster_level else full


def _distribute_weights(total: int, entries: list[Encounter]) -> list[int]:
    weights = [e.weight for e in entries]
    share = sum(weights)
    if share <= 0:
        (base, rem) = divmod(total, len(entries))
        return [base + (1 if i < rem else 0) for i in range(len(entries))]
    exact = [total * w / share for w in weights]
    floors = [int(v) for v in exact]
    leftover = total - sum(floors)
    order = sorted(range(len(entries)), key=lambda i: exact[i] - floors[i], reverse=True)
    for i in order[:leftover]:
        floors[i] += 1
    return floors


def _kept_roll(chance: float, keep: int) -> int:
    return round(chance * 100) * keep // 100


def compound_bonus(a: int, b: int) -> int:
    return a + b + a * b // 100


def apply_percent(base: int, percent: int, *, min_value: int = 0) -> int:
    return max(min_value, base * (100 + percent) // 100)
