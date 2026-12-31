from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from avalon_server.domains.adventure.overrides import RuntimeOverrides
    from avalon_server.domains.adventure.tower import TowerService
    from avalon_server.domains.economy.wallet import WalletService
    from avalon_server.domains.inventory.items import InventoryService
    from avalon_server.domains.inventory.props import PropService
    from avalon_server.domains.players.benefits import BenefitsService
    from avalon_server.domains.players.checkin import CheckinService
    from avalon_server.domains.players.context import GameContext
    from avalon_server.domains.players.service import PlayerService
    from avalon_server.infrastructure.unit_of_work import CoreUnitOfWork
from dataclasses import asdict
from typing import Any

from avalon_contracts.api.game import AdminAction, RequestBody
from avalon_contracts.errors import GameError
from avalon_server.application.validation import checked, error_limits, positive, slot_of
from avalon_server.domains.inventory.policies import FRAGMENT_NAME
from avalon_server.domains.players.policies import FEATURE_LABEL


class AdminCommands:
    def __init__(
        self,
        *,
        bag: InventoryService,
        checkin: CheckinService,
        context: GameContext,
        overrides: RuntimeOverrides,
        players: PlayerService,
        props: PropService,
        sponsor: BenefitsService,
        tower: TowerService,
        uow: CoreUnitOfWork,
        wallet: WalletService,
    ) -> None:
        self.bag = bag
        self.checkin = checkin
        self.context = context
        self.overrides = overrides
        self.players = players
        self.props = props
        self.sponsor = sponsor
        self.tower = tower
        self.uow = uow
        self.wallet = wallet

    async def _admin_one(self, openid: str, body: AdminAction) -> Any:
        (action, amount) = (body.action, body.quantity)
        resources = {
            "coins": (self.wallet.add_coins, self.wallet.remove_coins),
            "world_coins": (self.wallet.add_world_coins, self.wallet.remove_world_coins),
            "stamina": (self.players.grant_stamina, self.players.remove_stamina),
            "exp": (self.players.add_exp, self.players.remove_exp),
            "pity": (self.players.add_pity, self.players.remove_pity),
        }
        if action in resources:
            (add, remove) = resources[action]
            if body.remove_all:
                return checked(await remove(openid, None))
            if amount is None or amount == 0:
                raise GameError("bad_qty")
            result = await (add(openid, amount) if amount > 0 else remove(openid, -amount))
            if action == "stamina" and amount > 0:
                checked(result)
                return {"current": result.current, "gained": result.gained, "stamina_cap": result.stamina_cap}
            if isinstance(result, tuple):
                if not result[0]:
                    raise GameError(result[1] or "invalid")
                return {"current": result[2]}
            return checked(result)
        if action == "tower":
            if not await self.sponsor.add_tower_free(openid, positive(amount)):
                raise GameError("no_user")
            return {
                "bonus": await self.tower.tower_free_bonus(openid),
                "free_runs": self.tower.tuning.value("tower_free_runs"),
            }
        if action in ("item", "items"):
            name = body.name.strip()
            names = (
                [self.context.item_name(int(name)) if name.isdecimal() else name]
                if action == "item"
                else [self.context.item_name(i) for i in body.item_ids]
            )
            await self.sponsor.ensure_ordinary_items(names)
            return [
                checked(await self.bag.add_item(openid, name, positive(amount, 1)))
                for name in names
            ]
        if action == "remove_item":
            return checked(
                await self.bag.remove_item(
                    openid,
                    body.name,
                    None if body.remove_all else positive(amount),
                    body.enhance_level,
                )
            )
        if action == "destroy_equipped":
            return checked(await self.bag.destroy_equipped(openid, slot_of(body.slot or "")))
        if action == "prop":
            return checked(await self.props.grant_prop(openid, body.name, positive(amount, 1)))
        if action == "remove_prop":
            return checked(
                await self.props.remove_prop(
                    openid, body.name, None if body.remove_all else positive(amount)
                )
            )
        if action == "makeup":
            return checked(await self.checkin.makeup_checkin(openid, amount))
        if action == "force":
            if not await self.players.user_exists(openid):
                raise GameError("no_user")
            await (
                self.overrides.force_boss_hidden
                if body.enabled
                else self.overrides.clear_boss_hidden
            )(openid)
            return {"enabled": body.enabled}
        if action == "card":
            if body.kind is None:
                raise GameError("invalid")
            (ok, error, text) = await self.sponsor.grant_card(openid, body.kind)
            if not ok:
                raise GameError(error or "invalid")
            return {"text": text}
        if action == "gem_grant":
            return await self.sponsor.grant_gem(body.name, openid)
        if action == "gem":
            if not body.name or not body.features:
                raise GameError("invalid")
            flags = {key: key in body.features for key in FEATURE_LABEL}
            (ok, error, text) = await self.sponsor.grant_named_gem(openid, body.name, flags)
            if not ok:
                raise GameError(error or "invalid")
            return {"text": text}
        raise GameError("invalid")

    async def admin_action(self, body: AdminAction) -> dict:
        if body.action == "festival":
            if body.enabled:
                if body.name != FRAGMENT_NAME:
                    await self.sponsor.ensure_ordinary_items([body.name])
                await self.overrides.set_festival(body.name, positive(body.quantity))
            else:
                await self.overrides.clear_festival()
            return {"enabled": body.enabled, "name": body.name, "quantity": body.quantity}
        if body.action == "redeem_code":
            return asdict(
                checked(
                    await self.props.create_redeem_code(
                        body.name, positive(body.quantity, 1), self.props.easter_codes()
                    )
                )
            )
        if body.action == "remove_gem":
            (ok, error, text) = await self.sponsor.remove_named_gem(body.name)
            if not ok:
                raise GameError(error or "invalid")
            return {"text": text}
        if body.action in ("gem_create", "gem_update"):
            flags = {key: key in body.features for key in FEATURE_LABEL}
            if body.action == "gem_create":
                return await self.sponsor.create_gem(body.name, flags, actor="定制宝石")
            return await self.sponsor.update_gem(body.name, flags)
        if body.action == "gem_list":
            return {"gems": await self.sponsor.list_gems()}
        if body.all_players and body.action in ("force", "gem", "gem_grant"):
            raise GameError("invalid", "请指定玩家，不支持全服")
        targets = await self.players.list_user_qqs() if body.all_players else body.targets
        if not targets or (body.action in ("gem", "gem_grant") and len(targets) != 1):
            raise GameError("invalid", "请指定目标玩家")
        results = []
        # Profile user_id is editable by the player. Only an explicit openid identifies a target.
        for openid in dict.fromkeys(targets):
            try:
                async with self.uow.transaction():
                    result = await self._admin_one(openid, body)
                results.append({"openid": openid, "ok": True, "data": result})
            except GameError as exc:
                detail = {**exc.detail, **await error_limits(self.players, exc.code, openid)}
                results.append(
                    {
                        "openid": openid,
                        "ok": False,
                        "error": {"code": exc.code, "message": exc.message, "detail": detail},
                    }
                )
        return {"results": results}

    async def _handle_admin_users(
        self,
        key: str,
        openid: str,
        path: dict,
        query: dict,
        body: RequestBody | None,
        superuser: bool,
    ) -> Any:
        return await self.players.list_users()

    async def _handle_admin_action(
        self,
        key: str,
        openid: str,
        path: dict,
        query: dict,
        body: RequestBody | None,
        superuser: bool,
    ) -> Any:
        return await self.admin_action(body)

    def handlers(self):
        return {"admin_users": self._handle_admin_users, "admin_action": self._handle_admin_action}
