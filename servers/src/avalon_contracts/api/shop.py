"""商城管理请求与响应。商品的名称和发货内容取自现有规则。"""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from .game import RequestBody

ShopKind = Literal["box", "world"]
SQLITE_MAX_INTEGER = (1 << 63) - 1
Price = Annotated[int, Field(strict=True, ge=0, le=SQLITE_MAX_INTEGER)]
Stock = Annotated[int, Field(strict=True, ge=0, le=1_000_000_000)]


class ProductCreate(RequestBody):
    prop_id: int = Field(
        strict=True, ge=0, le=SQLITE_MAX_INTEGER, description="系统已有道具编号，管理员无需持有"
    )
    price: Price = Field(description="每件商品消耗的世界币，0 表示免费")
    stock: Stock | None = Field(default=None, description="剩余件数，null 不限量，0 表示售罄")
    enabled: bool = Field(default=True, strict=True, description="是否立即上架")


class ProductUpdate(RequestBody):
    expected_stock: Stock | None = Field(
        default=None, description="保存前核对原库存，变化时返回 409，省略时不核对"
    )
    price: Price | None = Field(
        description="独立单价。0 表示免费，内置商品传 null 时重新跟随规则价格"
    )
    stock: Stock | None = Field(description="剩余件数，null 不限量，0 表示售罄")


class ProductStatus(RequestBody):
    enabled: bool = Field(strict=True, description="true 上架，false 下架")


class Product(BaseModel):
    id: str = Field(description="管理编号，如 world-1、box-2")
    kind: ShopKind = Field(description="world 使用世界币，box 使用代币")
    index: int = Field(description="玩家购买时与 kind 一起提交的编号")
    name: str = Field(description="道具名或副本经验加成")
    prop_id: int | None = Field(description="发货道具编号，副本经验加成无道具编号")
    price: int = Field(description="当前实际单价，0 表示免费")
    default_price: int | None = Field(description="规则默认单价，自定义商品为 null")
    price_override: int | None = Field(description="独立单价，null 表示跟随规则")
    stock: int | None = Field(description="剩余件数，null 表示不限量")
    enabled: bool = Field(description="是否上架")
    builtin: bool = Field(description="是否由现有规则定义")
    level: int | None = Field(description="购买副本礼盒的等级要求")


OrderSource = Literal["player", "system", "catalog", "legacy"]


class ShopOrder(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int = Field(description="成交订单编号")
    openid: str = Field(description="购买角色标识")
    source: OrderSource = Field(description="玩家寄售 player、系统装备 system 、商城商品 catalog 或历史订单 legacy")
    product_id: str = Field(description="装备挂单编号的十进制字符串，历史订单沿用旧编号")
    item_id: int | None = Field(description="装备定义编号，道具订单为 null")
    seller_openid: str | None = Field(description="原卖家，系统和历史订单为空")
    name: str = Field(description="成交时的名称")
    enhance: int = Field(description="强化等级")
    temper: int = Field(description="淬炼等级")
    currency: Literal["coins", "world_coins"] = Field(description="装备使用代币，历史订单可能为世界币")
    unit_price: int = Field(description="成交单价")
    quantity: int = Field(description="本次购买件数")
    total_price: int = Field(description="实际扣款")
    fee: int = Field(description="本次成交手续费")
    seller_gain: int = Field(description="原卖家实收，系统挂单为 0")
    created_at: datetime = Field(description="成交时间")
