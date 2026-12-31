from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict
from datetime import timezone
from typing import TYPE_CHECKING

from avalon_contracts.api.game_results import MarketListingView, MarketOpResult, MarketSource
from avalon_contracts.api.market_admin import SQLITE_MAX_INTEGER, SystemListing
from avalon_contracts.common import Page
from avalon_contracts.errors import GameError
from avalon_server.domains.common.constants import EQUIP_SLOTS
from avalon_server.domains.common.transactions import Rollback
from avalon_server.domains.economy.repositories import MarketServiceRepository

if TYPE_CHECKING:
    from avalon_server.domains.economy.wallet import WalletService
    from avalon_server.domains.inventory.equipment import EquipmentPolicy
    from avalon_server.domains.inventory.items import InventoryService
    from avalon_server.domains.players.context import GameContext
    from avalon_server.domains.players.state import PlayerState
    from avalon_server.domains.players.tuning import TuningPolicy
    from avalon_server.infrastructure.models.game import MarketListing
    from avalon_server.infrastructure.unit_of_work import CoreUnitOfWork


def _bad(v: object) -> bool:
    return not isinstance(v, int) or isinstance(v, bool) or v <= 0


def _check_total(unit_price: int, quantity: int) -> None:
    if not 0 <= unit_price <= SQLITE_MAX_INTEGER or unit_price * quantity > SQLITE_MAX_INTEGER:
        raise GameError("invalid", "单价必须非负且挂单总额不能超出数据库整数范围")


class MarketService:
    """在同一事务内处理市场挂单、税费、购买和撤单。"""

    def __init__(
        self,
        *,
        bag: InventoryService,
        context: GameContext,
        equipment: EquipmentPolicy,
        state: PlayerState,
        tuning: TuningPolicy,
        uow: CoreUnitOfWork,
        wallet: WalletService,
        repository: MarketServiceRepository,
    ) -> None:
        self.bag = bag
        self.context = context
        self.equipment = equipment
        self.state = state
        self.tuning = tuning
        self.uow = uow
        self.wallet = wallet
        self.repository = repository

    def market_fee(self, gross: int) -> int:
        return min(
            gross,
            int(
                self.tuning.formula(
                    "market_fee", gross=gross, percent=self.tuning.value("market_fee_percent")
                )
            ),
        )

    def _week_key(self) -> str:
        iso = self.context.today().isocalendar()
        return f"{iso.year}-W{iso.week:02d}"

    def price_cap(self, name: str, enhance: int) -> int | None:
        found = self.context.item_by_name(name)
        if found is None:
            return None
        return max(0, found.price) * self.tuning.value(
            "market_price_cap_ratio"
        ) + self.equipment.enhance_total_cost(max(0, int(enhance)))

    def min_price(self, name: str, enhance: int) -> int:
        found = self.context.item_by_name(name)
        return self.equipment.market_min_price(found.price if found else 0, enhance)

    async def market_week_used(self, openid: str) -> int:
        row = await self.repository.market_weekly.get_or_none(
            player_id=openid, week=self._week_key()
        )
        return row.used if row else 0

    def _view(self, row: MarketListing) -> MarketListingView:
        return MarketListingView(
            id=row.id,
            source="system" if row.seller_id is None else "player",
            seller_openid=row.seller_id,
            item_id=row.item_id,
            name=self.context.item_name(row.item_id),
            quantity=row.quantity,
            unit_price=int(row.unit_price),
            enhance=row.enhance,
            temper=row.temper,
            enabled=row.enabled,
            created_at=row.created_at.astimezone(timezone.utc),
        )

    async def _item_error(
        self, item_id: int, *, reserved: set[int | str] | None = None
    ) -> str | None:
        item = self.context.item(item_id)
        if item is None or not item.name or self.context.item_by_name(item.name) is not item:
            return "no_item"
        if item.slot not in EQUIP_SLOTS:
            return "no_equip"
        # 兼容历史定制宝石用名称登记、后续补齐 item_id 的记录。
        if item.sponsor:
            return "personal"
        if reserved is not None:
            return "personal" if item_id in reserved or item.name in reserved else None
        if await self.repository.sponsor_gem.exists(
            item_id=item_id
        ) or await self.repository.sponsor_gem.exists(name=item.name):
            return "personal"
        return None

    async def _listing(self, listing_id: int) -> MarketListing | None:
        if _bad(listing_id) or listing_id > SQLITE_MAX_INTEGER:
            return None
        return await self.repository.market_listing.get_or_none(id=listing_id)

    async def _admin_listing(self, listing_id: int) -> MarketListing:
        row = await self._listing(listing_id)
        if row is None:
            raise GameError("not_found", "挂单不存在或已删除")
        return row

    async def detail(self, listing_id: int) -> MarketListingView:
        row = await self._listing(listing_id)
        if (
            row is None
            or not row.enabled
            or row.quantity <= 0
            or await self._item_error(row.item_id)
        ):
            raise GameError("no_listing")
        return self._view(row)

    async def list_market(self, seller_openid: str | None = None) -> list[MarketListingView]:
        query = self.repository.market_listing.filter(quantity__gt=0)
        if seller_openid is None:
            query = query.filter(enabled=True)
        else:
            query = query.filter(seller_id=seller_openid)
        rows = await query.order_by("id")
        if not rows:
            return []
        # 旧寄售记录或改过部位的装备同样按当前规则检查。批量取定制宝石避免逐条查库。
        gems = await self.repository.sponsor_gem.all().values_list("item_id", "name")
        reserved = {key for pair in gems for key in pair if key is not None}
        return [
            self._view(row)
            for row in rows
            if not await self._item_error(row.item_id, reserved=reserved)
        ]

    async def admin_list(
        self,
        page: int,
        size: int,
        source: MarketSource | None,
        seller_openid: str | None,
        enabled: bool | None = None,
    ) -> Page[MarketListingView]:
        async with self.uow.transaction():
            query = self.repository.market_listing.all()
            if source is not None:
                query = query.filter(seller_id__isnull=source == "system")
            if seller_openid is not None:
                query = query.filter(seller_id=seller_openid)
            if enabled is not None:
                query = query.filter(enabled=enabled)
            total = await query.count()
            rows = await query.order_by("-id").offset((page - 1) * size).limit(size)
            return Page(items=[self._view(row) for row in rows], total=total, page=page, size=size)

    async def _audit(
        self, actor: str, action: str, listing: MarketListingView, **changes: int
    ) -> None:
        await self.repository.audit.create(
            actor=actor,
            action=f"market.{action}",
            detail={**asdict(listing), "created_at": listing.created_at.isoformat(), **changes},
        )

    async def create_system(self, body: SystemListing, actor: str) -> MarketListingView:
        async with self.uow.transaction():
            error = await self._item_error(body.item_id)
            if error == "no_item":
                raise GameError("not_found", "装备编号不存在")
            if error:
                raise GameError(error)
            _check_total(body.unit_price, body.quantity)
            row = await self.repository.market_listing.create(
                seller_id=None,
                item_id=body.item_id,
                quantity=body.quantity,
                unit_price=body.unit_price,
                enabled=body.enabled,
            )
            listing = self._view(row)
            await self._audit(actor, "create", listing)
            return listing

    async def change_price(
        self,
        listing_id: int,
        unit_price: int,
        actor: str,
        *,
        stock: int | None = None,
        expected_stock: int | None = None,
    ) -> MarketListingView:
        async with self.uow.transaction():
            row = await self._admin_listing(listing_id)
            if error := await self._item_error(row.item_id):
                raise GameError(error)
            if expected_stock is not None and expected_stock != row.quantity:
                raise GameError("conflict", "库存已变化，请刷新挂单后重试", quantity=row.quantity)
            previous_stock = row.quantity
            if stock is not None:
                if row.seller_id is not None:
                    raise GameError("invalid", "玩家挂单数量由实际寄售的装备决定，不能调整库存")
                row.quantity = stock
            _check_total(unit_price, row.quantity)
            previous = row.unit_price
            row.unit_price = unit_price
            await self.repository.save(row, update_fields=["unit_price", "quantity"])
            listing = self._view(row)
            await self._audit(
                actor,
                "price",
                listing,
                previous_unit_price=previous,
                previous_quantity=previous_stock,
            )
            return listing

    async def set_status(self, listing_id: int, enabled: bool, actor: str) -> MarketListingView:
        async with self.uow.transaction():
            row = await self._admin_listing(listing_id)
            if enabled and (error := await self._item_error(row.item_id)):
                raise GameError(error)
            previous = row.enabled
            row.enabled = enabled
            await self.repository.save(row, update_fields=["enabled"])
            listing = self._view(row)
            await self._audit(actor, "status", listing, previous_enabled=previous)
            return listing

    async def admin_cancel(self, listing_id: int, actor: str) -> MarketListingView:
        async with self.uow.transaction():
            row = await self._admin_listing(listing_id)
            listing = self._view(row)
            result = await self._withdraw(row)
            if not result.ok:
                reason = {
                    "kinds_full": "原卖家背包已满",
                    "stack_full": "原卖家背包内该装备将超过堆叠上限",
                }.get(result.error, "无法将装备退还原卖家")
                raise GameError("conflict", f"{reason}，已保留挂单", reason=result.error)
            await self._audit(actor, "cancel", listing)
            return listing

    async def list_on_market(
        self,
        seller_openid: str,
        index: int,
        quantity: int,
        unit_price: int,
        min_price_of: Callable[[str, int], int] | None = None,
    ) -> MarketOpResult:
        min_price_of = min_price_of or self.min_price
        try:
            if _bad(index):
                return MarketOpResult(ok=False, error="no_item")
            if _bad(quantity):
                return MarketOpResult(ok=False, error="bad_qty")
            if _bad(unit_price) or unit_price * quantity > SQLITE_MAX_INTEGER:
                return MarketOpResult(ok=False, error="bad_price")
            async with self.uow.transaction():
                if not await self.repository.player.exists(openid=seller_openid):
                    return MarketOpResult(ok=False, error="no_user")
                r = await self.bag.picked_slot(seller_openid, index)
                if r is None:
                    return MarketOpResult(ok=False, error="no_item")
                (name, enhance, temper) = (self.context.item_name(r.item_id), r.enhance, r.temper)
                if r.quantity < quantity:
                    return MarketOpResult(
                        ok=False,
                        error="not_enough",
                        name=name,
                        quantity=r.quantity,
                        enhance=enhance,
                    )
                if error := await self._item_error(r.item_id):
                    return MarketOpResult(ok=False, error=error, name=name, enhance=enhance)
                floor = int(min_price_of(name, enhance))
                if floor < 0:
                    return MarketOpResult(ok=False, error="bad_price", name=name, enhance=enhance)
                if unit_price < floor:
                    return MarketOpResult(
                        ok=False,
                        error="low_price",
                        name=name,
                        quantity=quantity,
                        unit_price=floor,
                        enhance=enhance,
                    )
                week = await self.repository.market_weekly.get_or_none(
                    player_id=seller_openid, week=self._week_key()
                )
                if (week.used if week else 0) >= self.tuning.value("market_list_limit"):
                    return MarketOpResult(
                        ok=False,
                        error="week_full",
                        name=name,
                        quantity=quantity,
                        unit_price=unit_price,
                        enhance=enhance,
                    )
                fee = self.market_fee(unit_price * quantity)
                balance = int((await self.state.wallet(seller_openid)).coins)
                if balance < fee:
                    return MarketOpResult(
                        ok=False,
                        error="no_coins",
                        name=name,
                        quantity=quantity,
                        unit_price=unit_price,
                        enhance=enhance,
                        paid=fee,
                    )
                coins = await self.wallet.credit_coins(seller_openid, -fee)
                if week is None:
                    await self.repository.market_weekly.create(
                        player_id=seller_openid, week=self._week_key(), used=1
                    )
                else:
                    week.used += 1
                    await self.repository.save(week, update_fields=["used"])
                (error, _) = await self.bag.take_from_inventory(
                    seller_openid, name, quantity, enhance, temper
                )
                if error:
                    raise Rollback(
                        MarketOpResult(
                            ok=False, error=error, name=name, quantity=r.quantity, enhance=enhance
                        )
                    )
                listing = await self.repository.market_listing.create(
                    seller_id=seller_openid,
                    item_id=r.item_id,
                    quantity=quantity,
                    unit_price=unit_price,
                    enhance=enhance,
                    temper=temper,
                )
                return MarketOpResult(
                    ok=True,
                    listing_id=listing.id,
                    name=name,
                    quantity=quantity,
                    unit_price=unit_price,
                    seller_openid=seller_openid,
                    item_id=r.item_id,
                    enhance=enhance,
                    temper=temper,
                    fee=fee,
                    coins=coins,
                )
        except Rollback as rollback:
            return rollback.result

    async def buy_listing(
        self, buyer_openid: str, listing_id: int, quantity: int | None
    ) -> MarketOpResult:
        try:
            async with self.uow.transaction():
                if not await self.repository.player.exists(openid=buyer_openid):
                    return MarketOpResult(ok=False, error="no_user")
                row = await self._listing(listing_id)
                if row is None or not row.enabled or row.quantity <= 0:
                    return MarketOpResult(ok=False, error="no_listing")
                if error := await self._item_error(row.item_id):
                    return MarketOpResult(ok=False, error=error, listing_id=listing_id)
                seller = row.seller_id
                (name, available, unit_price, enhance) = (
                    self.context.item_name(row.item_id),
                    row.quantity,
                    int(row.unit_price),
                    row.enhance,
                )
                if seller == buyer_openid:
                    return MarketOpResult(
                        ok=False, error="own_listing", listing_id=listing_id, name=name
                    )
                buy_qty = available if quantity is None else quantity
                if _bad(buy_qty):
                    return MarketOpResult(ok=False, error="bad_qty", name=name)
                if buy_qty > available:
                    return MarketOpResult(
                        ok=False,
                        error="not_enough",
                        listing_id=listing_id,
                        name=name,
                        quantity=available,
                    )
                _check_total(unit_price, buy_qty)
                paid = buy_qty * unit_price
                balance = int((await self.state.wallet(buyer_openid)).coins)
                if balance < paid:
                    return MarketOpResult(
                        ok=False, error="no_coins", name=name, quantity=buy_qty, paid=paid
                    )
                cap = self.price_cap(name, enhance) if seller is not None else None
                fee = (
                    min(
                        paid,
                        int(
                            self.tuning.formula(
                                "market_fee",
                                gross=paid,
                                percent=self.tuning.value("market_extra_fee_percent"),
                            )
                        ),
                    )
                    if cap is not None and unit_price > cap
                    else 0
                )
                gain = paid - fee if seller is not None else 0
                if gain and (await self.state.wallet(seller)).coins + gain > SQLITE_MAX_INTEGER:
                    raise GameError("conflict", "本次交易将超出卖家的代币余额上限")
                added = await self.bag.add_to_inventory(
                    buyer_openid, name, buy_qty, enhance, row.temper
                )
                if not added.ok:
                    raise Rollback(
                        MarketOpResult(
                            ok=False,
                            error=added.error,
                            name=name,
                            quantity=buy_qty,
                            current=added.current,
                            enhance=enhance,
                        )
                    )
                if paid:
                    balance = await self.wallet.credit_coins(buyer_openid, -paid)
                if gain:
                    await self.wallet.credit_coins(seller, gain)
                # 系统商品售罄后隐藏，保留同一编号以便补货。玩家寄售结束后移除。
                if available == buy_qty and seller is not None:
                    await self.repository.delete(row)
                else:
                    row.quantity = available - buy_qty
                    await self.repository.save(row, update_fields=["quantity"])
                return MarketOpResult(
                    ok=True,
                    listing_id=listing_id,
                    name=name,
                    quantity=buy_qty,
                    unit_price=unit_price,
                    paid=paid,
                    fee=fee,
                    source="system" if seller is None else "player",
                    item_id=row.item_id,
                    seller_gain=gain,
                    seller_openid=seller,
                    enhance=enhance,
                    temper=row.temper,
                    coins=balance,
                    current=available - buy_qty,
                )
        except Rollback as rollback:
            return rollback.result

    async def cancel_listing(self, seller_openid: str, listing_id: int) -> MarketOpResult:
        async with self.uow.transaction():
            row = await self._listing(listing_id)
            if row is None:
                return MarketOpResult(ok=False, error="no_listing")
            if row.seller_id is None or row.seller_id != seller_openid:
                return MarketOpResult(ok=False, error="not_seller", listing_id=listing_id)
            return await self._withdraw(row)

    async def _withdraw(self, row: MarketListing) -> MarketOpResult:
        """必须在挂单事务内执行。返还对象只取自寄售记录，系统库存直接删除。"""
        name = self.context.item_name(row.item_id)
        if row.seller_id is not None:
            item = self.context.item_by_name(name)
            if item is None or item.id != row.item_id:
                return MarketOpResult(ok=False, error="no_item", listing_id=row.id)
            added = await self.bag.add_to_inventory(
                row.seller_id, name, row.quantity, row.enhance, row.temper
            )
            if not added.ok:
                return MarketOpResult(
                    ok=False,
                    error=added.error,
                    listing_id=row.id,
                    name=name,
                    quantity=row.quantity,
                    current=added.current,
                )
        await self.repository.delete(row)
        return MarketOpResult(
            ok=True,
            listing_id=row.id,
            source="system" if row.seller_id is None else "player",
            item_id=row.item_id,
            name=name,
            quantity=row.quantity,
            unit_price=int(row.unit_price),
            seller_openid=row.seller_id,
            enhance=row.enhance,
            temper=row.temper,
        )
