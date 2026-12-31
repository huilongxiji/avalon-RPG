"""玩家 HTTP 响应契约。核心结果复用服务层数据类，复合查询和战报在这里定义。"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict

from ..rules.item import ItemDef
from ..rules.monster import DungeonDef, MonsterDef
from ..rules.prop import RecipeDef
from . import game_results as result
from .rules_admin import ItemDetail, StatInfo


class View(BaseModel):
    model_config = ConfigDict(extra='allow')


class PlayerPanel(View):
    openid: str
    level: int
    exp: int
    exp_to_next: int
    coins: int
    world_coins: int
    stamina: int
    special_stamina: int
    stats: dict[str, float]
    stat_meta: list[StatInfo] = []
    base_stats: dict[str, float] = {}
    stat_bonus: dict[str, float] = {}
    set_details: list[dict[str, Any]] = []
    damage_label: str
    pity: int
    capacity: int
    sets: dict[str, int]
    cards: list[tuple[str, int]]


class InventoryRow(BaseModel):
    index: int
    item_id: int
    name: str
    quantity: int
    enhance: int
    temper: int
    slot: str


class InventoryView(BaseModel):
    capacity: int
    items: list[InventoryRow]


class OwnedItem(View):
    item: ItemDef
    enhance: int
    temper: int
    stats: dict[str, float]
    stat_meta: list[StatInfo] = []
    detail: ItemDetail
    base_stats: dict[str, float] = {}
    next_stats: dict[str, float] = {}
    next_cost: int = 0
    total_cost: int = 0
    refund: int = 0
    temper_cap: int = 10
    sponsor_features: list[str] = []


class MarketDetail(View):
    id: int
    source: result.MarketSource
    seller_openid: str | None
    item_id: int
    created_at: datetime
    enabled: bool
    name: str
    quantity: int
    unit_price: int
    enhance: int
    temper: int = 0
    equipment: OwnedItem | None = None


class CheckinView(BaseModel):
    created: bool
    already_today: bool
    rank: int
    count: int
    stamina: int
    gained: int
    streak: int
    owed: int
    pity_gained: int
    pity: int
    bonus: dict[str, Any] | None = None


class EnhancePreview(BaseModel):
    name: str
    level: int
    chance: float
    cost: int


class TemperView(View):
    ok: bool
    slot: str
    name: str
    enhance: int
    temper: int
    added: int
    cost: int
    coins: int
    plan: dict[str, Any]
    temper_cap: int = 10


class CraftView(View):
    ok: bool
    output: str
    quantity: int
    current: int
    enhance: int
    refund: int
    coins: int
    inputs: list[dict[str, Any]] = []


class CombatEvent(View):
    """战报明细：kind 为 effect 生效 / heal 治疗 / shield 护盾 / stat 属性增减 / aura 持续加成的当前数值。"""

    kind: str
    side: str
    source: str
    target: str = ""
    stat: str = ""
    op: str = ""
    amount: float = 0
    total: float = 0
    rounds: int | None = None
    stat_name: str = ""
    percent: bool = False
    round_no: int = 0
    turn_index: int = 0
    phase: str = ""
    before: float = 0  # 属性改动前的当前值（stat）


class CombatTurn(View):
    round_no: int
    side: str
    damage: int
    total: int
    player_hp: int
    monster_hp: int
    parts: list[tuple[str, int]]
    notes: list[str]
    hits: list[int] = []  # 多段攻击每一段的伤害
    extras: list[tuple[str, str, int]] = []  # 追加伤害：(效果名, 种类, 数值)
    true_damage: int = 0  # 这次攻击里真实伤害的部分
    chases: list[tuple[str, list[int]]] = []  # 追击：(效果名, 每段伤害)
    effects: list[tuple[str, str]] = []  # 这次出手里生效的效果：(哪一方, 效果名)
    events: list[CombatEvent] = []  # 治疗、护盾、属性增减的明细
    player_shield: int = 0  # 这次出手结束时双方剩余的护盾
    monster_shield: int = 0
    attack_by: str = ""  # 普通攻击被哪个效果替换（效果名）


class CombatNote(View):
    round_no: int
    turn_index: int
    phase: str
    side: str
    text: str


class CombatResult(View):
    won: bool
    draw: bool
    timeout: bool
    rounds: int
    player_first: bool
    player_hp: int
    monster_hp: int
    player_max_hp: int
    monster_max_hp: int
    turns: list[CombatTurn]
    notes: list[str]
    carry: dict[str, Any]
    triggered: dict[str, int]
    notes_timeline: list[CombatNote] = []
    start_effects: list[tuple[str, str]] = []  # 战斗开始时生效的效果：(哪一方, 效果名)
    events: list[CombatEvent] = []  # 不在出手中的明细（开场为第 0 回合）


class DungeonRun(View):
    ok: bool
    dungeon: DungeonDef
    stamina: int
    remaining: int
    pity: int
    threshold: int
    # 每步 kind 不同（遇怪、连战、发奖、保底），保留结构化扩展字段。
    steps: list[dict[str, Any]]


class TowerFight(View):
    dungeon: DungeonDef
    monster: MonsterDef
    battle: CombatResult
    heal: int
    drops: list[str]


class TowerPickEntry(View):
    dungeon_id: int
    dungeon_name: str
    items: list[str]


class TowerRun(View):
    ok: bool
    status: str
    used: int
    stamina: int
    paid: bool
    outcome: str
    lost_at: DungeonDef | None
    fights: list[TowerFight]
    grant: result.DungeonRewardResult | None
    picks: list[TowerPickEntry] = []          # 这次待选的装备：每个副本选 1 件
    auto_picks: list[dict[str, Any]] = []     # 上次没选、这次自动带出的装备（每项：dungeon_id、dungeon_name、name）
    auto_grant: result.DungeonRewardResult | None = None


class TowerPickView(View):
    """爬塔选装备的结果：name 为空时只是列出待选。"""
    picks: list[TowerPickEntry] = []
    name: str = ""
    dungeon_id: int = 0
    dungeon_name: str = ""
    grant: result.DungeonRewardResult | None = None


class BossRun(View):
    ok: bool
    damage: int
    record: result.WorldBossResult
    battle: CombatResult
    superuser: bool
    after_settle: bool
    boss_hp: int = 0          # 挑战后世界BOSS剩余生命（全服共用）
    boss_max_hp: int = 0
    killed: bool = False      # 这次挑战击杀了世界BOSS
    kill_exp: int = 0         # 击杀奖励的经验
    levels_gained: int = 0


class PropUse(View):
    ok: bool
    name: str
    quantity: int
    detail: str
    blurb: str
    battle: DungeonRun | None


class GuideMonster(BaseModel):
    name: str
    kind: str
    level: int
    weight: int
    coins: int
    exp: int
    pool: list[tuple[str, float]]


class DungeonGuide(BaseModel):
    id: int
    name: str
    stamina: int
    monsters: list[GuideMonster]
    festival: tuple[str, int] | None
    pity: int
    threshold: int


class ShopEntry(View):
    product_id: str
    stock: int | None
    id: int
    name: str
    price: int


class Shop(BaseModel):
    boxes: list[ShopEntry]
    world: list[ShopEntry]
    world_coins: int = 0


class ShopPurchase(View):
    order_id: int | None = None
    product_id: str | None = None
    purchased_quantity: int | None = None
    stock: int | None = None
    ok: bool
    name: str
    quantity: int
    cost: int
    coins: int | None = None
    world_coins: int | None = None


class RankRow(BaseModel):
    openid: str
    name: str
    damage: int


class RankView(BaseModel):
    items: list[RankRow]
    rules: dict[str, Any]


class MarketView(BaseModel):
    items: list[result.MarketListingView]
    rules: dict[str, Any]


class PropRecipe(BaseModel):
    id: int | None = None
    name: str
    inputs: list[dict[str, Any]]


class TowerStatus(BaseModel):
    status: str
    stamina: int
    used: int
    bonus: int


class BossStatus(BaseModel):
    used: int
    last_time: int
    limit: int
    cooldown_left: int
    boss_hp: int = 0          # 当天世界BOSS剩余生命（全服共用，今天还没人挑战时为满血）
    boss_max_hp: int = 0


class AdminResult(View):
    results: list[dict[str, Any]] | None = None


RESPONSES = {
    'panel': PlayerPanel, 'profile': result.Account, 'profile_sync': result.Account,
    'checkin': CheckinView, 'makeup': result.MakeupResult, 'bag': InventoryView, 'sort': InventoryView,
    'bag_detail': OwnedItem, 'equipped': OwnedItem, 'equip': result.EquipResult, 'unequip': result.EquipResult,
    'enhance_preview': EnhancePreview, 'enhance': result.EnhanceResult, 'temper': TemperView,
    'sell': result.SellResult, 'sell_many': result.BatchSellResult, 'decompose': result.DecomposeResult,
    'craft': CraftView, 'expand': result.BagExpandResult, 'warehouse': list[result.WarehouseRow],
    'prop_use': PropUse, 'prop_craft': result.PropResult, 'redeem': result.PropResult,
    'shop_buy': ShopPurchase, 'dungeon': DungeonRun,
    'tower_status': TowerStatus, 'tower': TowerRun, 'tower_pick': TowerPickView, 'boss_status': BossStatus, 'boss': BossRun,
    'rank': list[RankRow] | RankView, 'market': list[result.MarketListingView] | MarketView, 'market_detail': MarketDetail,
    'listing': result.MarketOpResult, 'buy': result.MarketOpResult, 'cancel': result.MarketOpResult,
    'dungeons': list[DungeonGuide], 'dungeon_guide': DungeonGuide, 'item': ItemDetail,
    'set': dict[str, Any], 'recipes': list[RecipeDef], 'prop_recipes': list[PropRecipe], 'shop': Shop,
    'admin_users': list[result.UserRow], 'admin_action': AdminResult,
}
