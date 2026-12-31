"""Persist verified player bindings, account roles and administrator login sessions."""
from dataclasses import dataclass, field
from datetime import datetime

from tortoise.expressions import Q

from avalon_server.infrastructure.models.identity import AdminUser, AuditLog, WebSession


@dataclass(frozen=True, slots=True)
class User:
    id: int
    username: str
    password_hash: str = field(repr=False)
    role: str
    disabled: bool
    created_at: datetime
    last_login_at: datetime | None
    openid: str | None = None
    platform_user_id: str | None = None

    @classmethod
    def from_row(cls, row: AdminUser) -> 'User':
        return cls(**{name: getattr(row, name) for name in cls.__dataclass_fields__})

    def public(self) -> dict:
        return {'id': self.id, 'username': self.username, 'role': self.role, 'openid': self.openid,
                'user_id': self.platform_user_id,
                'disabled': self.disabled, 'created_at': self.created_at.isoformat(),
                'last_login_at': self.last_login_at.isoformat() if self.last_login_at else None}


@dataclass(frozen=True, slots=True)
class Principal:
    """Verified caller. No authority is derived from caller-supplied player or role headers."""

    user: User

    @property
    def role(self) -> str:
        return self.user.role

    @property
    def username(self) -> str:
        return self.user.username

    @property
    def subject(self) -> str:
        return self.user.openid or ''

    @property
    def owner(self) -> str:
        # Old shared credentials used unqualified numeric IDs for simulation jobs.
        return f'account:{self.user.id}'


class IdentityRepository:
    async def user(self, *, user_id: int | None = None, username: str | None = None) -> User | None:
        row = await AdminUser.get_or_none(**({'id': user_id} if user_id is not None else {'username': username}))
        return User.from_row(row) if row else None

    async def create_user(self, username: str, password_hash: str, role: str,
                          openid: str | None = None, platform_id: str | None = None) -> User:
        row = await AdminUser.create(username=username, password_hash=password_hash, role=role,
                                     openid=openid, platform_user_id=platform_id)
        return User.from_row(row)

    async def player(self, identifier: str) -> User | None:
        # Never resolve a role from editable game profile data or a website username.
        rows = await AdminUser.filter(Q(openid=identifier) | Q(platform_user_id=identifier)).limit(2)
        return User.from_row(rows[0]) if len(rows) == 1 else None

    async def bind(self, user_id: int, openid: str) -> bool:
        return await AdminUser.filter(id=user_id, openid=None).update(openid=openid) == 1

    async def link_platform(self, account_id: int, platform_id: str) -> None:
        await AdminUser.filter(id=account_id, platform_user_id=None).update(platform_user_id=platform_id)

    async def session(self, token_hash: str) -> tuple[datetime, str, User] | None:
        row = await WebSession.get_or_none(token_hash=token_hash).select_related('user')
        return (row.expires_at, row.credential_version, User.from_row(row.user)) if row else None

    async def revoke_session(self, token_hash: str) -> None:
        await WebSession.filter(token_hash=token_hash).delete()

    async def revoke_user_sessions(self, user_id: int) -> None:
        await WebSession.filter(user_id=user_id).delete()

    async def create_session(self, user_id: int, token_hash: str, credential_version: str,
                             now: datetime, expires_at: datetime, *, login: bool = False) -> None:
        await WebSession.filter(expires_at__lte=now).delete()
        await WebSession.create(user_id=user_id, token_hash=token_hash,
                                credential_version=credential_version, expires_at=expires_at)
        if login:
            await AdminUser.filter(id=user_id).update(last_login_at=now)

    async def password(self, user: User, encoded: str, *, conditional: bool = True) -> bool:
        query = AdminUser.filter(id=user.id)
        if conditional:
            query = query.filter(password_hash=user.password_hash, disabled=False)
        return await query.update(password_hash=encoded) == 1

    async def permissions(self, user_id: int, role: str, disabled: bool) -> None:
        await AdminUser.filter(id=user_id).update(role=role, disabled=disabled)

    async def admins_count(self) -> int:
        return await AdminUser.filter(role='admin', disabled=False).count()

    async def users(self, q: str, page: int, size: int, role: str | None, disabled: bool | None) -> dict:
        query = AdminUser.all()
        if q.strip():
            query = query.filter(Q(username__icontains=q.strip()) | Q(openid__icontains=q.strip())
                                 | Q(platform_user_id__icontains=q.strip()))
        if role is not None:
            query = query.filter(role=role)
        if disabled is not None:
            query = query.filter(disabled=disabled)
        total = await query.count()
        rows = await query.order_by('id').offset((page - 1) * size).limit(size)
        return {'items': [User.from_row(row).public() for row in rows], 'total': total, 'page': page, 'size': size}

    async def audit(self, actor: str, action: str, target: int, ip: str = '', **detail) -> None:
        await AuditLog.create(actor=actor, action=action, target=f'account:{target}', detail=detail, ip=ip)
