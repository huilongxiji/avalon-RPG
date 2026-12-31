"""按功能分组的接口方法。每个方法对应后端一条接口，路径参数按位置传，请求体按关键字传：

    me = client.player(openid)
    await me.bag.enhance(slot="weapon", target=10)
    await me.market.buy(12, quantity=3)
"""

from __future__ import annotations

from typing import Any

from ._contracts.game import BY_KEY


def op(key: str, *path_names: str):
    """把一条接口变成方法；方法的 key 属性是接口名（测试据此核对是否覆盖了全部接口）。"""

    async def method(self, *args: Any, query: dict | None = None, request_id: str | None = None,
                     **body: Any) -> Any:
        if len(args) != len(path_names):
            raise TypeError(f"{key} 需要 {len(path_names)} 个位置参数：{'、'.join(path_names) or '无'}")
        return await self._player.call(key, path=dict(zip(path_names, args, strict=True)), body=body or None,
                                       query=query, request_id=request_id)

    method.key = key
    method.__doc__ = BY_KEY[key].title
    return method


class Resource:
    def __init__(self, player) -> None:
        self._player = player


class Role(Resource):
    panel = op("panel")
    profile = op("profile")
    sync_profile = op("profile_sync")
    checkin = op("checkin")
    makeup = op("makeup")


class Bag(Resource):
    list = op("bag")
    detail = op("bag_detail", "index")
    equipped = op("equipped", "slot")
    sort = op("sort")
    equip = op("equip")
    unequip = op("unequip")
    enhance_preview = op("enhance_preview")
    enhance = op("enhance")
    temper = op("temper")
    sell = op("sell")
    sell_many = op("sell_many")
    decompose = op("decompose")
    craft = op("craft")
    expand = op("expand")
    warehouse = op("warehouse")


class Props(Resource):
    use = op("prop_use")
    craft = op("prop_craft")
    redeem = op("redeem")
    recipes = op("prop_recipes")


class Shop(Resource):
    list = op("shop")
    buy = op("shop_buy")


class Adventure(Resource):
    dungeons = op("dungeons")
    challenge = op("dungeon", "id")
    sweep = op("sweep", "id")
    guide = op("dungeon_guide", "id")
    tower_status = op("tower_status")
    tower = op("tower")
    tower_pick = op("tower_pick")
    boss_status = op("boss_status")
    boss = op("boss")
    rank = op("rank")


class Market(Resource):
    list = op("market")
    detail = op("market_detail", "id")
    listing = op("listing")
    buy = op("buy", "id")
    cancel = op("cancel", "id")


class Catalog(Resource):
    item = op("item", "id")
    set = op("set", "name")
    recipes = op("recipes")


class Admin(Resource):
    users = op("admin_users")
    action = op("admin_action")


GROUPS = (Role, Bag, Props, Shop, Adventure, Market, Catalog, Admin)
