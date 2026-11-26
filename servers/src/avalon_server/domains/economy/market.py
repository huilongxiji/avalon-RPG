from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from avalon_server.domains.economy.wallet import WalletService
    from avalon_server.domains.inventory.equipment import EquipmentPolicy
    from avalon_server.domains.inventory.items import InventoryService
    from avalon_server.domains.players.context import GameContext
    from avalon_server.domains.players.state import PlayerState
    from avalon_server.domains.players.tuning import TuningPolicy
    from avalon_server.infrastructure.unit_of_work import CoreUnitOfWork
from collections.abc import Callable

from avalon_contracts.api.game_results import MarketListingView, MarketOpResult

from avalon_server.domains.common.transactions import Rollback
from avalon_server.domains.economy.repositories import MarketServiceRepository


def _bad(v: object) -> bool:
    return not isinstance(v, int) or isinstance(v, bool) or v <= 0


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

    async def list_market(self) -> list[MarketListingView]:
        rows = await self.repository.market_listing.filter(quantity__gt=0).order_by("id")
        return [
            MarketListingView(
                id=r.id,
                seller_openid=r.seller_id,
                name=self.context.item_name(r.item_id),
                quantity=r.quantity,
                unit_price=int(r.unit_price),
                enhance=r.enhance,
            )
            for r in rows
        ]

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
            if _bad(unit_price):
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
                if await self.repository.sponsor_gem.exists(name=name):
                    return MarketOpResult(ok=False, error="personal", name=name, enhance=enhance)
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
                    enhance=enhance,
                    fee=fee,
                    coins=coins,
                )
        except Rollback as rollback:
            return rollback.result

    async def buy_listing(
        self, buyer_openid: str, listing_id: int, quantity: int | None
    ) -> MarketOpResult:
        try:
            if _bad(listing_id):
                return MarketOpResult(ok=False, error="no_listing")
            async with self.uow.transaction():
                if not await self.repository.player.exists(openid=buyer_openid):
                    return MarketOpResult(ok=False, error="no_user")
                row = await self.repository.market_listing.get_or_none(id=listing_id)
                if row is None or row.quantity <= 0:
                    return MarketOpResult(ok=False, error="no_listing")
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
                paid = buy_qty * unit_price
                cap = self.price_cap(name, enhance)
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
                if int((await self.state.wallet(buyer_openid)).coins) < paid:
                    return MarketOpResult(
                        ok=False, error="no_coins", name=name, quantity=buy_qty, paid=paid
                    )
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
                await self.wallet.credit_coins(buyer_openid, -paid)
                await self.wallet.credit_coins(seller, paid - fee)
                if available == buy_qty:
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
                    seller_gain=paid - fee,
                    seller_openid=seller,
                    enhance=enhance,
                )
        except Rollback as rollback:
            return rollback.result

    async def cancel_listing(self, seller_openid: str, listing_id: int) -> MarketOpResult:
        if _bad(listing_id):
            return MarketOpResult(ok=False, error="no_listing")
        async with self.uow.transaction():
            row = await self.repository.market_listing.get_or_none(id=listing_id)
            if row is None or row.quantity <= 0:
                return MarketOpResult(ok=False, error="no_listing")
            if row.seller_id != seller_openid:
                return MarketOpResult(ok=False, error="not_seller", listing_id=listing_id)
            name = self.context.item_name(row.item_id)
            added = await self.bag.add_to_inventory(
                seller_openid, name, row.quantity, row.enhance, row.temper
            )
            if not added.ok:
                return MarketOpResult(
                    ok=False,
                    error=added.error,
                    listing_id=listing_id,
                    name=name,
                    quantity=row.quantity,
                    current=added.current,
                )
            await self.repository.delete(row)
            return MarketOpResult(
                ok=True,
                listing_id=listing_id,
                name=name,
                quantity=row.quantity,
                unit_price=int(row.unit_price),
                seller_openid=seller_openid,
                enhance=row.enhance,
            )
