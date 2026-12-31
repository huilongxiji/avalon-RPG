from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from avalon_server.domains.rules.runtime import RuleRuntime
from avalon_contracts.errors import GameError
from avalon_engine.expr import ExprRuntimeError, compile_expr
from avalon_engine.game_defaults import DEFAULTS, FORMULAS


class TuningPolicy:
    """读取当前事务固定的参数和公式，校验计算结果并缓存默认表达式。"""

    def __init__(self, *, runtime: RuleRuntime) -> None:
        self.runtime = runtime
        self._compiled = {}

    def value(self, key: str):
        rules = self.runtime.get()
        return rules.setting(key, DEFAULTS[key]) if rules else DEFAULTS[key]

    def stamina_cap(self, level: int) -> int:
        """普通体力按当前等级计算，10、20、30 级各增加 200 点。"""
        return int(self.value("stamina_cap")) + max(level, 0) // 10 * 200

    def stamina_gain(self, level: int, current: int, amount: int) -> int:
        """返回实际可补的普通体力。降级或调整规则不会扣除已有的超额体力。"""
        return max(0, min(self.stamina_cap(level) - current, amount))

    def _fallback(self, name: str):
        if name not in self._compiled:
            definition = next((f for f in FORMULAS if f.name == name))
            self._compiled[name] = compile_expr(definition.expr, frozenset(definition.params))
        return self._compiled[name]

    def formula(self, name: str, **values) -> int | float:
        rules = self.runtime.get()
        try:
            result = (
                rules.formulas[name](**values)
                if rules and name in rules.formulas
                else self._fallback(name).number(values)
            )
        except (ExprRuntimeError, ArithmeticError) as exc:
            raise GameError(
                "rules_invalid", "游戏公式计算失败，请联系管理员检查规则", formula=name
            ) from exc
        if result < 0:
            raise GameError("rules_invalid", "游戏公式不能返回负数", formula=name)
        if name in ("exp_to_next", "pity_threshold", "enhance_step_cost") and result < 1:
            raise GameError("rules_invalid", "经验、保底阈值和强化费用必须至少为 1", formula=name)
        return result
