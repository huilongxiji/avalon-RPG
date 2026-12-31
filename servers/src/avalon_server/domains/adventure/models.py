from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

from avalon_contracts.api.game_results import DungeonRewardResult, WorldBossResult
from avalon_contracts.rules.monster import DungeonDef, MonsterDef
from avalon_engine.battle import BattleResult
from avalon_engine.ruleset import RuleSet


@dataclass
class DungeonRun:
    ok: bool
    error: str | None = None
    dungeon: DungeonDef | None = None
    stamina: int = 0
    remaining: int = 0
    cooldown_left: int = 0
    pity: int = 0
    threshold: int = 0
    steps: list[dict[str, Any]] = field(default_factory=list)


@dataclass(frozen=True)
class SweepEncounter:
    slot: int
    role: Literal["main", "hidden"]
    monster: MonsterDef
    battle: BattleResult
    grant: DungeonRewardResult | None


class DropIndex:
    def __init__(self, rules: RuleSet) -> None:
        drops: dict[str, int] = {}
        for d in sorted(rules.dungeons.values(), key=lambda x: x.id):
            ids = [e.monster_id for e in d.encounters] + ([d.hidden_id] if d.hidden_id else [])
            for mid in ids:
                m = rules.monsters.get(mid)
                if m is None:
                    continue
                for reward in (*m.rewards, *m.prop_rewards):
                    drops.setdefault(reward.name, d.id)
        self.drop_dungeons = drops


@dataclass(frozen=True)
class DecomposeInfo:
    kind: str
    boss_name: str = ""
    dungeon_id: int = 0
    essence: str = ""
    pity: int = 0


@dataclass(frozen=True)
class GuideMonster:
    name: str
    kind: str
    level: int
    weight: int
    coins: int
    exp: int
    pool: tuple[tuple[str, float], ...]


@dataclass(frozen=True)
class DungeonGuide:
    id: int
    name: str
    stamina: int
    monsters: tuple[GuideMonster, ...]
    festival: tuple[str, int] | None = None
    pity: int = 0
    threshold: int = 0


@dataclass
class TowerRun:
    ok: bool
    error: str | None = None
    status: str = ""
    used: int = 0
    stamina: int = 0
    paid: bool = False
    outcome: str = ""
    lost_at: DungeonDef | None = None
    fights: list[dict[str, Any]] = field(default_factory=list)
    grant: DungeonRewardResult | None = None
    cooldown_left: int = 0
    picks: list[dict[str, Any]] = field(default_factory=list)  # 这次待选的装备：每个副本选 1 件
    auto_picks: list[dict[str, Any]] = field(default_factory=list)  # 上次没选、这次自动带出的装备
    auto_grant: DungeonRewardResult | None = None


@dataclass(frozen=True)
class WorldBossRun:
    ok: bool
    error: str | None = None
    damage: int = 0
    record: WorldBossResult | None = None
    battle: BattleResult | None = None
    after_settle: bool = False
    superuser: bool = False
    cooldown_left: int = 0
    boss_hp: int = 0  # 挑战后世界BOSS剩余生命（全服共用）
    boss_max_hp: int = 0
    killed: bool = False  # 这次挑战击杀了世界BOSS
    kill_exp: int = 0  # 击杀奖励的经验
    levels_gained: int = 0
