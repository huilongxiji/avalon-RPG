"""Website sessions, role policy and service identities share one account boundary."""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import secrets
import time
from collections import OrderedDict, deque
from datetime import datetime, timedelta, timezone

from avalon_contracts.errors import GameError

from avalon_server.application.context import RequestContext

from .passwords import hash_password, verify_password
from .repository import IdentityRepository, ServiceIdentity, User
from .tokens import SCOPES, hash_token, new_token

COOKIE_NAME = 'avalon_session'
SESSION_SECONDS = 8 * 60 * 60
ROLES = {'viewer': 0, 'editor': 1, 'admin': 2, 'super': 3}


def credential_version(user: User) -> str:
    return hash_token(f'{user.username}\0{user.password_hash}\0{user.role}')


def csrf_token(token: str) -> str:
    return hmac.new(token.encode(), b'avalon-web-csrf', hashlib.sha256).hexdigest()


class LoginLimiter:
    def __init__(self) -> None:
        self.buckets: dict[str, tuple[float, int]] = {}

    def check(self, username: str, ip: str) -> None:
        now = time.monotonic()
        self.buckets = {k: v for k, v in self.buckets.items() if v[0] > now}
        keys = [('user:' + hash_token(username), 10), ('ip:' + ip, 60)]
        if len(self.buckets) >= 10_000 or any(self.buckets.get(k, (0, 0))[1] >= n for k, n in keys):
            raise GameError('rate_limited', '登录尝试过于频繁，请 15 分钟后再试')
        for key, _ in keys:
            until, count = self.buckets.get(key, (now + 900, 0))
            self.buckets[key] = until, count + 1

    def success(self, username: str) -> None:
        self.buckets.pop('user:' + hash_token(username), None)


class PlayerRateLimiter:
    def __init__(self, limit: int = 120, seconds: float = 60, max_keys: int = 10000):
        self.limit, self.seconds, self.max_keys = limit, seconds, max_keys
        self.windows: OrderedDict[str, deque] = OrderedDict()

    def check(self, key: str) -> None:
        now = time.monotonic()
        window = self.windows.pop(key, deque())
        while window and window[0] <= now - self.seconds:
            window.popleft()
        self.windows[key] = window
        if len(self.windows) > self.max_keys:
            self.windows.popitem(last=False)
        if len(window) >= self.limit:
            raise GameError('rate_limited')
        window.append(now)


class IdentityService:
    def __init__(self, repository: IdentityRepository, uow, *, service_tokens: dict[str, str],
                 web_cookie_secure: bool = False):
        self.repository = repository
        self.uow = uow
        self.service_tokens = service_tokens
        self.web_cookie_secure = web_cookie_secure
        self.login_limiter = LoginLimiter()
        self.player_limiter = PlayerRateLimiter()
        self._dummy_hash = hash_password(secrets.token_urlsafe(32))

    async def initialize(self) -> None:
        values = {name: (hash_token(token), SCOPES[name]) for name, token in self.service_tokens.items()
                  if token and name in SCOPES}
        if len({digest for digest, _ in values.values()}) != len(values):
            raise ValueError('bot 与 sim 必须使用不同的服务令牌')
        async with self.uow.transaction():
            await self.repository.synchronize_services(values)

    async def session(self, token: str) -> User:
        if not token or len(token) > 128:
            raise GameError('unauthorized', '请先登录网站')
        session = await self.repository.session(hash_token(token))
        if session is None:
            raise GameError('unauthorized', '登录已失效，请重新登录')
        expires_at, version, user = session
        if (expires_at <= datetime.now(timezone.utc) or user.disabled or user.role not in ROLES
                or not hmac.compare_digest(version, credential_version(user))):
            await self.repository.revoke_session(hash_token(token))
            raise GameError('unauthorized', '登录已失效，请重新登录')
        return user

    def require_role(self, user: User, role: str) -> None:
        if ROLES.get(user.role, -1) < ROLES[role]:
            raise GameError('forbidden', '当前账号没有此操作的权限')

    async def service(self, authorization: str, scope: str | None = None) -> ServiceIdentity:
        scheme, _, token = authorization.partition(' ')
        if scheme.lower() != 'bearer' or not token or len(token) > 512:
            raise GameError('unauthorized')
        identity = await self.repository.service(hash_token(token.strip()))
        if identity is None:
            raise GameError('unauthorized')
        if scope and scope not in identity.scopes:
            raise GameError('forbidden')
        return identity

    async def player(self, authorization: str, openid: str, superuser: str, ip: str = '') -> RequestContext:
        identity = await self.service(authorization, 'player')
        if identity.name != 'bot':
            raise GameError('forbidden')
        if not openid or len(openid) > 64 or openid.strip() != openid:
            raise GameError('invalid', '缺少有效的玩家身份')
        if superuser not in ('true', 'false'):
            raise GameError('invalid', '超管标记格式不正确')
        self.player_limiter.check(f'{identity.id}:{openid}')
        return RequestContext(kind='bot', subject=openid, superuser=superuser == 'true', ip=ip)

    async def login(self, username: str, password: str, previous_token: str, ip: str) -> tuple[dict, str]:
        self.login_limiter.check(username, ip)
        user = await self.repository.user(username=username)
        valid = await asyncio.to_thread(verify_password, password, user.password_hash if user else self._dummy_hash)
        if not valid or user is None or user.disabled or user.role not in ROLES:
            raise GameError('unauthorized', '账号或密码不正确，或账号不可用')
        now, token = datetime.now(timezone.utc), new_token()
        async with self.uow.transaction():
            fresh = await self.repository.user(user_id=user.id)
            if fresh is None or fresh.disabled or credential_version(fresh) != credential_version(user):
                raise GameError('unauthorized', '账号状态已改变，请重新登录')
            await self.repository.create_session(fresh.id, hash_token(token), credential_version(fresh), now,
                                                  now + timedelta(seconds=SESSION_SECONDS), hash_token(previous_token))
            await self.repository.audit(fresh.username, 'website.login', fresh.id, ip)
        self.login_limiter.success(username)
        data = fresh.public()
        data['last_login_at'] = now.isoformat()
        return {'user': data, 'csrf_token': csrf_token(token)}, token

    async def logout(self, user: User, token: str, ip: str) -> None:
        async with self.uow.transaction():
            await self.repository.revoke_session(hash_token(token))
            await self.repository.audit(user.username, 'website.logout', user.id, ip)

    async def change_password(self, user: User, current_password: str, password: str, ip: str) -> None:
        if not await asyncio.to_thread(verify_password, current_password, user.password_hash):
            raise GameError('invalid', '当前密码不正确')
        encoded = await asyncio.to_thread(hash_password, password)
        async with self.uow.transaction():
            if not await self.repository.password(user, encoded):
                raise GameError('unauthorized', '账号状态已改变，请重新登录')
            await self.repository.revoke_user_sessions(user.id)
            await self.repository.audit(user.username, 'website.password.change', user.id, ip)

    async def users(self, actor: User, q: str, page: int, size: int, role: str | None, disabled: bool | None) -> dict:
        self.require_role(actor, 'super')
        return await self.repository.users(q, page, size, role, disabled)

    async def _account_for_update(self, user_id: int, actor: User) -> User:
        fresh = await self.repository.user(user_id=actor.id)
        if (fresh is None or fresh.disabled or fresh.role != 'super'
                or credential_version(fresh) != credential_version(actor)):
            raise GameError('unauthorized', '账号权限已改变，请重新登录')
        target = await self.repository.user(user_id=user_id)
        if target is None:
            raise GameError('website_user_not_found', '网站账号不存在')
        return target

    async def update_user(self, actor: User, user_id: int, role: str, disabled: bool, ip: str) -> dict:
        async with self.uow.transaction():
            target = await self._account_for_update(user_id, actor)
            if target.id == actor.id and (disabled or role != 'super'):
                raise GameError('conflict', '不能禁用自己或降低自己的权限')
            if target.role == 'super' and not target.disabled and (disabled or role != 'super'):
                if await self.repository.superusers_count() <= 1:
                    raise GameError('conflict', '必须保留至少一个可用的超级管理员')
            before, after = {'role': target.role, 'disabled': target.disabled}, {'role': role, 'disabled': disabled}
            await self.repository.permissions(user_id, role, disabled)
            if before != after:
                await self.repository.revoke_user_sessions(user_id)
                await self.repository.audit(actor.username, 'website.user.update', user_id, ip, before=before, after=after)
            fresh = await self.repository.user(user_id=user_id)
            return fresh.public()

    async def reset_password(self, actor: User, user_id: int, password: str, ip: str) -> None:
        if user_id == actor.id:
            raise GameError('conflict', '请使用右上角的修改密码功能修改自己的密码')
        encoded = await asyncio.to_thread(hash_password, password)
        async with self.uow.transaction():
            target = await self._account_for_update(user_id, actor)
            await self.repository.password(target, encoded, conditional=False)
            await self.repository.revoke_user_sessions(user_id)
            await self.repository.audit(actor.username, 'website.password.reset', user_id, ip)

    async def create_superuser(self, username: str, password: str) -> dict:
        username = username.strip()
        if not username or len(username) > 64:
            raise GameError('invalid', '用户名须为 1～64 个字符')
        encoded = await asyncio.to_thread(hash_password, password)
        async with self.uow.transaction():
            if await self.repository.user(username=username):
                raise GameError('conflict', '账号已存在，请使用离线密码重置命令')
            user = await self.repository.create_user(username, encoded, 'super')
            await self.repository.audit('maintenance', 'website.user.bootstrap', user.id)
        return user.public()

    async def maintenance_password(self, username: str, password: str) -> None:
        encoded = await asyncio.to_thread(hash_password, password)
        async with self.uow.transaction():
            user = await self.repository.user(username=username)
            if user is None:
                raise GameError('website_user_not_found', '网站账号不存在')
            await self.repository.password(user, encoded, conditional=False)
            await self.repository.revoke_user_sessions(user.id)
            await self.repository.audit('maintenance', 'website.password.reset', user.id)
