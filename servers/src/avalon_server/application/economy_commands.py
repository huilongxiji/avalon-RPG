from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from avalon_server.domains.economy.market import MarketService
    from avalon_server.domains.inventory.props import PropService
    from avalon_server.domains.players.tuning import TuningPolicy
from dataclasses import asdict
from typing import Any

from avalon_contracts.api.game import RequestBody
from avalon_contracts.errors import GameError
from avalon_server.application.player_views import PlayerViews
from avalon_server.application.repositories import GameApplicationRepository
from avalon_server.application.validation import checked, positive


class EconomyCommands:
    def __init__(
        self,
        *,
        market: MarketService,
        props: PropService,
        repository: GameApplicationRepository,
        tuning: TuningPolicy,
        views: PlayerViews,
    ) -> None:
        self.market = market
        self.props = props
        self.repository = repository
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
        fn = self.props.buy_gift_box if body.kind == "box" else self.props.buy_world_prop
        return checked(await fn(openid, body.index, body.quantity))

    async def _handle_market(
        self,
        key: str,
        openid: str,
        path: dict,
        query: dict,
        body: RequestBody | None,
        superuser: bool,
    ) -> Any:
        rows = await self.market.list_market()
        if key == "market":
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
        result = next((row for row in rows if row.id == positive(path["id"])), None)
        if result is None:
            raise GameError("no_listing")
        listing = await self.repository.market_listing.get(id=result.id)
        return {
            **asdict(result),
            "temper": listing.temper,
            "equipment": await self.views.owned_item(result.name, result.enhance, listing.temper),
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
        return checked(await self.market.buy_listing(openid, positive(path["id"]), body.quantity))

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
            "shop_buy": self._handle_shop_buy,
            "market": self._handle_market,
            "market_detail": self._handle_market,
            "listing": self._handle_listing,
            "buy": self._handle_buy,
            "cancel": self._handle_cancel,
        }
