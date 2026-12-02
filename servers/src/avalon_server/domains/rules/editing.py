"""Direct live rule editing and version snapshot management."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import replace
from functools import wraps
from typing import Any

from avalon_contracts.errors import GameError
from avalon_contracts.events import RULES_ACTIVATED, Event
from avalon_contracts.rules.formula import REQUIRED_FORMULAS, FormulaDef
from avalon_contracts.rules.item import ItemDef
from avalon_contracts.rules.setting import SettingDef
from avalon_contracts.rules.version import DiffEntry, RuleVersionInfo, ValidateResult
from avalon_engine.data import RuleData
from avalon_engine.ruleset import RuleError, RuleSet
from avalon_server.infrastructure.models.rules import RuleVersion

from .comparison import diff
from .item_removal import ItemRemovalRepository, remove_items
from .validation import compile_rules, self_test
from .views import effect_called_formulas


def atomic_edit(function):
    @wraps(function)
    async def run(self, *args, **kwargs):
        async with self.uow.rules_transaction():
            self.uow.on_rollback(self.forget_cache)
            return await function(self, *args, **kwargs)

    return run


def info(row: RuleVersion) -> RuleVersionInfo:
    return RuleVersionInfo(
        id=row.id,
        parent_id=row.parent_id,
        status=row.status,
        note=row.note,
        created_by=row.created_by,
        created_at=row.created_at,
        activated_at=row.activated_at,
    )


def _dump(obj: Any) -> Any:
    return (
        obj.model_dump(mode="json", by_alias=True, exclude_none=True) if obj is not None else None
    )


class RuleEditor:
    """独立即时生效规则编辑器：每次修改完整校验引用与表达式后直接原子写入当前生效版本并热更新运行时。"""

    def __init__(self, repository, runtime, uow, item_ids, events=None):
        (self.repository, self.runtime, self.uow, self.item_ids) = (
            repository,
            runtime,
            uow,
            item_ids,
        )
        self.events = events
        self.item_removal = ItemRemovalRepository()
        self._frozen: dict[int, RuleData] = {}
        self._active_cache: tuple[int, RuleData, RuleSet] | None = None

    def notify_change(self, event_type=RULES_ACTIVATED, **data):
        if self.events is not None:
            event = Event(type=event_type, data=data)
            self.uow.on_commit(lambda: self.events.publish(event))

    def forget_cache(self) -> None:
        self._frozen.clear()
        self._active_cache = None

    @atomic_edit
    async def draft_row(self) -> RuleVersion | None:
        return None

    @atomic_edit
    async def frozen_data(self, version_id: int) -> RuleData:
        if version_id not in self._frozen:
            self._frozen[version_id] = await self.repository.load_data(version_id)
        return self._frozen[version_id]

    @atomic_edit
    async def active(self) -> tuple[RuleVersion, RuleData, RuleSet]:
        """读取当前生效的规则版本与编译快照。"""
        active_id = await self.repository.active_version_id()
        if active_id is None:
            raise GameError("not_found", "规则库尚未初始化")
        row = await self.repository.version(active_id)
        if row is None:
            raise GameError("not_found", "找不到生效的规则版本")
        if self._active_cache is None or self._active_cache[0] != row.id:
            data = await self.repository.load_data(row.id)
            self._active_cache = (row.id, data, compile_rules(data, row.id))
            self._frozen[row.id] = data
        return (row, self._active_cache[1], self._active_cache[2])

    @atomic_edit
    async def draft(self) -> tuple[RuleVersion, RuleData, RuleSet]:
        """兼容旧调用路径：无草稿模式下直接映射到当前生效版本。"""
        return await self.active()

    @atomic_edit
    async def commit_live(
        self,
        row: RuleVersion,
        data: RuleData,
        only: list[str],
        *,
        actor: str,
        action: str,
        target: str,
        before: Any = None,
        after: Any = None,
        purge_from: RuleData | None = None,
    ) -> RuleSet:
        """业务与引擎完整编译通过后，原子替换生效版本的对应表、写入审计并立即刷新在线运行时。"""
        from .management import validate as validate_business

        validate_business(data)
        rules = compile_rules(data, row.id)
        async with self.uow.transaction():
            if purge_from is not None:
                await self.item_removal.purge_removed_items(
                    purge_from, data, version_id=row.id, actor=actor
                )
            await self.repository.replace_rows(row.id, data, only)
            await self.repository.audit(
                version=row,
                actor=actor,
                action=action,
                target=target,
                before=before,
                after=after,
            )
        self._frozen[row.id] = data
        self._active_cache = (row.id, data, rules)
        await self.runtime.reload()
        self.notify_change(RULES_ACTIVATED, version_id=row.id)
        return rules

    # 兼容旧接口名
    commit_draft = commit_live

    @atomic_edit
    async def create_snapshot(self, *, actor: str, note: str = "") -> RuleVersionInfo:
        """手动归档当前规则为历史备份快照，后续所有独立修改将在新版本上继续进行。"""
        (current_row, data, _) = await self.active()
        version_id = await self.repository.save_version(
            data,
            actor=actor,
            note=note or "手动备份快照",
            activate=True,
            parent_id=current_row.id,
        )
        self.forget_cache()
        await self.runtime.reload()
        self.notify_change(RULES_ACTIVATED, version_id=version_id)
        return info(await self.repository.version(version_id))

    # 兼容旧 POST /draft 入口：直接创建新版本快照并激活
    create_draft = create_snapshot

    @atomic_edit
    async def discard_draft(self, *, actor: str) -> None:
        return None

    @atomic_edit
    async def save_item(self, item_id: int | None, item: ItemDef, *, actor: str) -> ItemDef:
        """独立新建或修改单件装备，立即生效。"""
        (row, data, _) = await self.active()
        items = list(data.items)
        if item_id is None:
            item = item.model_copy(update={"id": await self.item_ids.next_item_id()})
            items.append(item)
            (before, action) = (None, "create_item")
        else:
            index = next((n for (n, i) in enumerate(items) if i.id == item_id), None)
            if index is None:
                raise GameError("not_found", f"没有编号为 {item_id} 的装备")
            (before, action) = (_dump(items[index]), "edit_item")
            item = item.model_copy(update={"id": item_id})
            items[index] = item
        item = item.model_copy(update={"stats": {k: v for (k, v) in item.stats.items() if v}})
        items = [item if i.id == item.id else i for i in items]
        await self.commit_live(
            row,
            replace(data, items=items),
            ["items"],
            actor=actor,
            action=action,
            target=f"装备 {item.id} {item.name}",
            before=before,
            after=_dump(item),
        )
        return item

    @atomic_edit
    async def delete_item(self, item_id: int, *, actor: str) -> None:
        (row, data, _) = await self.active()
        item = next((i for i in data.items if i.id == item_id), None)
        if item is None:
            raise GameError("not_found", f"没有编号为 {item_id} 的装备")
        (candidate, categories, removed) = remove_items(data, {item_id})
        await self.commit_live(
            row,
            candidate,
            categories,
            actor=actor,
            action="delete_item",
            target=f"装备 {item_id} {item.name}",
            before=_dump(item),
            after={"removed": removed},
            purge_from=data,
        )

    @staticmethod
    def _formula_callers(rules: RuleSet, name: str) -> list[str]:
        callers = [f"公式：{f.title or f.name}" for f in rules.formulas.values() if name in f.expr.calls]
        callers += [
            f"效果：{eff.name}（{eff.id}）"
            for eff in rules.effects.values()
            if name in effect_called_formulas(eff)
        ]
        return callers

    @atomic_edit
    async def save_formula(
        self, name: str | None, formula: FormulaDef, *, actor: str
    ) -> FormulaDef:
        """独立新建或修改公式，立即生效。"""
        (row, data, rules) = await self.active()
        formulas = list(data.formulas)
        taken = {f.name for f in formulas}
        if name is None:
            if formula.name in taken:
                raise GameError("invalid", f"已经有代号为 {formula.name} 的公式")
            formulas.append(formula)
            (before, action) = (None, "create_formula")
        else:
            index = next((n for (n, f) in enumerate(formulas) if f.name == name), None)
            if index is None:
                raise GameError("not_found", f"没有公式 {name}")
            old = formulas[index]
            if name in REQUIRED_FORMULAS:
                if formula.name != name:
                    raise GameError("invalid", "战斗计算要用的内置公式不能改代号")
                if list(formula.params) != list(old.params):
                    raise GameError(
                        "invalid",
                        f"战斗计算要用的内置公式不能增删或改名变量，变量必须是：{'、'.join(old.params)}",
                    )
            elif formula.name != name:
                if formula.name in taken:
                    raise GameError("invalid", f"已经有代号为 {formula.name} 的公式")
                callers = self._formula_callers(rules, name)
                if callers:
                    raise GameError(
                        "invalid", f"这些公式或装备效果调用了它，不能改代号：{'、'.join(callers)}"
                    )
            formulas[index] = formula
            (before, action) = (_dump(old), "edit_formula")
        await self.commit_live(
            row,
            replace(data, formulas=formulas),
            ["formulas"],
            actor=actor,
            action=action,
            target=f"公式 {formula.name}",
            before=before,
            after=_dump(formula),
        )
        return formula

    @atomic_edit
    async def delete_formula(self, name: str, *, actor: str) -> None:
        (row, data, rules) = await self.active()
        old = next((f for f in data.formulas if f.name == name), None)
        if old is None:
            raise GameError("not_found", f"没有公式 {name}")
        if name in REQUIRED_FORMULAS:
            raise GameError("invalid", "战斗计算要用的内置公式不能删除")
        callers = self._formula_callers(rules, name)
        if callers:
            raise GameError("invalid", f"这些公式或装备效果调用了它，不能删除：{'、'.join(callers)}")
        await self.commit_live(
            row,
            replace(data, formulas=[f for f in data.formulas if f.name != name]),
            ["formulas"],
            actor=actor,
            action="delete_formula",
            target=f"公式 {name}",
            before=_dump(old),
        )

    @atomic_edit
    async def save_setting(self, key: str, setting: SettingDef, *, actor: str) -> SettingDef:
        from avalon_engine.game_defaults import ALL_DEFAULTS

        if key not in ALL_DEFAULTS or setting.key != key:
            raise GameError("invalid", "只能修改已有的游戏设定，不能更改代号")
        (row, data, _) = await self.active()
        old = next((s for s in data.settings if s.key == key), None)
        settings = [s for s in data.settings if s.key != key] + [setting]
        await self.commit_live(
            row,
            replace(data, settings=settings),
            ["settings"],
            actor=actor,
            action="edit_setting",
            target=f"设定 {key}",
            before=_dump(old),
            after=_dump(setting),
        )
        return setting

    @atomic_edit
    async def save_settings(self, changes: list[SettingDef], *, actor: str) -> list[SettingDef]:
        from avalon_engine.game_defaults import ALL_DEFAULTS

        keys = {s.key for s in changes}
        if (
            not changes
            or len(changes) > len(ALL_DEFAULTS)
            or len(keys) != len(changes)
            or (not keys <= ALL_DEFAULTS.keys())
        ):
            raise GameError("invalid", "设定不能为空、重复或包含未知代号")
        (row, data, _) = await self.active()
        before = [_dump(s) for s in data.settings if s.key in keys]
        settings = [s for s in data.settings if s.key not in keys] + changes
        await self.commit_live(
            row,
            replace(data, settings=settings),
            ["settings"],
            actor=actor,
            action="edit_settings",
            target="游戏设定",
            before=before,
            after=[_dump(s) for s in changes],
        )
        return changes

    @atomic_edit
    async def apply_to_live(
        self, mutate: Callable[[RuleData], RuleData], *, actor: str, note: str
    ) -> int:
        (row, current_data, _) = await self.active()
        data = mutate(current_data)
        compile_rules(data, None)
        version_id = await self.repository.save_version(
            data, actor=actor, note=note, activate=True, parent_id=row.id
        )
        self.forget_cache()
        await self.runtime.reload()
        self.notify_change(RULES_ACTIVATED, version_id=version_id)
        return version_id

    @atomic_edit
    async def draft_diff(self) -> list[DiffEntry]:
        (row, data, rules) = await self.active()
        parent = await self.frozen_data(row.parent_id) if row.parent_id else None
        return diff(parent, data, rules) if parent else []

    @atomic_edit
    async def item_marks(self) -> tuple[set[int], set[int]]:
        return (set(), set())

    @atomic_edit
    async def validate(self) -> ValidateResult:
        from .management import validate as validate_business

        (_, data, _) = await self.active()
        try:
            validate_business(data)
            rules = data.compile()
        except RuleError as exc:
            return ValidateResult(ok=False, problems=exc.problems)
        except GameError as exc:
            return ValidateResult(ok=False, problems=exc.detail.get("problems", [str(exc)]))
        (problems, battles) = await asyncio.to_thread(self_test, rules)
        return ValidateResult(ok=not problems, problems=problems, battles=battles)

    @atomic_edit
    async def versions(self) -> list[RuleVersionInfo]:
        return [info(r) for r in await self.repository.versions()]

    @atomic_edit
    async def state(self) -> dict[str, Any]:
        active_id = await self.repository.active_version_id()
        active = await self.repository.version(active_id) if active_id is not None else None
        return {
            "active": info(active) if active else None,
            "draft": None,
            "changes": 0,
        }
