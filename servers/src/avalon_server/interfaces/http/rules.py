"""Rule resources: direct live queries, independent item/formula/effect/dungeon editing, and expression sandbox."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field

from avalon_contracts.api.rules_manage import RuleCategory, RuleDelete, RuleWrite
from avalon_contracts.common import ApiResponse
from avalon_contracts.rules.formula import FormulaDef
from avalon_contracts.rules.item import ItemDef
from avalon_contracts.rules.setting import SettingDef
from avalon_server.domains.identity.repository import User
from avalon_server.domains.identity.service import ROLES

from .auth import admin_actor, container, current_user, editor_actor

router = APIRouter(prefix="/api/v1/rules", tags=["规则"], dependencies=[Depends(current_user)])
Editor = Annotated[str, Depends(editor_actor)]
Admin = Annotated[str, Depends(admin_actor)]


class SnapshotNote(BaseModel):
    model_config = ConfigDict(extra="forbid")
    note: str = Field(default="", max_length=1000)


class ExpressionCheck(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expr: str = Field(max_length=10000)
    names: list[str] | None = None
    labels: dict[str, str] = Field(default_factory=dict)
    formulas: bool = True


class ExpressionEval(ExpressionCheck):
    context: dict[str, Any] = Field(default_factory=dict)


class DungeonMonsterWrite(BaseModel):
    model_config = ConfigDict(extra="forbid")
    monster: dict[str, Any]
    weight: int = Field(default=10, ge=1, le=100000)
    as_hidden: bool = False


class DungeonBundleCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    dungeon: dict[str, Any]
    new_monsters: list[dict[str, Any]] = Field(default_factory=list, max_length=30)


@router.get("/current")
async def current(request: Request):
    return ApiResponse.success(container(request).rule_queries.current())


@router.get("/catalog/items")
async def items(request: Request, draft: bool = False):
    return ApiResponse.success(await container(request).rule_queries.items(draft))


@router.get("/catalog/items/{item_id}")
async def item(item_id: int, request: Request, draft: bool = False):
    return ApiResponse.success(await container(request).rule_queries.item(item_id, draft))


@router.get("/catalog/formulas")
async def formulas(request: Request, draft: bool = False):
    return ApiResponse.success(await container(request).rule_queries.formulas(draft))


@router.get("/catalog/meta")
async def meta(request: Request, draft: bool = False):
    return ApiResponse.success(await container(request).rule_queries.meta(draft))


@router.get("/catalog/settings")
async def settings(request: Request, draft: bool = False):
    return ApiResponse.success(await container(request).rule_queries.settings(draft))


@router.get("/state")
@router.get("/draft")
async def rule_state(request: Request, user: Annotated[User, Depends(current_user)]):
    data = await container(request).rule_editor.state()
    return ApiResponse.success({
        **data,
        "editable": ROLES[user.role] >= ROLES["editor"],
        "publishable": ROLES[user.role] >= ROLES["admin"],
    })


@router.get("/versions")
async def versions(request: Request):
    return ApiResponse.success(await container(request).rule_editor.versions())


@router.post("/snapshots")
@router.post("/draft")
async def create_snapshot(request: Request, actor: Editor, body: SnapshotNote):
    return ApiResponse.success(
        await container(request).rule_editor.create_snapshot(actor=actor, note=body.note)
    )


@router.delete("/draft")
async def discard_draft(request: Request, actor: Editor):
    return ApiResponse.success(None)


@router.get("/draft/diff")
async def draft_diff(request: Request):
    return ApiResponse.success(await container(request).rule_editor.draft_diff())


@router.post("/validate")
@router.post("/draft/validate")
async def validate(request: Request, actor: Editor):
    return ApiResponse.success(await container(request).rule_editor.validate())


@router.post("/draft/activate")
async def activate(request: Request, actor: Admin):
    return ApiResponse.success(
        await container(request).rule_publication.activate_draft(actor=actor)
    )


@router.post("/versions/{version_id}/rollback")
async def rollback(version_id: int, request: Request, actor: Admin):
    return ApiResponse.success(
        await container(request).rule_publication.rollback(version_id, actor=actor)
    )


@router.post("/expressions/check")
async def expr_check(body: ExpressionCheck, request: Request):
    return ApiResponse.success(await container(request).rule_queries.expr_check(body))


@router.post("/expressions/eval")
async def expr_eval(body: ExpressionEval, request: Request):
    return ApiResponse.success(await container(request).rule_queries.expr_eval(body))


@router.put("/settings/{key}")
@router.put("/draft/settings/{key}")
async def update_setting(key: str, body: SettingDef, request: Request, actor: Editor):
    return ApiResponse.success(
        await container(request).rule_editor.save_setting(key, body, actor=actor)
    )


@router.put("/settings")
@router.put("/draft/settings")
async def update_settings(body: list[SettingDef], request: Request, actor: Editor):
    return ApiResponse.success(
        await container(request).rule_editor.save_settings(body, actor=actor)
    )


@router.post("/items")
@router.post("/draft/items")
async def create_item(body: ItemDef, request: Request, actor: Editor):
    saved = await container(request).rule_editor.save_item(None, body, actor=actor)
    return ApiResponse.success(await container(request).rule_queries.item(saved.id))


@router.put("/items/{item_id}")
@router.put("/draft/items/{item_id}")
async def update_item(item_id: int, body: ItemDef, request: Request, actor: Editor):
    saved = await container(request).rule_editor.save_item(item_id, body, actor=actor)
    return ApiResponse.success(await container(request).rule_queries.item(saved.id))


@router.delete("/items/{item_id}")
@router.delete("/draft/items/{item_id}")
async def delete_item(item_id: int, request: Request, actor: Editor):
    await container(request).rule_editor.delete_item(item_id, actor=actor)
    return ApiResponse.success(None)


@router.post("/formulas")
@router.post("/draft/formulas")
async def create_formula(body: FormulaDef, request: Request, actor: Editor):
    saved = await container(request).rule_editor.save_formula(None, body, actor=actor)
    return ApiResponse.success(await container(request).rule_queries.formula(saved.name))


@router.put("/formulas/{name}")
@router.put("/draft/formulas/{name}")
async def update_formula(name: str, body: FormulaDef, request: Request, actor: Editor):
    saved = await container(request).rule_editor.save_formula(name, body, actor=actor)
    return ApiResponse.success(await container(request).rule_queries.formula(saved.name))


@router.delete("/formulas/{name}")
@router.delete("/draft/formulas/{name}")
async def delete_formula(name: str, request: Request, actor: Editor):
    await container(request).rule_editor.delete_formula(name, actor=actor)
    return ApiResponse.success(None)


@router.get("/manage/meta")
async def manage_meta(request: Request, draft: bool = False):
    return ApiResponse.success(await container(request).rule_management.meta(draft))


@router.get("/manage/{category}")
async def listing(category: RuleCategory, request: Request, draft: bool = False):
    return ApiResponse.success(await container(request).rule_management.listing(category, draft))


@router.post("/manage/{category}/check")
async def check(
    category: RuleCategory,
    body: RuleWrite,
    request: Request,
    actor: Editor,
    key: str | None = None,
):
    return ApiResponse.success(
        await container(request).rule_management.save(
            category, key, body, actor=actor, check_only=True
        )
    )


@router.post("/manage/{category}")
async def create(category: RuleCategory, body: RuleWrite, request: Request, actor: Editor):
    return ApiResponse.success(
        await container(request).rule_management.save(category, None, body, actor=actor)
    )


@router.put("/manage/{category}/{key}")
async def update(
    category: RuleCategory, key: str, body: RuleWrite, request: Request, actor: Editor
):
    return ApiResponse.success(
        await container(request).rule_management.save(category, key, body, actor=actor)
    )


@router.delete("/manage/{category}/{key}")
async def remove(
    category: RuleCategory, key: str, body: RuleDelete, request: Request, actor: Editor
):
    await container(request).rule_management.remove(category, key, body, actor=actor)
    return ApiResponse.success(None)


@router.post("/dungeons/bundle")
async def create_dungeon_bundle(body: DungeonBundleCreate, request: Request, actor: Editor):
    return ApiResponse.success(
        await container(request).rule_management.create_dungeon_bundle(
            body.dungeon, body.new_monsters, actor=actor
        )
    )


@router.post("/dungeons/{dungeon_id}/monsters")
async def create_dungeon_monster(
    dungeon_id: int, body: DungeonMonsterWrite, request: Request, actor: Editor
):
    return ApiResponse.success(
        await container(request).rule_management.save_dungeon_monster(
            dungeon_id,
            None,
            body.monster,
            weight=body.weight,
            as_hidden=body.as_hidden,
            actor=actor,
        )
    )


@router.put("/dungeons/{dungeon_id}/monsters/{monster_id}")
async def update_dungeon_monster(
    dungeon_id: int,
    monster_id: str,
    body: DungeonMonsterWrite,
    request: Request,
    actor: Editor,
):
    return ApiResponse.success(
        await container(request).rule_management.save_dungeon_monster(
            dungeon_id,
            monster_id,
            body.monster,
            weight=body.weight,
            as_hidden=body.as_hidden,
            actor=actor,
        )
    )
