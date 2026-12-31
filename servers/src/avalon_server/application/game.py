from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from avalon_server.domains.statistics.ledger import LedgerService
    from avalon_server.infrastructure.unit_of_work import CoreUnitOfWork
import hashlib
import json
from collections.abc import Awaitable, Callable
from contextlib import nullcontext
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi.encoders import jsonable_encoder

from avalon_contracts.api.game import Operation, RequestBody
from avalon_contracts.errors import GameError
from avalon_server.application.context import RequestContext
from avalon_server.application.repositories import GameApplicationRepository
from avalon_server.application.validation import error_limits

CommandHandler = Callable[[str, str, dict, dict, RequestBody | None, bool], Awaitable[Any]]


class GameApplication:
    def __init__(
        self,
        *,
        handlers: dict[str, CommandHandler],
        uow: CoreUnitOfWork,
        ledger: LedgerService,
        repository: GameApplicationRepository,
        players: Any = None,
    ) -> None:
        self._handlers = handlers
        self.players = players
        self.uow = uow
        self.ledger = ledger
        self.repository = repository

    async def dispatch(
        self,
        key: str,
        openid: str,
        path: dict,
        query: dict,
        body: RequestBody | None,
        superuser: bool,
    ) -> Any:
        handler = self._handlers.get(key)
        if handler is None:
            raise GameError("not_found")
        return await handler(key, openid, path, query, body, superuser)

    async def execute(
        self,
        operation: Operation,
        context: RequestContext,
        path: dict,
        query: dict,
        body: RequestBody | None,
    ) -> Any:
        (actor, superuser, request_id) = (context.subject, context.superuser, context.request_id)
        if context.role not in {"user", "admin"} or not actor:
            raise GameError("forbidden", "请先注册并绑定玩家身份")
        if operation.admin and (not superuser):
            raise GameError("forbidden")
        openid = path.get("openid", actor)
        if openid != actor and (not operation.admin):
            raise GameError("forbidden", "只能操作自己的角色")
        payload = body.model_dump(mode="json") if body else {}
        fingerprint = hashlib.sha256(
            json.dumps(
                [operation.key, path, query, payload, superuser], sort_keys=True, ensure_ascii=False
            ).encode()
        ).hexdigest()
        key = hashlib.sha256(f"{actor}\x00{request_id}".encode()).hexdigest()
        write = operation.method != "GET"
        changes_rules = operation.key == "admin_action" and body.action in ("gem", "remove_gem")
        async with self.uow.rules_transaction() if changes_rules else self.uow.transaction():
            if write and request_id:
                receipt = await self.repository.command_receipt.get_or_none(key=key)
                if receipt:
                    if receipt.fingerprint != fingerprint:
                        raise GameError("conflict", "同一个请求编号不能用于不同操作")
                    return receipt.result
            source = "admin_" + body.action if operation.key == "admin_action" else operation.key
            recording = write
            with (
                self.ledger.operation(source, actor, key if request_id else "")
                if recording
                else nullcontext()
            ):
                try:
                    result = await self.dispatch(operation.key, openid, path, query, body, superuser)
                except GameError as exc:
                    if self.players is not None:
                        limits = await error_limits(self.players, exc.code, openid)
                        exc.detail = {**limits, **exc.detail}
                    raise
                data = jsonable_encoder(result)
                if recording:
                    await self.ledger.completed(operation.key, openid, data)
            if operation.admin:
                await self.repository.game_audit.create(
                    actor=actor,
                    action=operation.key,
                    detail={
                        "path": path,
                        "action": getattr(body, "action", ""),
                        "targets": len(getattr(body, "targets", [])),
                        "all_players": bool(getattr(body, "all_players", False)),
                    },
                )
            if write and request_id:
                cutoff = datetime.now(timezone.utc) - timedelta(hours=24)
                await self.repository.command_receipt.filter(created_at__lt=cutoff).delete()
                await self.repository.command_receipt.create(
                    key=key, fingerprint=fingerprint, result=data
                )
            return data
