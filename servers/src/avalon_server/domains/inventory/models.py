from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class EnhancePreview:
    """+10 起单级强化的确认信息：成功率（含祝福符）和花费。"""

    name: str
    level: int
    chance: float
    cost: int


@dataclass(frozen=True)
class TemperPlan:
    gem: str = ""
    baseline: int = 0
    cost: int = 0
    error: str = ""
