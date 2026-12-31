"""装备与套装。"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

# 两类物品仍用一张表，按不同区间独立分配主键以兼容玩家装备栏和背包。
SPONSOR_ITEM_ID_START = 1_000_000_000
ITEM_ID_MAX = 2_147_483_647

Slot = Literal["weapon", "armor", "bracelet", "necklace", "gem", "material"]
SLOT_LABELS = {
    "weapon": "武器",
    "armor": "护甲",
    "bracelet": "手镯",
    "necklace": "项链",
    "gem": "宝石",
    "material": "材料",
}
DamageType = Literal["physical", "magic", "precision"]
DAMAGE_LABELS = {"physical": "物理", "magic": "法术", "precision": "精准"}


class ItemDef(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int = Field(
        ge=0, le=ITEM_ID_MAX, strict=True,
        description="新建时 0 自动分配，普通装备可指定未占用编号。修改时路径传原编号，此处传目标编号。",
    )
    name: str
    slot: Slot
    price: int = Field(default=0, ge=0)
    # 基础属性：生命、攻击、防御、敏捷、法力，以及任意已定义的属性
    stats: dict[str, float] = Field(default_factory=dict)
    damage_type: DamageType | None = None    # 只有武器上的才生效
    sets: list[str] = Field(default_factory=list, max_length=2)
    effects: list[str] = Field(default_factory=list)   # 单件被动的效果代号
    sponsor: bool = False                    # 赞助宝石（绑定赞助者，不掉落、不能交易）


class SetTier(BaseModel):
    pieces: int = Field(ge=1, le=6)
    effects: list[str] = Field(min_length=1)


class SetDef(BaseModel):
    name: str
    tiers: list[SetTier] = Field(min_length=1)
