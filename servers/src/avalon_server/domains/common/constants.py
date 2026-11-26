from __future__ import annotations

BASIC_STAT_KEYS = ("hp", "atk", "defense", "agi", "mp")
EQUIP_SLOTS = ("weapon", "armor", "bracelet", "necklace", "gem")
EQUIP_BOX_SLOTS = ("weapon", "armor", "bracelet", "necklace")
KIND_RANK = {"normal": 0, "elite": 1, "boss": 2, "hidden": 3}
DROP_ROLL_SCALE = 10000
ENHANCE_CHARM_EFFECTS = ("enhance_bless", "enhance_protect", "enhance_miracle")
DUNGEON_CHARM_EFFECTS = (
    "dungeon_lure",
    "dungeon_repeat",
    "dungeon_double",
    "dungeon_lucky",
    "dungeon_lifesteal",
    "dungeon_combo",
    "dungeon_exp_bonus",
    "dungeon_coin_bonus",
)
LURE_KINDS = {"普通": "normal", "精英": "elite", "BOSS": "boss"}
EQUIP_SLOT_LABELS = {
    "weapon": "武器",
    "armor": "护甲",
    "bracelet": "手镯",
    "necklace": "项链",
    "gem": "宝石",
}
EQUIP_SLOT_KEYS = {label: key for (key, label) in EQUIP_SLOT_LABELS.items()}
DEFAULT_PLAYER = {
    "level": 1,
    "exp": 0,
    "hp": 100,
    "atk": 10,
    "defense": 5,
    "agi": 5,
    "mp": 10,
    "penetration": 0,
    "stamina": 0,
    "special_stamina": 0,
}
