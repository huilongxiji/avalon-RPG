"""Freeze definitions before queue admission, independent of subsequent draft edits."""

import hashlib
import json

from pydantic import TypeAdapter

from avalon_contracts.errors import GameError
from avalon_engine.data import RuleData
from avalon_engine.ruleset import RuleError

DATA = TypeAdapter(RuleData)


class SnapshotService:
    def __init__(self, repository, uow):
        self.repository, self.uow = repository, uow

    async def capture(self, selector):
        async with self.uow.transaction():
            if selector == "active":
                version_id = await self.repository.active_version_id()
            else:
                raw = selector.removeprefix("draft:")
                if not raw.isdigit() or int(raw) < 1:
                    raise GameError("invalid", "规则版本应为 active、版本编号或 draft:编号")
                version_id = int(raw)
            version = await self.repository.version(version_id) if version_id else None
            if version is None:
                raise GameError("not_found", "指定的规则版本不存在")
            if selector.startswith("draft:") and version.status != "draft":
                raise GameError("invalid", "指定的版本不是草稿")
            data = await self.repository.load_data(version.id)
        try:
            data.compile(version.id)
        except RuleError as exc:
            raise GameError("rules_invalid", str(exc)) from exc
        payload = DATA.dump_python(data, mode="json")
        encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        return version.id, hashlib.sha256(encoded.encode()).hexdigest(), payload
