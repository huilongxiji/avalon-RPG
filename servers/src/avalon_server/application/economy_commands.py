from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from avalon_server.domains.economy.market import MarketService
    from avalon_server.domains.economy.shop import ShopService
    from avalon_server.domains.players.tuning import TuningPolicy
from dataclasses import asdict
from typing import Any

from avalon_contracts.api.game import RequestBody
from avalon_server.application.player_views import PlayerViews
from avalon_server.application.validation import checked, positive


class EconomyCommands:
    def __init__(
        self,
        *,
        market: MarketService,
        shop: ShopService,
        tuning: TuningPolicy,
        views: PlayerViews,
    ) -> None:
        self.market = market
        self.shop = shop
        self.tuning = tuning
        self.views = views

    async def _handle_shop_buy(
        self,
        key: str,
        openid: str,
        path: dict,
        query: dict,
        body: RequestBody | None,
        superuser: bool,
    ) -> Any:
        return await self.shop.buy(openid, body)

    async def _handle_market(
        self,
        key: str,
        openid: str,
        path: dict,
        query: dict,
        body: RequestBody | None,
        superuser: bool,
    ) -> Any:
        if key == "shop":
            return await self.shop.storefront(openid)
        if key == "market":
            mine = query.get("mine") == "true"
            rows = await self.market.list_market(openid if mine else None)
            return (
                {
                    "items": rows,
                    "rules": {
                        "fee_percent": self.tuning.value("market_fee_percent"),
                        "list_limit": self.tuning.value("market_list_limit"),
                    },
                }
                if query.get("with_rules") == "true"
                else rows
            )
        listing = await self.market.detail(positive(path["id"]))
        return {
            **asdict(listing),
            "equipment": await self.views.owned_item(listing.name, listing.enhance, listing.temper),
        }

    async def _handle_listing(
        self,
        key: str,
        openid: str,
        path: dict,
        query: dict,
        body: RequestBody | None,
        superuser: bool,
    ) -> Any:
        result = checked(
            await self.market.list_on_market(openid, body.index, body.quantity, body.unit_price)
        )
        return {
            **asdict(result),
            "week_used": await self.market.market_week_used(openid),
            "list_limit": self.market.tuning.value("market_list_limit"),
        }

    async def _handle_buy(
        self,
        key: str,
        openid: str,
        path: dict,
        query: dict,
        body: RequestBody | None,
        superuser: bool,
    ) -> Any:
        return checked(await self.shop.buy_listing(openid, positive(path["id"]), body.quantity))

    async def _handle_cancel(
        self,
        key: str,
        openid: str,
        path: dict,
        query: dict,
        body: RequestBody | None,
        superuser: bool,
    ) -> Any:
        return checked(await self.market.cancel_listing(openid, positive(path["id"])))

    def handlers(self):
        return {
            "shop": self._handle_market,
            "shop_buy": self._handle_shop_buy,
            "market": self._handle_market,
            "market_detail": self._handle_market,
            "listing": self._handle_listing,
            "buy": self._handle_buy,
            "cancel": self._handle_cancel,
        }
