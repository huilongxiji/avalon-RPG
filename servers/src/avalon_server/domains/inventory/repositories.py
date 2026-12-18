from __future__ import annotations

from avalon_server.domains.repository import ModelRepository, RecordWriter
from avalon_server.infrastructure.models.game import (
    BagExpand,
    EasterRedeem,
    InventoryItem,
    LastChallenge,
    Player,
    PropBuff,
    RedeemCode,
    ShopExpBonus,
    WarehouseItem,
)


class InventoryServiceRepository(RecordWriter):
    """Persistence access required by InventoryService."""

    def __init__(self) -> None:
        self.bag_expand: ModelRepository[BagExpand] = ModelRepository(BagExpand)
        self.inventory_item: ModelRepository[InventoryItem] = ModelRepository(InventoryItem)
        self.player: ModelRepository[Player] = ModelRepository(Player)


class PropServiceRepository(RecordWriter):
    """Persistence access required by PropService."""

    def __init__(self) -> None:
        self.easter_redeem: ModelRepository[EasterRedeem] = ModelRepository(EasterRedeem)
        self.last_challenge: ModelRepository[LastChallenge] = ModelRepository(LastChallenge)
        self.player: ModelRepository[Player] = ModelRepository(Player)
        self.prop_buff: ModelRepository[PropBuff] = ModelRepository(PropBuff)
        self.redeem_code: ModelRepository[RedeemCode] = ModelRepository(RedeemCode)
        self.shop_exp: ModelRepository[ShopExpBonus] = ModelRepository(ShopExpBonus)
        self.warehouse_item: ModelRepository[WarehouseItem] = ModelRepository(WarehouseItem)


class WarehouseServiceRepository(RecordWriter):
    """Persistence access required by WarehouseService."""

    def __init__(self) -> None:
        self.warehouse_item: ModelRepository[WarehouseItem] = ModelRepository(WarehouseItem)


class EnhancementServiceRepository(RecordWriter):
    pass
