from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from avalon_server.domains.adventure.catalog import AdventureRules
    from avalon_server.domains.inventory.props import PropService
    from avalon_server.domains.players.benefits import BenefitsService
    from avalon_server.domains.players.context import GameContext
    from avalon_server.domains.players.service import PlayerService
    from avalon_server.domains.players.tuning import TuningPolicy
from typing import Any

from avalon_contracts.api.game import RequestBody
from avalon_contracts.errors import GameError
from avalon_server.application.validation import positive
from avalon_server.domains.rules.views import item_detail


class CatalogQueries:
    def __init__(
        self,
        *,
        catalog: AdventureRules,
        context: GameContext,
        players: PlayerService,
        props: PropService,
        sponsor: BenefitsService,
        tuning: TuningPolicy,
    ) -> None:
        self.catalog = catalog
        self.context = context
        self.players = players
        self.props = props
        self.sponsor = sponsor
        self.tuning = tuning

    async def _handle_dungeons(
        self,
        key: str,
        openid: str,
        path: dict,
        query: dict,
        body: RequestBody | None,
        superuser: bool,
    ) -> Any:
        kwargs = {"pity": await self.players.get_pity(openid)}
        gem = await self.sponsor.equipped_gem(openid)
        kwargs["gem_pity"] = bool(gem and gem.pity)
        result = (
            self.catalog.dungeon_list(**kwargs)
            if key == "dungeons"
            else self.catalog.dungeon_guide(positive(path["id"]), **kwargs)
        )
        if result is None:
            raise GameError("no_dungeon")
        return result

    async def _handle_item(
        self,
        key: str,
        openid: str,
        path: dict,
        query: dict,
        body: RequestBody | None,
        superuser: bool,
    ) -> Any:
        item_id = int(path["id"])
        if self.context.item(item_id) is None:
            raise GameError("no_item")
        return item_detail(self.context.rules(), item_id)

    async def _handle_set(
        self,
        key: str,
        openid: str,
        path: dict,
        query: dict,
        body: RequestBody | None,
        superuser: bool,
    ) -> Any:
        spec = self.context.rules().sets.get(path["name"])
        if spec is None:
            raise GameError("not_found")
        return {
            "set": spec,
            "items": [i for i in self.context.rules().items.values() if path["name"] in i.sets],
        }

    async def _handle_recipes(
        self,
        key: str,
        openid: str,
        path: dict,
        query: dict,
        body: RequestBody | None,
        superuser: bool,
    ) -> Any:
        return list(self.context.rules().recipes.values())

    async def _handle_prop_recipes(
        self,
        key: str,
        openid: str,
        path: dict,
        query: dict,
        body: RequestBody | None,
        superuser: bool,
    ) -> Any:
        return self.props.list_prop_recipes()

    async def _handle_shop(
        self,
        key: str,
        openid: str,
        path: dict,
        query: dict,
        body: RequestBody | None,
        superuser: bool,
    ) -> Any:
        boxes = []
        for d in self.catalog.sorted_dungeons():
            box = self.props.find_gift_box(d.name)
            if box is not None:
                boxes.append(
                    {
                        "id": d.id,
                        "name": box.name,
                        "dungeon": d.name,
                        "price": box.value,
                        "level": self.catalog.dungeon_unlock_level(d.id),
                    }
                )
        wallet = await self.players.get_panel(openid)
        world = [
            {"id": n, "name": name, "price": self.tuning.value("world_shop_price")}
            for (n, name) in enumerate(self.tuning.value("world_shop_items"), 1)
        ]
        exp = await self.props.shop_exp_status(openid)
        world.append({"id": len(world) + 1, "name": "副本经验加成", "price": exp["price"], "kind": "exp", **exp})
        return {"boxes": boxes, "world_coins": wallet.world_coins if wallet else 0, "world": world}

    def handlers(self):
        return {
            "dungeons": self._handle_dungeons,
            "dungeon_guide": self._handle_dungeons,
            "item": self._handle_item,
            "set": self._handle_set,
            "recipes": self._handle_recipes,
            "prop_recipes": self._handle_prop_recipes,
            "shop": self._handle_shop,
        }
