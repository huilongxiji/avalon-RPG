"""Equipment deletion updates references and player ownership atomically."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from avalon_contracts.errors import GameError
from avalon_engine.data import RuleData

from avalon_server.infrastructure.models.game import (
    Equipped,
    GameAudit,
    InventoryItem,
    MarketListing,
    SponsorGem,
)
from avalon_server.infrastructure.models.rules import RuleAudit


def _strings(value: Any):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for key, child in value.items():
            yield str(key)
            yield from _strings(child)
    elif isinstance(value, (list, tuple)):
        for child in value:
            yield from _strings(child)


def remove_items(data: RuleData, item_ids: set[int]) -> tuple[RuleData, list[str], dict[str, int]]:
    """移除装备、对应掉落及涉及它的整条配方；不猜测设定引用的替代值。"""
    removed = [item for item in data.items if item.id in item_ids]
    names = {item.name for item in removed}
    referenced = [
        setting.key for setting in data.settings if names.intersection(_strings(setting.value))
    ]
    if referenced:
        raise GameError(
            "invalid", "这些设定仍引用要删除的装备，请先修改设定：" + "、".join(sorted(referenced))
        )
    counts = {
        "items": len(removed),
        "monster_rewards": 0,
        "monster_info_rewards": 0,
        "recipes": 0,
        "prop_recipes": 0,
    }
    monsters = []
    for monster in data.monsters:
        rewards = [reward for reward in monster.rewards if reward.name not in names]
        info_rewards = [name for name in monster.info_rewards if name not in names]
        counts["monster_rewards"] += len(monster.rewards) - len(rewards)
        counts["monster_info_rewards"] += len(monster.info_rewards) - len(info_rewards)
        monsters.append(
            monster.model_copy(update={"rewards": rewards, "info_rewards": info_rewards})
        )
    recipes = [
        recipe
        for recipe in data.recipes
        if recipe.output not in names and (not any((part.name in names for part in recipe.inputs)))
    ]
    legacy_names = names - {prop.name for prop in data.props}
    prop_recipes = [
        recipe
        for recipe in data.prop_recipes
        if recipe.output not in legacy_names
        and (not any((part.name in legacy_names for part in recipe.inputs)))
    ]
    counts["recipes"] = len(data.recipes) - len(recipes)
    counts["prop_recipes"] = len(data.prop_recipes) - len(prop_recipes)
    categories = ["items"]
    if counts["monster_rewards"] or counts["monster_info_rewards"]:
        categories.append("monsters")
    if counts["recipes"]:
        categories.append("recipes")
    if counts["prop_recipes"]:
        categories.append("prop_recipes")
    return (
        replace(
            data,
            items=[item for item in data.items if item.id not in item_ids],
            monsters=monsters,
            recipes=recipes,
            prop_recipes=prop_recipes,
        ),
        categories,
        counts,
    )


class ItemRemovalRepository:
    async def purge_removed_items(
        self, before: RuleData | None, after: RuleData, *, version_id: int, actor: str
    ) -> dict[str, int]:
        """调用方持有 core.rules_tx；只清理这次发布从当前生效版本移除的装备。

        强化、淬炼属于装备，穿戴定义消失时一并归零；背包扩容权益与历史统计保留。
        回滚规则不会重新发放已经移除的玩家装备。
        """
        remaining = {item.id for item in after.items}
        removed = [item for item in before.items if item.id not in remaining] if before else []
        counts = {
            "inventory_rows": 0,
            "inventory_quantity": 0,
            "equipped_slots": 0,
            "market_listings": 0,
            "market_quantity": 0,
            "sponsor_gems": 0,
        }
        if not removed:
            return counts
        ids = [item.id for item in removed]
        inventory = InventoryItem.filter(item_id__in=ids)
        counts["inventory_quantity"] = sum(
            (max(0, q) for q in await inventory.values_list("quantity", flat=True))
        )
        counts["inventory_rows"] = await inventory.delete()
        counts["equipped_slots"] = await Equipped.filter(item_id__in=ids).update(
            item_id=None, enhance=0, temper=0
        )
        listings = MarketListing.filter(item_id__in=ids)
        counts["market_quantity"] = sum(
            (max(0, q) for q in await listings.values_list("quantity", flat=True))
        )
        counts["market_listings"] = await listings.delete()
        names = [item.name for item in removed if item.slot == "gem" or item.sponsor]
        if names:
            counts["sponsor_gems"] = await SponsorGem.filter(name__in=names).delete()
        await RuleAudit.create(
            version_id=version_id,
            actor=actor,
            action="purge_items",
            target=f"发布版本 {version_id}：移除 {len(removed)} 件装备及玩家持有记录",
            before={"items": [{"id": item.id, "name": item.name} for item in removed]},
            after=counts,
        )
        await GameAudit.create(
            actor=actor,
            action="delete_rule_items",
            detail={"version_id": version_id, "item_ids": ids, "removed": counts},
        )
        return counts
