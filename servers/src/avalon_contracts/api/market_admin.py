"""装备市场管理。系统货源的装备属性一律取自生效规则。"""

from typing import Annotated

from pydantic import Field

from .game import RequestBody
from .shop import SQLITE_MAX_INTEGER, Price

ListingQuantity = Annotated[int, Field(strict=True, ge=0, le=1_000_000)]


class MarketPrice(RequestBody):
    unit_price: Price = Field(description="单件代币售价，0 表示免费")


class SystemListing(MarketPrice):
    item_id: int = Field(
        strict=True, ge=0, le=SQLITE_MAX_INTEGER, description="已有装备编号，不能是定制宝石或材料"
    )
    quantity: ListingQuantity = Field(default=1, description="系统挂单库存件数")
    enabled: bool = Field(default=True, strict=True, description="是否立即上架")


class PriceChange(MarketPrice):
    quantity: ListingQuantity | None = Field(default=None, description="可选。仅系统挂单可调整库存")
    expected_quantity: ListingQuantity | None = Field(
        default=None, description="可选。库存有变化时拒绝覆盖"
    )


class ListingStatus(RequestBody):
    enabled: bool = Field(strict=True, description="true 恢复上架，false 暂停出售并保留库存")
