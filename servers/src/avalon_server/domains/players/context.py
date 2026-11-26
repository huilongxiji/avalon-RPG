from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from avalon_server.domains.rules.runtime import RuleRuntime
import time
import weakref
from collections.abc import Callable
from datetime import date, datetime, timedelta
from random import Random
from typing import Any

from avalon_contracts.errors import GameError
from avalon_contracts.rules.item import ItemDef
from avalon_contracts.rules.prop import PropDef
from avalon_engine.ruleset import RuleSet

from avalon_server.domains.common.constants import EQUIP_SLOTS
from avalon_server.domains.players.models import RuleIndex


class GameContext:
    """请求内的规则查询、时间和快照派生缓存。"""

    def __init__(
        self,
        *,
        runtime: RuleRuntime,
        today: Callable[[], date] = date.today,
        now: Callable[[], float] = time.time,
        random_source: Random | None = None,
    ) -> None:
        self.runtime = runtime
        self._today = today
        self._now = now
        self._cache = {}
        self.random = random_source or Random()

    def today(self) -> date:
        return self._today()

    def yesterday(self) -> date:
        return self._today() - timedelta(days=1)

    def now(self) -> float:
        return self._now()

    def local_now(self) -> datetime:
        return datetime.fromtimestamp(self._now())

    def game_rng(self):
        """战斗与掉落消费同一应用内的随机序列，测试可注入固定种子。"""
        from avalon_engine.rng import Rng

        rng = Rng.__new__(Rng)
        rng.seed = None
        rng._random = self.random
        return rng

    def per_rules(self, rules: RuleSet, key: str, build: Callable[[RuleSet], Any]) -> Any:
        """按规则快照缓存算出来的东西（规则换版本后自动重新算）。"""
        slot = self._cache.get(id(rules))
        if slot is None or slot[0]() is not rules:
            rule_id = id(rules)
            slot = (weakref.ref(rules, lambda _ref: self._cache.pop(rule_id, None)), {})
            self._cache[id(rules)] = slot
        found = slot[1].get(key)
        if found is None:
            found = slot[1][key] = build(rules)
        return found

    def rules(self) -> RuleSet:
        r = self.runtime.get()
        if r is None:
            raise GameError("internal", "规则库里还没有生效的版本")
        return r

    def rule_index(self, r: RuleSet | None = None) -> RuleIndex:
        return self.per_rules(r or self.rules(), "index", RuleIndex)

    def item(self, item_id: int | None) -> ItemDef | None:
        return self.rules().items.get(item_id) if item_id is not None else None

    def item_by_name(self, name: str) -> ItemDef | None:
        return self.rule_index().items_by_name.get((name or "").strip())

    def item_name(self, item_id: int | None) -> str:
        found = self.item(item_id)
        return found.name if found else ""

    def item_slot(self, name: str) -> str:
        """装备的部位（weapon / armor / bracelet / necklace / gem）；材料和不认识的东西返回空。"""
        found = self.item_by_name(name)
        if found is None or found.slot not in EQUIP_SLOTS:
            return ""
        return found.slot

    def prop(self, prop_id: int | None) -> PropDef | None:
        return self.rules().props.get(prop_id) if prop_id is not None else None

    def prop_by_name(self, name: str) -> PropDef | None:
        return self.rule_index().props_by_name.get((name or "").strip())

    def setting(self, key: str, default: Any = None) -> Any:
        return self.rules().setting(key, default)
