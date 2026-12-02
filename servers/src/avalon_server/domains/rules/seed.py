"""Initialize only a fresh core database from the versioned rules resource."""

import hashlib
import json
from pathlib import Path

from pydantic import TypeAdapter

from avalon_engine.data import RuleData


class RuleSeed:
    def __init__(self, directory: Path, repository):
        self.directory, self.repository = directory, repository

    def read(self) -> RuleData:
        payload = (self.directory / "initial.json").read_bytes()
        manifest = json.loads((self.directory / "manifest.json").read_text())
        if hashlib.sha256(payload).hexdigest() != manifest["sha256"]:
            raise ValueError("初始规则校验失败，请恢复版本库中的完整规则文件")
        return TypeAdapter(RuleData).validate_json(payload)

    async def initialize(self) -> int | None:
        async with self.repository.uow.transaction():
            # Existing drafts/archived versions must never be silently overwritten.
            if await self.repository.versions():
                return await self.repository.active_version_id()
            data = self.read()
            return await self.repository.save_version(
                data, actor="initial-seed", note="版本化初始规则", activate=True
            )
