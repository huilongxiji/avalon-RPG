"""Persistence boundary for website accounts, sessions and service credentials."""
from dataclasses import dataclass
from datetime import datetime

from tortoise.expressions import Q

from avalon_server.infrastructure.models.identity import (
    AdminUser,
    AuditLog,
    ServiceToken,
    WebSession,
)


@dataclass(frozen=True, slots=True)
class User:
    id: int
    username: str
    password_hash: str
    role: str
    disabled: bool
    created_at: datetime
    last_login_at: datetime | None

    @classmethod
    def from_row(cls, row: AdminUser) -> 'User':
        return cls(**{name: getattr(row, name) for name in cls.__dataclass_fields__})

    def public(self) -> dict:
        return {'id': self.id, 'username': self.username, 'role': self.role,
                'disabled': self.disabled, 'created_at': self.created_at.isoformat(),
                'last_login_at': self.last_login_at.isoformat() if self.last_login_at else None}


@dataclass(frozen=True, slots=True)
class ServiceIdentity:
    id: int
    name: str
    scopes: tuple[str, ...]


class IdentityRepository:
    async def user(self, *, user_id: int | None = None, username: str | None = None) -> User | None:
        row = await AdminUser.get_or_none(**({'id': user_id} if user_id is not None else {'username': username}))
        return User.from_row(row) if row else None

    async def create_user(self, username: str, password_hash: str, role: str) -> User:
        return User.from_row(await AdminUser.create(username=username, password_hash=password_hash, role=role))

    async def session(self, token_hash: str) -> tuple[datetime, str, User] | None:
        row = await WebSession.get_or_none(token_hash=token_hash).select_related('user')
        return (row.expires_at, row.credential_version, User.from_row(row.user)) if row else None

    async def revoke_session(self, token_hash: str) -> None:
        await WebSession.filter(token_hash=token_hash).delete()

    async def revoke_user_sessions(self, user_id: int) -> None:
        await WebSession.filter(user_id=user_id).delete()

    async def create_session(self, user_id: int, token_hash: str, credential_version: str,
                             now: datetime, expires_at: datetime, previous_hash: str) -> None:
        await WebSession.filter(Q(expires_at__lte=now) | Q(token_hash=previous_hash)).delete()
        await WebSession.create(user_id=user_id, token_hash=token_hash,
                                credential_version=credential_version, expires_at=expires_at)
        await AdminUser.filter(id=user_id).update(last_login_at=now)

    async def password(self, user: User, encoded: str, *, conditional: bool = True) -> bool:
        query = AdminUser.filter(id=user.id)
        if conditional:
            query = query.filter(password_hash=user.password_hash, disabled=False)
        return await query.update(password_hash=encoded) == 1

    async def permissions(self, user_id: int, role: str, disabled: bool) -> None:
        await AdminUser.filter(id=user_id).update(role=role, disabled=disabled)

    async def superusers_count(self) -> int:
        return await AdminUser.filter(role='super', disabled=False).count()

    async def users(self, q: str, page: int, size: int, role: str | None, disabled: bool | None) -> dict:
        query = AdminUser.all()
        if q.strip():
            query = query.filter(username__icontains=q.strip())
        if role is not None:
            query = query.filter(role=role)
        if disabled is not None:
            query = query.filter(disabled=disabled)
        total = await query.count()
        rows = await query.order_by('id').offset((page - 1) * size).limit(size)
        return {'items': [User.from_row(row).public() for row in rows], 'total': total, 'page': page, 'size': size}

    async def service(self, token_hash: str) -> ServiceIdentity | None:
        row = await ServiceToken.get_or_none(token_hash=token_hash, revoked=False)
        return ServiceIdentity(row.id, row.name, tuple(row.scopes or [])) if row else None

    async def synchronize_services(self, values: dict[str, tuple[str, list[str]]]) -> None:
        # Removing a configured token also revokes its former credential in the database.
        await ServiceToken.exclude(name__in=list(values)).update(revoked=True)
        for name, (digest, scopes) in values.items():
            await ServiceToken.update_or_create(defaults={'token_hash': digest, 'scopes': scopes, 'revoked': False}, name=name)

    async def audit(self, actor: str, action: str, target: int, ip: str = '', **detail) -> None:
        await AuditLog.create(actor=actor, action=action, target=f'website-user:{target}', detail=detail, ip=ip)
