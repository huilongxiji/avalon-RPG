"""当前规则标识、模拟器选版参数与自检结果。"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel

VersionStatus = Literal["draft", "active", "archived", "discarded"]


class RuleVersionInfo(BaseModel):
    id: int
    parent_id: int | None = None
    status: VersionStatus
    note: str = ""
    created_by: str = ""
    created_at: datetime | None = None
    activated_at: datetime | None = None


class RulesRef(BaseModel):
    """接口里指定规则版本的写法：active（当前生效）、具体版本号、或 draft:<编号>。"""

    ref: str = "active"

    def version_id(self) -> int | None:
        """返回具体版本号；active 返回 None（由后端解析为当前生效版本）。"""
        text = self.ref.strip()
        if text == "active":
            return None
        if text.startswith("draft:"):
            text = text.split(":", 1)[1]
        return int(text)


class ValidateResult(BaseModel):
    ok: bool
    problems: list[str] = []
    battles: int = 0                     # 自检打了几场
