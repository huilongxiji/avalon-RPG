"""商城商品维护与订单查询，仅管理员可访问。"""

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Request

from avalon_contracts.api.game_results import MarketListingView, MarketSource
from avalon_contracts.api.market_admin import (
    SQLITE_MAX_INTEGER,
    ListingStatus,
    PriceChange,
    SystemListing,
)
from avalon_contracts.api.shop import (
    OrderSource,
    Product,
    ProductCreate,
    ProductStatus,
    ProductUpdate,
    ShopKind,
    ShopOrder,
)
from avalon_contracts.common import ApiResponse, Page

from . import tags
from .auth import admin_actor, container

router = APIRouter(prefix="/api/v1/admin/shop", tags=[tags.ADMIN])
Admin = Annotated[str, Depends(admin_actor)]
PageNumber = Annotated[int, Query(ge=1, le=1_000_000_000, description="页码，从 1 开始")]
PageSize = Annotated[int, Query(ge=1, le=100, description="每页记录数")]
PRODUCT_ID = r"^(world|box)-[1-9][0-9]{0,18}$"
ProductId = Annotated[
    str, Path(pattern=PRODUCT_ID, description="商品管理编号，如 world-1 或 box-2")
]


@router.get("/products", summary="查询商城商品")
async def products(
    request: Request,
    actor: Admin,
    page: PageNumber = 1,
    size: PageSize = 20,
    kind: Annotated[ShopKind | None, Query(description="world 世界币商品，box 副本礼盒")] = None,
    enabled: Annotated[
        bool | None, Query(description="按上架状态筛选，省略时包含已下架商品")
    ] = None,
) -> ApiResponse[Page[Product]]:
    return ApiResponse.success(
        await container(request).game_services.shop.products(page, size, kind, enabled)
    )


@router.post("/products", summary="新增世界币商品")
async def create_product(
    request: Request, actor: Admin, body: ProductCreate
) -> ApiResponse[Product]:
    return ApiResponse.success(await container(request).game_services.shop.create(body, actor))


@router.put("/products/{id}", summary="设置商品单价和库存")
async def update_product(
    id: ProductId, request: Request, actor: Admin, body: ProductUpdate
) -> ApiResponse[Product]:
    return ApiResponse.success(await container(request).game_services.shop.update(id, body, actor))


@router.patch("/products/{id}/status", summary="上架或下架商品")
async def set_product_status(
    id: ProductId, request: Request, actor: Admin, body: ProductStatus
) -> ApiResponse[Product]:
    return ApiResponse.success(
        await container(request).game_services.shop.set_status(id, body, actor)
    )


@router.delete("/products/{id}", summary="删除商品，保留历史订单")
async def delete_product(id: ProductId, request: Request, actor: Admin) -> ApiResponse[None]:
    await container(request).game_services.shop.delete(id, actor)
    return ApiResponse.success(None)


ListingId = Annotated[int, Path(ge=1, le=SQLITE_MAX_INTEGER, description="装备挂单编号")]
Seller = Annotated[str | None, Query(min_length=1, max_length=64, description="原卖家玩家编号")]


@router.get("/listings", summary="查询玩家与系统装备挂单")
async def listings(
    request: Request, actor: Admin, page: PageNumber = 1, size: PageSize = 20,
    source: Annotated[MarketSource | None, Query(description="player 玩家，system 系统")] = None,
    seller_openid: Seller = None,
    enabled: Annotated[bool | None, Query(description="上架状态，省略时含暂停挂单")] = None,
) -> ApiResponse[Page[MarketListingView]]:
    market = container(request).game_services.market
    return ApiResponse.success(await market.admin_list(page, size, source, seller_openid, enabled))


@router.post("/listings", summary="按已有装备编号上架系统商品")
async def create_listing(
    request: Request, actor: Admin, body: SystemListing
) -> ApiResponse[MarketListingView]:
    return ApiResponse.success(await container(request).game_services.market.create_system(body, actor))


@router.put("/listings/{id}", summary="调整挂单价格或系统装备库存")
async def update_listing(
    id: ListingId, request: Request, actor: Admin, body: PriceChange
) -> ApiResponse[MarketListingView]:
    market = container(request).game_services.market
    return ApiResponse.success(await market.change_price(
        id, body.unit_price, actor, stock=body.quantity, expected_stock=body.expected_quantity
    ))


@router.patch("/listings/{id}/status", summary="暂停或恢复装备挂单")
async def set_listing_status(
    id: ListingId, request: Request, actor: Admin, body: ListingStatus
) -> ApiResponse[MarketListingView]:
    return ApiResponse.success(await container(request).game_services.market.set_status(id, body.enabled, actor))


@router.delete("/listings/{id}", summary="强制下架并将剩余寄售装备退回原卖家")
async def delete_listing(id: ListingId, request: Request, actor: Admin) -> ApiResponse[MarketListingView]:
    return ApiResponse.success(await container(request).game_services.market.admin_cancel(id, actor))


@router.get("/orders", summary="按成交时间倒序查询商城订单")
async def orders(
    request: Request, actor: Admin, page: PageNumber = 1, size: PageSize = 20,
    openid: Annotated[str | None, Query(min_length=1, max_length=64, description="买家玩家编号")] = None,
    product_id: Annotated[str | None, Query(pattern=r"^((world|box)-)?[1-9][0-9]{0,18}$", description="挂单编号或历史商品编号")] = None,
    seller_openid: Seller = None,
    source: Annotated[OrderSource | None, Query(description="订单来源")] = None,
) -> ApiResponse[Page[ShopOrder]]:
    return ApiResponse.success(
        await container(request).game_services.shop.orders(page, size, openid, product_id, seller_openid, source)
    )
