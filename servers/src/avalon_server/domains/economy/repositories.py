from __future__ import annotations

from tortoise.expressions import F

from avalon_server.domains.repository import ModelRepository, RecordWriter
from avalon_server.infrastructure.models.game import (
    GameAudit,
    MarketListing,
    MarketWeekly,
    Player,
    ShopExpBonus,
    ShopOrder,
    ShopProduct,
    SponsorGem,
)


class WalletServiceRepository(RecordWriter):
    """Persistence access required by WalletService."""

    def __init__(self) -> None:
        self.player: ModelRepository[Player] = ModelRepository(Player)


class MarketServiceRepository(RecordWriter):
    """Persistence access required by MarketService."""

    def __init__(self) -> None:
        self.market_listing: ModelRepository[MarketListing] = ModelRepository(MarketListing)
        self.market_weekly: ModelRepository[MarketWeekly] = ModelRepository(MarketWeekly)
        self.audit: ModelRepository[GameAudit] = ModelRepository(GameAudit)
        self.player: ModelRepository[Player] = ModelRepository(Player)
        self.sponsor_gem: ModelRepository[SponsorGem] = ModelRepository(SponsorGem)


class ShopRepository(RecordWriter):
    def __init__(self) -> None:
        self.products = ModelRepository(ShopProduct)
        self.orders = ModelRepository(ShopOrder)
        self.audit = ModelRepository(GameAudit)
        self.exp = ModelRepository(ShopExpBonus)

    async def take_stock(self, product_id: str, quantity: int) -> bool:
        updated = await self.products.filter(
            id=product_id, enabled=True, deleted=False, stock__gte=quantity
        ).update(stock=F("stock") - quantity)
        return updated == 1

    async def next_world_index(self) -> int:
        # 删除后不复用编号，避免旧购买请求命中新商品。
        codes = await self.products.filter(prop_id__not_isnull=True).values_list("id", flat=True)
        return max((int(code.split("-")[1]) for code in codes), default=3) + 1
