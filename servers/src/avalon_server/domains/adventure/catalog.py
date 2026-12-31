from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from avalon_server.domains.adventure.overrides import RuntimeOverrides
    from avalon_server.domains.players.context import GameContext
    from avalon_server.domains.players.tuning import TuningPolicy
from avalon_contracts.errors import GameError
from avalon_contracts.rules.monster import DungeonDef, Encounter, MonsterDef, Reward
from avalon_server.domains.adventure.models import (
    DecomposeInfo,
    DropIndex,
    DungeonGuide,
    GuideMonster,
)
from avalon_server.domains.adventure.policies import (
    _distribute_weights,
    _kept_roll,
    bosses_from,
    compound_bonus,
)
from avalon_server.domains.common.constants import (
    DROP_ROLL_SCALE,
    EQUIP_BOX_SLOTS,
    EQUIP_SLOTS,
    KIND_RANK,
)

SWEEP_FIGHTS = 4


class AdventureRules:
    """从固定规则快照查询副本归属，执行遇怪、掉落和保底策略。"""

    def __init__(
        self, *, context: GameContext, overrides: RuntimeOverrides, tuning: TuningPolicy
    ) -> None:
        self.context = context
        self.overrides = overrides
        self.tuning = tuning

    def is_equipment(self, name: str) -> bool:
        found = self.context.item_by_name(name)
        return found is not None and found.slot in EQUIP_SLOTS

    def is_box_equipment(self, name: str) -> bool:
        """礼盒能开出的装备：只认四个装备部位，宝石、材料、道具都不算。"""
        found = self.context.item_by_name(name)
        return found is not None and found.slot in EQUIP_BOX_SLOTS

    def equipment_price(self, name: str) -> int | None:
        found = self.context.item_by_name(name)
        if found is None or found.slot not in EQUIP_SLOTS:
            return None
        return max(0, found.price)

    def monster(self, monster_id: str | None) -> MonsterDef | None:
        return self.context.rules().monsters.get(monster_id) if monster_id else None

    def dungeon(self, dungeon_id: int) -> DungeonDef | None:
        return self.context.rules().dungeons.get(dungeon_id)

    def dungeon_by_name(self, name: str) -> DungeonDef | None:
        return self.context.rule_index().dungeons_by_name.get(name)

    def sorted_dungeons(self) -> list[DungeonDef]:
        return [d for (_, d) in sorted(self.context.rules().dungeons.items())]

    def find_monster(self, name: str) -> MonsterDef | None:
        return next((m for m in self.context.rules().monsters.values() if m.name == name), None)

    def _d(self) -> DropIndex:
        return self.context.per_rules(self.context.rules(), "derived", DropIndex)

    def decompose_info(self, name: str) -> DecomposeInfo | None:
        """能分解的装备：属于某个首领的装备（先看怪物信息里的归属，没有再看掉落表）→ 这个首领的精华。宝石不能分解。"""
        found = self.context.item_by_name(name)
        if found is None or found.slot not in EQUIP_SLOTS or found.slot == "gem":
            return None
        for pass_no in (1, 2):
            for d in self.sorted_dungeons():
                for entry in d.encounters:
                    m = self.monster(entry.monster_id)
                    if m is None or m.kind != "boss":
                        continue
                    owned = (
                        name in m.info_rewards
                        if pass_no == 1
                        else any((r.name == name for r in m.rewards))
                    )
                    if owned:
                        return DecomposeInfo(
                            kind="boss", boss_name=m.name, dungeon_id=d.id, essence=f"{m.name}精华"
                        )
        return None

    def hidden_gem_dungeon(self, name: str) -> int:
        """隐秘宝石（副本隐秘怪掉落的宝石）所属副本编号；不是隐秘宝石返回 0。"""
        found = self.context.item_by_name(name)
        if found is None or found.slot != "gem":
            return 0
        for d in self.sorted_dungeons():
            m = self.monster(d.hidden_id)
            if m is not None and any((r.name == name for r in m.rewards)):
                return d.id
        return 0

    def _crafted_dungeon(self, name: str, seen: set[str]) -> int:
        if name in seen:
            return 0
        seen.add(name)
        best = 0
        for recipe in self.context.rules().recipes.values():
            if recipe.output != name:
                continue
            for entry in recipe.inputs:
                if not self.is_equipment(entry.name):
                    continue
                best = max(
                    best,
                    self._d().drop_dungeons.get(entry.name)
                    or self._crafted_dungeon(entry.name, seen),
                )
        return best

    def item_dungeon_id(self, name: str) -> int:
        """装备所属副本：掉落装备取最低掉落副本，合成装备取材料里最高的副本；没有归属返回 0。"""
        if not self.is_equipment(name):
            return 0
        return self._d().drop_dungeons.get(name) or self._crafted_dungeon(name, set())

    def is_crafted_item(self, name: str) -> bool:
        return any((r.output == name for r in self.context.rules().recipes.values()))

    def dungeon_hidden_gem(self, dungeon_id: int) -> str:
        """副本隐秘怪掉落的第一颗宝石（淬炼消耗）；没有返回空。"""
        d = self.dungeon(dungeon_id)
        m = self.monster(d.hidden_id) if d else None
        if m is None:
            return ""
        for reward in m.rewards:
            found = self.context.item_by_name(reward.name)
            if found is not None and found.slot == "gem":
                return reward.name
        return ""

    def list_bosses(self) -> list[tuple[str, tuple[str, ...]]]:
        r = self.context.rules()
        return self.context.per_rules(
            r,
            "bosses",
            lambda r: bosses_from(
                list(r.dungeons.values()), dict(r.monsters), self.is_box_equipment
            ),
        )

    def boss_equipment(self, boss_name: str) -> tuple[str, ...]:
        return next((equips for (name, equips) in self.list_bosses() if name == boss_name), ())

    def equipment_in_dungeon(self, dungeon_name: str) -> list[str]:
        d = self.dungeon_by_name(dungeon_name)
        if d is None:
            return []
        ids = [e.monster_id for e in d.encounters] + ([d.hidden_id] if d.hidden_id else [])
        names: list[str] = []
        for mid in ids:
            m = self.monster(mid)
            for reward in m.rewards if m else ():
                if reward.name not in names and self.is_equipment(reward.name):
                    names.append(reward.name)
        return names

    def equipment_by_kind(self, dungeon_name: str) -> dict[str, list[str]]:
        """小怪、精英、首领各自的装备（四个部位，不含宝石与材料，不含隐秘）。"""
        pools: dict[str, list[str]] = {"normal": [], "elite": [], "boss": []}
        d = self.dungeon_by_name(dungeon_name)
        if d is None:
            return pools
        for entry in d.encounters:
            m = self.monster(entry.monster_id)
            if m is None or m.kind not in pools:
                continue
            for reward in m.rewards:
                if reward.name not in pools[m.kind] and self.is_box_equipment(reward.name):
                    pools[m.kind].append(reward.name)
        return pools

    def sorted_encounters(self, d: DungeonDef) -> list[Encounter]:
        """副本里的怪按 普通→精英→BOSS、再按图鉴编号排（没有编号的按怪物表里的顺序；旧版 catalog.sorted_encounters）。"""
        order = {mid: n for (n, mid) in enumerate(self.context.rules().monsters)}

        def key(entry: Encounter) -> tuple[int, int]:
            m = self.monster(entry.monster_id)
            number = m.no if m and m.no is not None else order.get(entry.monster_id, 0)
            return (KIND_RANK.get(m.kind if m else "", 9), number)

        return sorted(d.encounters, key=key)

    def dungeon_guide(
        self, dungeon_id: int, *, pity: int = 0, gem_pity: bool = False
    ) -> DungeonGuide | None:
        """副本图鉴 / 副本列表的一项（不含隐秘怪），文字排版由机器人做（旧版 format_dungeon_detail/list）。"""
        d = self.dungeon(dungeon_id)
        if d is None:
            return None
        rows: list[GuideMonster] = []
        for entry in self.sorted_encounters(d):
            m = self.monster(entry.monster_id)
            if m is None:
                continue
            pool = tuple(((r.name, r.chance) for r in (*m.rewards, *m.prop_rewards)))
            rows.append(GuideMonster(m.name, m.kind, m.level, entry.weight, m.coins, m.exp, pool))
        threshold = self.gem_pity_threshold(d) if gem_pity else self.pity_threshold(d)
        return DungeonGuide(
            d.id,
            d.name,
            d.stamina,
            tuple(rows),
            self.overrides.festival_drop(),
            max(0, int(pity)),
            threshold,
        )

    def dungeon_list(self, *, pity: int = 0, gem_pity: bool = False) -> list[DungeonGuide]:
        return [
            g
            for d in self.sorted_dungeons()
            if (g := self.dungeon_guide(d.id, pity=pity, gem_pity=gem_pity))
        ]

    def dungeon_unlock_level(self, dungeon_id: int) -> int:
        return int(dungeon_id) * int(self.tuning.value("dungeon_unlock_mult")) + int(
            self.tuning.value("dungeon_unlock_base")
        )

    def cross_dungeon_for(self, monster_id: str, level: int) -> DungeonDef | None:
        """跨界符：怪物所在的编号最小、已解锁的副本。"""
        for d in self.sorted_dungeons():
            if level < self.dungeon_unlock_level(d.id):
                continue
            if any((e.monster_id == monster_id for e in d.encounters)):
                return d
        return None

    def _kind(self, entry: Encounter) -> str:
        m = self.monster(entry.monster_id)
        return m.kind if m else ""

    def pick_encounter(
        self, d: DungeonDef, *, reduce_normal: bool = False, kind: str | None = None
    ) -> MonsterDef:
        """按权重随机遇怪。reduce_normal（年卡）时小怪权重 -10%，削减部分平均分给精英和 BOSS；
        kind（引魔符）限定怪物类型，没有这类怪时用全部。"""
        entries = list(d.encounters)
        if kind is not None:
            filtered = [e for e in entries if self._kind(e) == kind]
            if filtered:
                entries = filtered
        if reduce_normal:
            normals = [e for e in entries if self._kind(e) == "normal"]
            elites = [e for e in entries if self._kind(e) == "elite"]
            bosses = [e for e in entries if self._kind(e) == "boss"]
            if normals and (elites or bosses):
                weights = {e.monster_id: e.weight for e in entries}
                freed = 0
                for e in normals:
                    reduced = (
                        e.weight
                        * (100 - self.tuning.value("year_normal_weight_reduction_pct"))
                        // 100
                    )
                    freed += e.weight - reduced
                    weights[e.monster_id] = reduced
                if elites and bosses:
                    (buckets, split) = ([elites, bosses], [freed // 2, freed - freed // 2])
                elif elites:
                    (buckets, split) = ([elites], [freed])
                else:
                    (buckets, split) = ([bosses], [freed])
                for bucket, amount in zip(buckets, split, strict=True):
                    for e, add in zip(bucket, _distribute_weights(amount, bucket), strict=True):
                        weights[e.monster_id] += add
                entries = [
                    Encounter(monster_id=e.monster_id, weight=weights[e.monster_id])
                    for e in entries
                ]
        total = sum((e.weight for e in entries))
        roll = self.context.random.randrange(total)
        acc = 0
        for e in entries:
            acc += e.weight
            if roll < acc:
                return self.monster(e.monster_id)
        return self.monster(entries[-1].monster_id)

    def pick_boss(self, d: DungeonDef) -> MonsterDef:
        pool = [e for e in d.encounters if self._kind(e) == "boss"]
        if not pool:
            return self.pick_encounter(d)
        if len(pool) == 1:
            return self.monster(pool[0].monster_id)
        total = sum((e.weight for e in pool))
        roll = self.context.random.randrange(total)
        acc = 0
        for e in pool:
            acc += e.weight
            if roll < acc:
                return self.monster(e.monster_id)
        return self.monster(pool[-1].monster_id)

    def sweep_bosses(self, d: DungeonDef) -> list[MonsterDef]:
        """每种首领至少一次，只对剩余场次加权抽取，最后统一打乱。"""
        bosses: dict[str, MonsterDef] = {}
        weights: dict[str, int] = {}
        for entry in d.encounters:
            monster = self.monster(entry.monster_id)
            if monster is None or monster.kind != "boss":
                continue
            bosses[monster.id] = monster
            weights[monster.id] = weights.get(monster.id, 0) + entry.weight
        if not 1 <= len(bosses) <= SWEEP_FIGHTS:
            raise GameError(
                "rules_invalid", "清扫要求副本中有 1～4 种普通 Boss",
                dungeon_id=d.id, boss_count=len(bosses),
            )
        plan = list(bosses.values())
        missing = SWEEP_FIGHTS - len(plan)
        if missing:
            # 权重为零仍须覆盖一次。全部权重为零时，剩余场次等概率抽取。
            chances = list(weights.values()) if any(weights.values()) else None
            plan.extend(self.context.random.choices(plan, weights=chances, k=missing))
        self.context.random.shuffle(plan)
        return plan

    def roll_hidden(
        self, d: DungeonDef, *, certain: bool = False, hidden_bonus: int = 0
    ) -> MonsterDef | None:
        if not d.hidden_id:
            return None
        rate = int(d.hidden_rate * (100 + hidden_bonus) // 100)
        if not certain and rate <= 0:
            return None
        if not certain and self.context.random.randrange(100) >= rate:
            return None
        return self.monster(d.hidden_id)

    def pity_threshold(self, d: DungeonDef) -> int:
        return int(
            self.tuning.formula(
                "pity_threshold", dungeon_id=d.id, per_dungeon=self.tuning.value("pity_per_dungeon")
            )
        )

    def gem_pity_threshold(self, d: DungeonDef) -> int:
        """定制宝石"额外保底值"：保底需求从 25×副本序号 降到 17×副本序号。"""
        return int(
            self.tuning.formula(
                "pity_threshold",
                dungeon_id=d.id,
                per_dungeon=self.tuning.value("pity_gem_per_dungeon"),
            )
        )

    def pity_drop_cut(self, d: DungeonDef, gem_pity: bool = False) -> int:
        return (self.gem_pity_threshold(d) if gem_pity else self.pity_threshold(d)) // 2

    def next_pity(
        self,
        current: int,
        m: MonsterDef,
        dropped: list[str],
        d: DungeonDef,
        *,
        forced: bool = False,
        gem_pity: bool = False,
    ) -> int:
        value = max(0, int(current))
        dropped_equip = sum((1 for name in dropped if self.is_equipment(name)))
        if m.kind == "hidden":
            return 0 if dropped_equip else value + self.tuning.value("pity_gain")["hidden"]
        if forced:
            if dropped_equip:
                threshold = self.gem_pity_threshold(d) if gem_pity else self.pity_threshold(d)
                return max(0, value - threshold * dropped_equip)
            return value
        if m.kind == "boss":
            value += self.tuning.value("pity_gain")["boss"]
            return (
                max(0, value - self.pity_drop_cut(d, gem_pity) * dropped_equip)
                if dropped_equip
                else value
            )
        return value + self.tuning.value("pity_gain").get(
            m.kind, self.tuning.value("pity_gain")["normal"]
        )

    def equip_rewards(self, m: MonsterDef) -> list[Reward]:
        return [r for r in m.rewards if self.is_box_equipment(r.name)]

    def roll_loot(
        self,
        m: MonsterDef,
        *,
        guarantee_equip: bool = False,
        keep: int = 100,
        special_bonus: int = 0,
        gear_bonus: int = 0,
        mark_bonus: int = 0,
    ) -> list[str]:
        """最终掉率 = 基础掉率 × 装备掉率 × 特殊掉率（规则见旧版 catalog.roll_loot）。
        keep（爬塔掉率保留 %）在最终掉率上独立相乘，不和特殊掉率相加。"""
        dropped: list[str] = []
        for entry in m.rewards:
            special = special_bonus
            bonus = special
            found = self.context.item_by_name(entry.name)
            if found is not None and found.slot in EQUIP_SLOTS and (found.slot != "gem"):
                bonus = compound_bonus(gear_bonus, special) + mark_bonus
            final = _kept_roll(entry.chance, 100) + _kept_roll(entry.chance, bonus)
            if special_bonus > 0 and 0 < final < DROP_ROLL_SCALE // 100:
                final = DROP_ROLL_SCALE // 100
            final = final * keep // 100
            if self.context.random.randrange(DROP_ROLL_SCALE) < final:
                dropped.append(entry.name)
        if guarantee_equip and (not any((self.is_box_equipment(name) for name in dropped))):
            pool = self.equip_rewards(m)
            if pool:
                weights = [max(1, round(e.chance * 100)) for e in pool]
                dropped.append(self.context.random.choices(pool, weights=weights, k=1)[0].name)
        return dropped

    def roll_prop_loot(self, m: MonsterDef, *, keep: int = 100) -> list[str]:
        return [
            e.name
            for e in m.prop_rewards
            if self.context.random.randrange(DROP_ROLL_SCALE) < _kept_roll(e.chance, keep)
        ]
