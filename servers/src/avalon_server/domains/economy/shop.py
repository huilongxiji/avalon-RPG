"""将规则中的内置商品和独立销售设置合并为唯一的展示、管理及结算目录。"""

from __future__ import annotations

from dataclasses import asdict, replace

from avalon_contracts.api.game import ShopBuy
from avalon_contracts.api.game_results import BuyResult, MarketOpResult, WorldShopResult
from avalon_contracts.api.shop import (
    SQLITE_MAX_INTEGER,
    OrderSource,
    Product,
    ProductCreate,
    ProductStatus,
    ProductUpdate,
    ShopKind,
    ShopOrder,
)
from avalon_contracts.common import Page
from avalon_contracts.errors import GameError
from avalon_server.domains.adventure.catalog import AdventureRules
from avalon_server.domains.economy.market import MarketService
from avalon_server.domains.economy.repositories import ShopRepository
from avalon_server.domains.economy.wallet import WalletService
from avalon_server.domains.inventory.props import PropService
from avalon_server.domains.inventory.stock import WarehouseService
from avalon_server.domains.players.context import GameContext
from avalon_server.domains.players.state import PlayerState
from avalon_server.domains.players.tuning import TuningPolicy
from avalon_server.infrastructure.unit_of_work import CoreUnitOfWork


class ShopService:
    def __init__(
        self,
        *,
        market: MarketService,
        catalog: AdventureRules,
        context: GameContext,
        props: PropService,
        state: PlayerState,
        stock: WarehouseService,
        tuning: TuningPolicy,
        uow: CoreUnitOfWork,
        wallet: WalletService,
        repository: ShopRepository,
    ):
        self.market = market
        self.catalog = catalog
        self.context = context
        self.props = props
        self.state = state
        self.stock = stock
        self.tuning = tuning
        self.uow = uow
        self.wallet = wallet
        self.repository = repository

    async def _catalog(self) -> dict[str, Product]:
        rows = {row.id: row for row in await self.repository.products.all()}
        products = {}

        def add(
            kind: ShopKind,
            index: int,
            name: str,
            prop_id: int | None,
            default_price: int | None,
            level: int | None = None,
        ):
            code = f"{kind}-{index}"
            row = rows.get(code)
            if row and row.deleted:
                return
            override = row.price if row else None
            products[code] = Product(
                id=code,
                kind=kind,
                index=index,
                name=name,
                prop_id=prop_id,
                price=default_price if override is None else override,
                default_price=default_price,
                price_override=override,
                stock=row.stock if row else None,
                enabled=row.enabled if row else True,
                builtin=default_price is not None,
                level=level,
            )

        # 同一副本有多个礼盒时，沿用编号最小的道具，保持原购买编号。
        boxes = {}
        for prop in sorted(self.context.rules().props.values(), key=lambda p: p.id):
            if prop.effect == "equip":
                boxes.setdefault(prop.dungeon, prop)
        for dungeon in self.catalog.sorted_dungeons():
            box = boxes.get(dungeon.name)
            if box is not None:
                add(
                    "box",
                    dungeon.id,
                    box.name,
                    box.id,
                    box.value,
                    self.catalog.dungeon_unlock_level(dungeon.id),
                )

        for i, name in enumerate(self.tuning.value("world_shop_items"), 1):
            prop = self.context.prop_by_name(name)
            if prop is not None:
                add("world", i, name, prop.id, self.tuning.value("world_shop_price"))
        add("world", 3, "副本经验加成", None, self.tuning.value("world_shop_exp")["price"])
        for row in rows.values():
            if row.prop_id is not None and not row.deleted:
                prop = self.context.prop(row.prop_id)
                if prop is not None:
                    add("world", int(row.id.split("-")[1]), prop.name, prop.id, None)
        return products

    async def products(
        self, page: int, size: int, kind: ShopKind | None, enabled: bool | None
    ) -> Page[Product]:
        async with self.uow.transaction():
            entries = [
                item
                for item in (await self._catalog()).values()
                if (kind is None or item.kind == kind)
                and (enabled is None or item.enabled == enabled)
            ]
        entries.sort(key=lambda item: (item.kind, item.index))
        start = (page - 1) * size
        return Page(items=entries[start : start + size], total=len(entries), page=page, size=size)

    async def _audit(self, actor: str, action: str, before: Product | None, after: Product | None):
        await self.repository.audit.create(
            actor=actor,
            action=f"shop.{action}",
            detail={
                "before": before.model_dump() if before else None,
                "after": after.model_dump() if after else None,
            },
        )

    async def create(self, body: ProductCreate, actor: str) -> Product:
        async with self.uow.transaction():
            # 系统商城从生效规则发货，不读取或扣减管理员的个人仓库。
            prop = self.context.prop(body.prop_id)
            if prop is None:
                raise GameError("not_found", "道具编号不存在")
            for item in (await self._catalog()).values():
                if item.kind == "world" and (item.prop_id == prop.id or item.name == prop.name):
                    raise GameError("conflict", "世界币商城中已有此商品", product_id=item.id)
            index = await self.repository.next_world_index()
            if index > 1_000_000:
                raise GameError("conflict", "已达到商城商品编号上限")
            code = f"world-{index}"
            await self.repository.products.create(id=code, **body.model_dump())
            product = (await self._catalog())[code]
            await self._audit(actor, "create", None, product)
            return product

    async def _change(self, code: str, actor: str, action: str, **changes) -> Product:
        async with self.uow.transaction():
            before = (await self._catalog()).get(code)
            if before is None:
                raise GameError("not_found", "商品不存在")
            if "expected_stock" in changes and changes.pop("expected_stock") != before.stock:
                raise GameError("conflict", "库存已经变化，请刷新后再修改", stock=before.stock)
            if "price" in changes and changes["price"] is None and not before.builtin:
                raise GameError("invalid", "新增商品必须设置独立单价")
            await self.repository.products.update_or_create(id=code, defaults=changes)
            if changes.get("deleted"):
                await self._audit(actor, action, before, None)
                return before
            after = (await self._catalog())[code]
            await self._audit(actor, action, before, after)
            return after

    async def update(self, code: str, body: ProductUpdate, actor: str) -> Product:
        return await self._change(code, actor, "update", **body.model_dump(exclude_unset=True))

    async def set_status(self, code: str, body: ProductStatus, actor: str) -> Product:
        return await self._change(code, actor, "status", enabled=body.enabled)

    async def delete(self, code: str, actor: str) -> None:
        await self._change(code, actor, "delete", enabled=False, deleted=True)

    async def buy_listing(self, openid: str, listing_id: int, quantity: int | None) -> MarketOpResult:
        # 发货、扣款、原卖家结算和成交快照共享外层游戏命令的事务与幂等回执。
        async with self.uow.transaction():
            result = await self.market.buy_listing(openid, listing_id, quantity)
            if not result.ok:
                return result
            order = await self.repository.orders.create(
                openid=openid, product_id=str(listing_id), source=result.source,
                item_id=result.item_id, name=result.name, seller_openid=result.seller_openid,
                enhance=result.enhance, temper=result.temper, currency="coins",
                unit_price=result.unit_price, quantity=result.quantity, total_price=result.paid,
                fee=result.fee, seller_gain=result.seller_gain,
            )
            return replace(result, order_id=order.id)

    async def orders(
        self, page: int, size: int, openid: str | None, product_id: str | None,
        seller_openid: str | None, source: OrderSource | None,
    ) -> Page[ShopOrder]:
        async with self.uow.transaction():
            filters = dict(openid=openid, product_id=product_id, seller_openid=seller_openid, source=source)
            query = self.repository.orders.filter(**{k: v for k, v in filters.items() if v is not None})
            total = await query.count()
            records = await query.order_by("-id").offset((page - 1) * size).limit(size)
            return Page(items=[ShopOrder.model_validate(row) for row in records], total=total, page=page, size=size)

    async def storefront(self, openid: str) -> dict:
        # 玩家命令统一在 GameApplication 的事务内执行，目录和结算读取同一规则。
        boxes, world = [], []
        for item in (await self._catalog()).values():
            if not item.enabled:
                continue
            entry = {
                "id": item.index,
                "name": item.name,
                "price": item.price,
                "product_id": item.id,
                "stock": item.stock,
            }
            if item.kind == "box":
                boxes.append(
                    {**entry, "dungeon": self.catalog.dungeon(item.index).name, "level": item.level}
                )
            elif item.prop_id is None:
                world.append({**await self.props.shop_exp_status(openid), **entry, "kind": "exp"})
            else:
                world.append(entry)
        world.sort(key=lambda row: row["id"])
        balance = 0
        if await self.state.get_player(openid):
            balance = (await self.state.wallet(openid)).world_coins
        return {"boxes": boxes, "world": world, "world_coins": balance}

    async def buy(self, openid: str, body: ShopBuy) -> dict:
        # 扣库存、扣币、发放与订单必须同成同败，外层玩家命令同时提交幂等回执和流水。
        async with self.uow.transaction():
            product = (await self._catalog()).get(f"{body.kind}-{body.index}")
            if product is None or not product.enabled:
                if body.kind == "box":
                    raise GameError("no_box" if self.catalog.dungeon(body.index) else "no_dungeon")
                raise GameError("bad_index", "当前商品不存在或已下架")
            player = await self.state.get_player(openid)
            if not player:
                raise GameError("no_user")
            if product.level is not None and player.level < product.level:
                raise GameError(
                    "level", name=str(product.level), level=player.level, required=product.level
                )
            if product.price < 0:
                raise GameError("no_price", name=product.name)
            qty = body.quantity
            cost = product.price * qty
            if cost > SQLITE_MAX_INTEGER:
                raise GameError("invalid", "订单总价超出整数存储范围，请减少购买数量")
            if product.stock is not None and not await self.repository.take_stock(product.id, qty):
                raise GameError("conflict", "商品库存不足", stock=product.stock, name=product.name)
            currency = "coins" if product.kind == "box" else "world_coins"
            balance = getattr(await self.state.wallet(openid), currency)
            exp = None
            if product.prop_id is None:
                exp = await self.props.shop_exp_status(openid)
                exp["price"] = product.price
                if exp["bought"] + qty > exp["limit"]:
                    raise GameError("limit", name=product.name, kind="exp", quantity=qty, **exp)
            if balance < cost:
                label = "代币" if currency == "coins" else "世界币"
                raise GameError(
                    "no_coins",
                    f"{label}不足",
                    name=product.name,
                    cost=cost,
                    quantity=qty,
                    **{currency: balance},
                    **({"kind": "exp", **exp} if exp else {}),
                )
            debit = (
                self.wallet.credit_coins
                if product.kind == "box"
                else self.wallet.credit_world_coins
            )
            remaining = await debit(openid, -cost) if cost else balance
            if exp is not None:
                bought = exp["bought"] + qty
                await self.repository.exp.update_or_create(
                    player_id=openid, defaults={"bought": bought}
                )
                receipt = WorldShopResult(
                    ok=True,
                    name=product.name,
                    kind="exp",
                    quantity=qty,
                    cost=cost,
                    world_coins=remaining,
                    bought=bought,
                    limit=exp["limit"],
                    level=exp["level"],
                    levels=exp["levels"],
                    exp_pct=bought * exp["pct"],
                )
            else:
                total = await self.stock.add_warehouse(openid, product.prop_id, qty)
                result_type = BuyResult if product.kind == "box" else WorldShopResult
                receipt = result_type(
                    ok=True, name=product.name, quantity=total, cost=cost, **{currency: remaining}
                )
            order = await self.repository.orders.create(
                openid=openid,
                product_id=product.id, source="catalog",
                name=product.name,
                currency=currency,
                unit_price=product.price,
                quantity=qty,
                total_price=cost,
            )
            return {
                **asdict(receipt),
                "order_id": order.id,
                "product_id": product.id,
                "purchased_quantity": qty,
                "stock": None if product.stock is None else product.stock - qty,
            }
