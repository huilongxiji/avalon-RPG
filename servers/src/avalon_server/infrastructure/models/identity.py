"""个人账号、玩家绑定、令牌与审计。令牌只保存摘要。"""

from __future__ import annotations

from tortoise import fields
from tortoise.models import Model


class AdminUser(Model):
    id = fields.IntField(primary_key=True)
    username = fields.CharField(max_length=64, unique=True)
    password_hash = fields.CharField(max_length=256)
    role = fields.CharField(max_length=16, default="user")
    openid = fields.CharField(max_length=64, null=True, unique=True)
    platform_user_id = fields.CharField(max_length=64, null=True, unique=True)
    disabled = fields.BooleanField(default=False)
    created_at = fields.DatetimeField(auto_now_add=True)
    last_login_at = fields.DatetimeField(null=True)

    class Meta:
        table = "admin_users"


class WebSession(Model):
    """管理员密码登录会话，仅保存摘要。"""

    id = fields.IntField(primary_key=True)
    user = fields.ForeignKeyField(
        "core.AdminUser", related_name="sessions", on_delete=fields.CASCADE
    )
    token_hash = fields.CharField(max_length=64, unique=True)
    credential_version = fields.CharField(max_length=64)
    expires_at = fields.DatetimeField(db_index=True)
    created_at = fields.DatetimeField(auto_now_add=True)

    class Meta:
        table = "web_sessions"


class AuditLog(Model):
    """管理操作审计：只追加，不修改。"""

    id = fields.BigIntField(primary_key=True)
    at = fields.DatetimeField(auto_now_add=True, db_index=True)
    actor = fields.CharField(max_length=64)
    action = fields.CharField(max_length=64)
    target = fields.CharField(max_length=256, default="")
    detail = fields.JSONField(default=dict)
    ip = fields.CharField(max_length=64, default="")

    class Meta:
        table = "audit_log"
