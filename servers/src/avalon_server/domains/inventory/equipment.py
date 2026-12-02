from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from avalon_server.domains.players.context import GameContext
    from avalon_server.domains.players.tuning import TuningPolicy
import math
from collections.abc import Callable

from avalon_contracts.rules.item import ItemDef
from avalon_engine.equipment import item_stats_at as engine_item_stats_at
from avalon_server.domains.common.constants import BASIC_STAT_KEYS


class EquipmentPolicy:
    """按固定规则快照计算强化、淬炼、装备数值和费用。"""

    def __init__(self, *, context: GameContext, tuning: TuningPolicy) -> None:
        self.context = context
        self.tuning = tuning

    def enhance_step_cost(self, level: int) -> int:
        """从当前强化等级升到下一级所需代币。"""
        if level < 0:
            raise ValueError("强化等级不能为负")
        return int(
            self.tuning.formula(
                "enhance_step_cost",
                level=level,
                base=self.tuning.value("enhance_cost_base"),
                growth=self.tuning.value("enhance_cost_growth"),
            )
        )

    def enhance_total_cost(self, level: int) -> int:
        if level < 0:
            raise ValueError("强化等级不能为负")
        return sum((self.enhance_step_cost(n) for n in range(level)))

    def enhance_cost_to(self, start: int, target: int) -> list[int]:
        if start < 0 or target < start:
            raise ValueError("强化目标无效")
        return [self.enhance_step_cost(n) for n in range(start, target)]

    def enhance_refund(self, level: int) -> int:
        return self.enhance_total_cost(level) * self.tuning.value("enhance_refund_rate") // 100

    def enhance_multiplier(self, level: int) -> float:
        if level < 0:
            raise ValueError("强化等级不能为负")
        return float(self.tuning.formula("enhance_stat_mult", level=level))

    def enhance_success_chance(self, level: int) -> float:
        """10 级起 P(n) = 0.5 + 0.45·e^(-0.15·(n-10))，10 级前必定成功。"""
        if level < 0:
            raise ValueError("强化等级不能为负")
        return min(1.0, float(self.tuning.formula("enhance_success", level=level)))

    def attempt_enhance(self, level: int) -> bool:
        return self.context.random.random() < self.enhance_success_chance(level)

    def enhance_progress(
        self, start: int, target: int, roll: Callable[[int], bool]
    ) -> tuple[int, list[int], int | None]:
        """逐级判定强化。返回 (新等级, 已尝试费用列表, 失败等级或 None)；某一级失败即停在该级。"""
        if start < 0 or target < start:
            raise ValueError("强化目标无效")
        level = start
        spent: list[int] = []
        failed_at: int | None = None
        while level < target:
            spent.append(self.enhance_step_cost(level))
            if self.enhance_success_chance(level) >= 1 or roll(level):
                level += 1
            else:
                failed_at = level
                break
        return (level, spent, failed_at)

    def temper_scale(self, base: float, temper_pct: int) -> float:
        if temper_pct <= 0:
            return float(base)
        return base * (100 + min(self.tuning.value("temper_cap_pct"), max(0, temper_pct))) / 100

    def temper_base(self, base: int, temper_pct: int) -> int:
        if temper_pct <= 0:
            return base
        return int(
            base * (100 + min(self.tuning.value("temper_cap_pct"), max(0, temper_pct))) / 100
        )

    def stat_at(self, base: float, key: str, level: int, temper: int = 0) -> int:
        """强化、淬炼后的一项属性：只有生命、攻击、防御、敏捷、法力受影响。
        淬炼保留小数与强化系数乘算，+0 时截断（6.6→6），强化后按 ceil 取整（7.26→8）。"""
        if key not in BASIC_STAT_KEYS:
            return int(base)
        value = self.temper_scale(int(base), temper) * self.enhance_multiplier(level)
        if level <= 0:
            return int(value)
        if value > 0:
            return math.ceil(value - 1e-09)
        if value < 0:
            return math.floor(value + 1e-09)
        return 0

    def item_stats_at(self, item: ItemDef, level: int, temper: int = 0) -> dict[str, int]:
        return engine_item_stats_at(item, level, temper, self.context.rules())

    def temper_baseline_level(self, dungeon_id: int, crafted: bool) -> int:
        return (
            self.tuning.value("temper_base_level")
            + max(0, int(dungeon_id) - self.tuning.value("temper_base_dungeon"))
            + (self.tuning.value("temper_crafted_bonus") if crafted else 0)
        )

    def temper_coin_cost(self, dungeon_id: int, crafted: bool) -> int:
        return (
            self.enhance_step_cost(self.temper_baseline_level(dungeon_id, crafted))
            * self.tuning.value("temper_coin_rate")
            // 100
        )

    def market_min_price(self, base_price: int, level: int) -> int:
        return (
            max(0, base_price) * self.tuning.value("market_min_percent")
            + self.enhance_total_cost(level) * self.tuning.value("market_min_percent")
        ) // 100
