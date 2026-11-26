from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from avalon_server.domains.adventure.dungeon import DungeonService
    from avalon_server.domains.inventory.enhancement import EnhancementService
    from avalon_server.domains.inventory.equipment import EquipmentPolicy
    from avalon_server.domains.inventory.items import InventoryService
    from avalon_server.domains.inventory.props import PropService
    from avalon_server.domains.players.context import GameContext
    from avalon_server.domains.players.service import PlayerService
    from avalon_server.domains.players.tuning import TuningPolicy
from dataclasses import asdict
from typing import Any

from avalon_contracts.api.game import RequestBody
from avalon_contracts.errors import GameError

from avalon_server.application.player_views import PlayerViews
from avalon_server.application.validation import checked, positive, slot_of


class InventoryCommands:
    def __init__(
        self,
        *,
        bag: InventoryService,
        context: GameContext,
        dungeon: DungeonService,
        enhance: EnhancementService,
        equipment: EquipmentPolicy,
        players: PlayerService,
        props: PropService,
        tuning: TuningPolicy,
        views: PlayerViews,
    ) -> None:
        self.bag = bag
        self.context = context
        self.dungeon = dungeon
        self.enhance = enhance
        self.equipment = equipment
        self.players = players
        self.props = props
        self.tuning = tuning
        self.views = views

    async def _handle_bag(
        self,
        key: str,
        openid: str,
        path: dict,
        query: dict,
        body: RequestBody | None,
        superuser: bool,
    ) -> Any:
        if key == "sort" and await self.bag.sort_inventory(openid) is None:
            raise GameError("no_user")
        return await self.views.inventory(openid)

    async def _handle_bag_detail(
        self,
        key: str,
        openid: str,
        path: dict,
        query: dict,
        body: RequestBody | None,
        superuser: bool,
    ) -> Any:
        row = await self.bag.inventory_at(openid, positive(path["index"]))
        if row is None:
            raise GameError("no_item")
        return {**await self.views.owned_item(row[0], row[2], row[3]), "quantity": row[1]}

    async def _handle_equipped(
        self,
        key: str,
        openid: str,
        path: dict,
        query: dict,
        body: RequestBody | None,
        superuser: bool,
    ) -> Any:
        row = await self.bag.get_equipped(openid, slot_of(path["slot"]))
        if row is None:
            raise GameError("empty")
        return await self.views.owned_item(*row)

    async def _handle_equip(
        self,
        key: str,
        openid: str,
        path: dict,
        query: dict,
        body: RequestBody | None,
        superuser: bool,
    ) -> Any:
        row = await self.bag.inventory_at(openid, body.index)
        if row is None:
            raise GameError("no_item")
        (name, _, level, temper) = row
        return checked(
            await self.bag.equip_item(openid, self.context.item_slot(name), name, level, temper)
        )

    async def _handle_unequip(
        self,
        key: str,
        openid: str,
        path: dict,
        query: dict,
        body: RequestBody | None,
        superuser: bool,
    ) -> Any:
        return checked(await self.bag.unequip_slot(openid, body.slot))

    async def _handle_enhance_preview(
        self,
        key: str,
        openid: str,
        path: dict,
        query: dict,
        body: RequestBody | None,
        superuser: bool,
    ) -> Any:
        result = await self.enhance.enhance_preview(openid, slot_of(query.get("slot", "")))
        if result is None:
            raise GameError("empty")
        return result

    async def _handle_enhance(
        self,
        key: str,
        openid: str,
        path: dict,
        query: dict,
        body: RequestBody | None,
        superuser: bool,
    ) -> Any:
        preview = await self.enhance.enhance_preview(openid, body.slot)
        if preview is not None and (
            body.expected_level is not None
            and preview.level != body.expected_level
            or (body.expected_name is not None and preview.name != body.expected_name)
        ):
            raise GameError("conflict", "装备或强化等级已变化，请重新确认")
        if (
            preview is not None
            and (preview.level >= 10 or preview.chance < 1)
            and (body.target is None)
            and (not body.confirmed or body.expected_level is None or body.expected_name is None)
        ):
            raise GameError("confirm", "请确认本次强化", **asdict(preview))
        return checked(await self.enhance.enhance(openid, body.slot, body.target))

    async def _handle_temper(
        self,
        key: str,
        openid: str,
        path: dict,
        query: dict,
        body: RequestBody | None,
        superuser: bool,
    ) -> Any:
        (result, plan) = await self.enhance.temper(openid, body.slot)
        return {
            **asdict(checked(result)),
            "plan": plan,
            "temper_cap": self.tuning.value("temper_cap_pct"),
        }

    async def _handle_sell(
        self,
        key: str,
        openid: str,
        path: dict,
        query: dict,
        body: RequestBody | None,
        superuser: bool,
    ) -> Any:
        result = checked(await self.bag.sell(openid, body.index, body.quantity))
        item = self.context.item_by_name(result.name)
        return {
            **asdict(result),
            "price": item.price if item else 0,
            "refund": self.equipment.enhance_refund(result.enhance),
        }

    async def _handle_sell_many(
        self,
        key: str,
        openid: str,
        path: dict,
        query: dict,
        body: RequestBody | None,
        superuser: bool,
    ) -> Any:
        return checked(await self.bag.sell_many(openid, body.indices))

    async def _handle_decompose(
        self,
        key: str,
        openid: str,
        path: dict,
        query: dict,
        body: RequestBody | None,
        superuser: bool,
    ) -> Any:
        return checked(await self.bag.decompose_inventory_at(openid, body.index, body.quantity))

    async def _handle_craft(
        self,
        key: str,
        openid: str,
        path: dict,
        query: dict,
        body: RequestBody | None,
        superuser: bool,
    ) -> Any:
        result = checked(await self.bag.craft_recipe(openid, body.recipe_id))
        return {
            **asdict(result),
            "inputs": [i.model_dump() for i in self.context.rules().recipes[body.recipe_id].inputs],
        }

    async def _handle_expand(
        self,
        key: str,
        openid: str,
        path: dict,
        query: dict,
        body: RequestBody | None,
        superuser: bool,
    ) -> Any:
        return checked(await self.bag.expand_bag_at(openid, body.index))

    async def _handle_warehouse(
        self,
        key: str,
        openid: str,
        path: dict,
        query: dict,
        body: RequestBody | None,
        superuser: bool,
    ) -> Any:
        if not await self.players.user_exists(openid):
            raise GameError("no_user")
        return await self.props.list_warehouse(openid)

    async def _handle_prop_use(
        self,
        key: str,
        openid: str,
        path: dict,
        query: dict,
        body: RequestBody | None,
        superuser: bool,
    ) -> Any:
        effect = await self.props.prop_effect(openid, body.key)
        (quantity, choice) = (body.quantity, body.choice)
        if body.argument is not None:
            if body.argument.isdigit() and effect not in (
                "boss_choice",
                "dungeon_lure",
                "dungeon_cross",
            ):
                (quantity, choice) = (positive(body.argument), "")
                if quantity > 1000000:
                    raise GameError("bad_qty")
            else:
                (quantity, choice) = (1, body.argument)
        result = checked(await self.props.use_prop(openid, body.key, quantity, choice))
        battle = (
            checked(await self.dungeon.cross_challenge(openid, choice))
            if effect == "dungeon_cross"
            else None
        )
        return {**asdict(result), "battle": battle}

    async def _handle_prop_craft(
        self,
        key: str,
        openid: str,
        path: dict,
        query: dict,
        body: RequestBody | None,
        superuser: bool,
    ) -> Any:
        return checked(await self.props.craft_prop(openid, body.name, body.quantity))

    async def _handle_redeem(
        self,
        key: str,
        openid: str,
        path: dict,
        query: dict,
        body: RequestBody | None,
        superuser: bool,
    ) -> Any:
        return checked(await self.props.redeem_code(openid, body.code, self.props.easter_codes()))

    def handlers(self):
        return {
            "bag": self._handle_bag,
            "sort": self._handle_bag,
            "bag_detail": self._handle_bag_detail,
            "equipped": self._handle_equipped,
            "equip": self._handle_equip,
            "unequip": self._handle_unequip,
            "enhance_preview": self._handle_enhance_preview,
            "enhance": self._handle_enhance,
            "temper": self._handle_temper,
            "sell": self._handle_sell,
            "sell_many": self._handle_sell_many,
            "decompose": self._handle_decompose,
            "craft": self._handle_craft,
            "expand": self._handle_expand,
            "warehouse": self._handle_warehouse,
            "prop_use": self._handle_prop_use,
            "prop_craft": self._handle_prop_craft,
            "redeem": self._handle_redeem,
        }
