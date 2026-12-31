"""Persistence boundary for versioned definitions in the core database."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import fields
from datetime import datetime, timezone

from avalon_contracts.rules.effect import EffectDef
from avalon_contracts.rules.formula import FormulaDef
from avalon_contracts.rules.item import ItemDef, SetDef, SetTier
from avalon_contracts.rules.monster import DungeonDef, Encounter, MonsterDef, Reward
from avalon_contracts.rules.prop import PropDef, RecipeDef, RecipeInput
from avalon_contracts.rules.setting import SettingDef
from avalon_contracts.rules.stack import StackDef
from avalon_contracts.rules.stat import StatDef
from avalon_engine.data import RuleData
from avalon_engine.ruleset import RuleSet
from avalon_server.infrastructure.models.game import RedeemCode, ShopProduct, WarehouseItem
from avalon_server.infrastructure.models.rules import (
    DungeonRow,
    EffectRow,
    FormulaRow,
    ItemRow,
    ItemSetRow,
    MonsterRow,
    PropRecipeRow,
    PropRow,
    RecipeRow,
    RuleAudit,
    RuleVersion,
    SettingRow,
    StackDefRow,
    StatDefRow,
)

ACTIVE, ARCHIVED = "active", "archived"


def _rows(
    version_id: int, data: RuleData, only: Iterable[str] | None = None
) -> list[tuple[type, list]]:
    """每类数据对应的表和要写入的行（顺序和 RuleData 的字段一致）。only：只要这几类（字段名）。"""
    v = {"version_id": version_id}
    out = [
        (StatDefRow, [StatDefRow(**v, **s.model_dump()) for s in data.stats]),
        (StackDefRow, [StackDefRow(**v, **s.model_dump()) for s in data.stacks]),
        (FormulaRow, [FormulaRow(**v, **f.model_dump()) for f in data.formulas]),
        (
            EffectRow,
            [
                EffectRow(
                    **v,
                    effect_id=e.id,
                    name=e.name,
                    data=e.model_dump(mode="json", by_alias=True, exclude_none=True),
                )
                for e in data.effects
            ],
        ),
        (
            ItemSetRow,
            [
                ItemSetRow(**v, name=s.name, tiers=[t.model_dump() for t in s.tiers])
                for s in data.sets
            ],
        ),
        (ItemRow, [ItemRow(**v, item_id=i.id, **i.model_dump(exclude={"id"})) for i in data.items]),
        (
            MonsterRow,
            [
                MonsterRow(**v, monster_id=m.id, **m.model_dump(mode="json", exclude={"id"}))
                for m in data.monsters
            ],
        ),
        (
            DungeonRow,
            [
                DungeonRow(**v, dungeon_id=d.id, **d.model_dump(mode="json", exclude={"id"}))
                for d in data.dungeons
            ],
        ),
        (PropRow, [PropRow(**v, prop_id=p.id, **p.model_dump(exclude={"id"})) for p in data.props]),
        (
            RecipeRow,
            [
                RecipeRow(**v, recipe_id=r.id, **r.model_dump(mode="json", exclude={"id"}))
                for r in data.recipes
            ],
        ),
        (
            PropRecipeRow,
            [
                PropRecipeRow(**v, recipe_id=r.id, **r.model_dump(mode="json", exclude={"id"}))
                for r in data.prop_recipes
            ],
        ),
        (SettingRow, [SettingRow(**v, **s.model_dump(mode="json")) for s in data.settings]),
    ]
    if only is None:
        return out
    wanted = set(only)
    return [pair for f, pair in zip(fields(RuleData), out, strict=True) if f.name in wanted]


class RuleRepository:
    def __init__(self, uow):
        self.uow = uow

    async def has_versions(self) -> bool:
        return await RuleVersion.exists()

    async def insert_initial(self, data: RuleData, *, actor: str, note: str) -> int:
        """仅在空库初始化事务中调用，后续修改直接写入当前规则。"""
        data.compile()
        version = await RuleVersion.create(
            status=ACTIVE, note=note, created_by=actor, activated_at=datetime.now(timezone.utc)
        )
        for model, rows in _rows(version.id, data):
            if rows:
                await model.bulk_create(rows)
        await RuleAudit.create(
            version=version,
            actor=actor,
            action="create",
            target=f"版本 {version.id}",
            after=data.counts(),
        )
        await RuleAudit.create(
            version=version,
            actor=actor,
            action="activate",
            target=f"版本 {version.id}",
            before={"active": []},
        )
        return version.id

    async def replace_rows(self, version_id: int, data: RuleData, only: Iterable[str]) -> None:
        """把一个版本里这几类数据整类换成 data 里的（调用方负责先编译检查、开事务）。"""
        for model, rows in _rows(version_id, data, only):
            await model.filter(version_id=version_id).delete()
            if rows:
                await model.bulk_create(rows)

    async def load_data(self, version_id: int) -> RuleData:
        """读出一个版本的全部数据（按编号/代号排序，和写入时的顺序无关）。"""
        vid = {"version_id": version_id}
        stats = [
            StatDef(
                key=r.key,
                name=r.name,
                default=r.default,
                min=r.min,
                max=r.max,
                merge=r.merge,
                percent=r.percent,
                show=r.show,
            )
            for r in await StatDefRow.filter(**vid).order_by("id")
        ]
        stacks = [
            StackDef(
                key=r.key,
                name=r.name,
                owner=r.owner,
                max=r.max,
                max_stat=r.max_stat,
                carry=r.carry,
                boss_immune=r.boss_immune,
            )
            for r in await StackDefRow.filter(**vid).order_by("id")
        ]
        formulas = [
            FormulaDef(
                name=r.name,
                title=r.title or "",
                expr=r.expr,
                params=r.params,
                description=r.description,
            )
            for r in await FormulaRow.filter(**vid).order_by("id")
        ]
        effects = [
            EffectDef.model_validate(r.data) for r in await EffectRow.filter(**vid).order_by("id")
        ]
        sets = [
            SetDef(name=r.name, tiers=[SetTier.model_validate(t) for t in r.tiers])
            for r in await ItemSetRow.filter(**vid).order_by("id")
        ]
        items = [
            ItemDef(
                id=r.item_id,
                name=r.name,
                slot=r.slot,
                price=r.price,
                stats=r.stats,
                damage_type=r.damage_type,
                sets=r.sets,
                effects=r.effects,
                sponsor=r.sponsor,
            )
            for r in await ItemRow.filter(**vid).order_by("item_id")
        ]
        monsters = [
            MonsterDef(
                id=r.monster_id,
                name=r.name,
                kind=r.kind,
                level=r.level,
                no=r.no,
                stats=r.stats,
                coins=r.coins,
                exp=r.exp,
                rewards=[Reward.model_validate(x) for x in r.rewards],
                prop_rewards=[Reward.model_validate(x) for x in r.prop_rewards],
                info_rewards=r.info_rewards,
                effects=r.effects,
            )
            for r in await MonsterRow.filter(**vid).order_by("id")
        ]
        dungeons = [
            DungeonDef(
                id=r.dungeon_id,
                name=r.name,
                stamina=r.stamina,
                hidden_id=r.hidden_id,
                hidden_rate=r.hidden_rate,
                encounters=[Encounter.model_validate(x) for x in r.encounters],
            )
            for r in await DungeonRow.filter(**vid).order_by("dungeon_id")
        ]
        props = [
            PropDef(
                id=r.prop_id,
                name=r.name,
                category=r.category,
                effect=r.effect,
                amount=r.amount,
                blurb=r.blurb,
                dungeon=r.dungeon,
                value=r.value,
            )
            for r in await PropRow.filter(**vid).order_by("prop_id")
        ]

        def recipe(r) -> RecipeDef:
            return RecipeDef(
                id=r.recipe_id,
                output=r.output,
                quantity=r.quantity,
                inputs=[RecipeInput.model_validate(x) for x in r.inputs],
            )

        recipes = [recipe(r) for r in await RecipeRow.filter(**vid).order_by("recipe_id")]
        prop_recipes = [recipe(r) for r in await PropRecipeRow.filter(**vid).order_by("recipe_id")]
        settings = [
            SettingDef(key=r.key, value=r.value, description=r.description)
            for r in await SettingRow.filter(**vid).order_by("id")
        ]
        return RuleData(
            stats=stats,
            stacks=stacks,
            formulas=formulas,
            effects=effects,
            sets=sets,
            items=items,
            monsters=monsters,
            dungeons=dungeons,
            props=props,
            recipes=recipes,
            prop_recipes=prop_recipes,
            settings=settings,
        )

    async def active_version_id(self) -> int | None:
        row = await RuleVersion.filter(status=ACTIVE).order_by("-id").first()
        return row.id if row else None

    async def load_active(self) -> RuleSet | None:
        """读出当前生效的版本并编译；还没有生效版本时返回 None。"""
        version_id = await self.active_version_id()
        if version_id is None:
            return None
        return (await self.load_data(version_id)).compile(version_id)

    async def version(self, version_id):
        return await RuleVersion.get_or_none(id=version_id)

    async def audit(self, **fields):
        return await RuleAudit.create(**fields)

    async def protected_props(self, data: RuleData | None = None) -> dict[int, str]:
        """只阻止仍在玩家持有、可兑换或在商城配置中的道具被删除。"""
        reasons: dict[int, list[str]] = {}
        for query, reason in (
            (WarehouseItem.all(), "玩家仓库仍持有该道具"),
            (RedeemCode.filter(used=False), "存在尚未使用的兑换码"),
            (ShopProduct.filter(deleted=False, prop_id__not_isnull=True), "请先删除关联商城商品"),
        ):
            for prop_id in await query.distinct().values_list("prop_id", flat=True):
                reasons.setdefault(prop_id, []).append(reason)
        if data:
            # 副本礼盒的库存和价格覆盖按 box-副本号保存，没有直接的 prop_id。
            # 不能让同副本的下一个礼盒无意中继承这些配置。
            configured = set(
                await ShopProduct.filter(deleted=False, id__startswith="box-").values_list(
                    "id", flat=True
                )
            )
            boxes = {}
            for prop in sorted(data.props, key=lambda p: p.id):
                if prop.effect == "equip":
                    boxes.setdefault(prop.dungeon, prop.id)
            for dungeon in data.dungeons:
                if f"box-{dungeon.id}" in configured and dungeon.name in boxes:
                    reasons.setdefault(boxes[dungeon.name], []).append(
                        "请先删除商城中的副本礼盒配置"
                    )
        return {key: "，".join(entries) for key, entries in reasons.items()}

    async def published_props(self) -> set[int]:
        # 发布过的编号只用于分配时防止复用，不作为禁止删除的依据。
        versions = await RuleVersion.filter(status__in=[ACTIVE, ARCHIVED]).values_list(
            "id", flat=True
        )
        reserved = set(
            await PropRow.filter(version_id__in=versions).values_list("prop_id", flat=True)
        )
        # 单版本实时编辑会物理移除规则行，保留删除记录中的道具编号。
        for before in await RuleAudit.filter(action="delete_props").values_list(
            "before", flat=True
        ):
            if isinstance(before, dict) and isinstance(before.get("id"), int):
                reserved.add(before["id"])
        reserved.update(await self.protected_props())
        return reserved
