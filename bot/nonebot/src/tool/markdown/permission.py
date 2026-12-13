"""按钮权限。"""

from __future__ import annotations

from typing import Sequence

from .constants import PermissionType


class Permission:
    """构造 action.permission。

    type=0 时 specify_user_ids 须为 QQ openid。
    私聊(C2C) 对 type=0 偶发误报「无权限」，私聊建议 everyone()。
    """

    __slots__ = ("type", "specify_user_ids", "specify_role_ids")

    def __init__(
        self,
        permission_type: int | PermissionType = PermissionType.EVERYONE,
        *,
        specify_user_ids: Sequence[str] | None = None,
        specify_role_ids: Sequence[str] | None = None,
    ) -> None:
        self.type = int(permission_type)
        self.specify_user_ids = list(specify_user_ids or [])
        self.specify_role_ids = list(specify_role_ids or [])

    def to_dict(self) -> dict:
        out: dict = {"type": self.type}
        if self.specify_user_ids:
            out["specify_user_ids"] = self.specify_user_ids
        if self.specify_role_ids:
            out["specify_role_ids"] = self.specify_role_ids
        return out

    @classmethod
    def everyone(cls) -> "Permission":
        return cls(PermissionType.EVERYONE)

    @classmethod
    def admin(cls) -> "Permission":
        return cls(PermissionType.ADMIN)

    @classmethod
    def users(cls, *openids: str) -> "Permission":
        return cls(
            PermissionType.SPECIFY_USER,
            specify_user_ids=[x for x in openids if x],
        )

    @classmethod
    def owner(
        cls,
        openid: str | None,
        *,
        private: bool = False,
    ) -> "Permission":
        """群聊限本人；私聊改 everyone（避免 C2C 白名单误报）。"""
        if private or not openid:
            return cls.everyone()
        return cls.users(openid)
