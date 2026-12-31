"""Trusted event identity and administrator password login share the same account roles."""
from __future__ import annotations

import asyncio
import hmac
import secrets
import time
from collections import OrderedDict, deque
from datetime import datetime, timedelta, timezone
from urllib.parse import unquote

from avalon_contracts.errors import GameError

from .passwords import hash_password, verify_password
from .repository import IdentityRepository, Principal, User
from .tokens import hash_token, new_token

SESSION_SECONDS = 8 * 60 * 60
ROLES = {'user': 0, 'admin': 1}


def credential_version(user: User) -> str:
    return hash_token(f'{user.id}\0{user.username}\0{user.password_hash}\0{user.role}\0{user.openid or ""}')


def validate_openid(openid: str) -> None:
    if not 1 <= len(openid) <= 64 or openid != openid.strip() or not openid.isprintable():
        raise GameError('invalid', '玩家编号须为 1～64 个可打印字符，首尾不能有空格')
    if openid.startswith("session.") or "/" in openid or openid in {".", ".."}:
        raise GameError("invalid", "玩家编号不能使用保留的会话前缀或路径分隔符")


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
    def __init__(self, repository: IdentityRepository, uow):
        self.repository = repository
        self.uow = uow
        self.login_limiter = LoginLimiter()
        self.player_limiter = PlayerRateLimiter()
        self._dummy_hash = hash_password(secrets.token_urlsafe(32))

    @staticmethod
    def bearer(authorization: str) -> str:
        scheme, _, value = authorization.partition(" ")
        if (scheme.lower() != "bearer" or not value or not value.isascii() or len(value) > 768
                or any(c.isspace() for c in value)):
            raise GameError("unauthorized", "请提供有效的 Bearer 身份")
        return value

    def event_id(self, authorization: str) -> str:
        try:
            identifier = unquote(self.bearer(authorization), errors="strict")
        except UnicodeDecodeError as exc:
            raise GameError("unauthorized", "玩家身份编码无效") from exc
        validate_openid(identifier)
        return identifier

    async def authenticate(self, authorization: str, *, trusted: bool = False) -> Principal:
        raw = self.bearer(authorization)
        if raw.startswith("session."):
            digest = hash_token(raw)
            session = await self.repository.session(digest)
            if session is None:
                raise GameError("unauthorized", "登录已失效")
            expires_at, version, user = session
            if (expires_at <= datetime.now(timezone.utc) or user.disabled or user.role != "admin"
                    or not hmac.compare_digest(version, credential_version(user))):
                await self.repository.revoke_session(digest)
                raise GameError("unauthorized", "登录已失效")
        else:
            if not trusted:
                raise GameError("unauthorized", "此来源不能自行声明玩家身份")
            user = await self.repository.player(self.event_id(authorization))
            if not user or user.disabled or not user.openid or user.role not in ROLES:
                raise GameError("unauthorized", "尚未注册或账号已被禁用")
        return Principal(user)

    def require_role(self, user: User, role: str) -> None:
        if role not in ROLES or ROLES.get(user.role, -1) < ROLES[role]:
            raise GameError('forbidden', '当前账号没有此操作的权限')

    async def register_player(self, openid: str, platform_id: str | None, ip: str) -> dict:
        """Only trusted event sources may call this entry point."""
        validate_openid(openid)
        if platform_id:
            validate_openid(platform_id)
        async with self.uow.transaction():
            current = await self.repository.player(openid)
            linked = await self.repository.player(platform_id) if platform_id else None
            if linked and (not current or current.id != linked.id):
                raise GameError("conflict", "平台账号已绑定其他玩家")
            if current:
                if (current.openid != openid or current.disabled or not platform_id
                        or current.platform_user_id is not None):
                    raise GameError("conflict", "该玩家已注册或已绑定")
                await self.repository.link_platform(current.id, platform_id)
                await self.repository.audit(current.username, "account.link", current.id, ip)
                user = await self.repository.user(user_id=current.id)
            else:
                if await self.repository.user(username=openid):
                    raise GameError("conflict", "该账号名已存在，请由管理员核对绑定")
                # This marker cannot pass the password verifier. Website access requires
                # an administrator to explicitly set a password after a role change.
                user = await self.repository.create_user(openid, "!", "user", openid, platform_id)
                await self.repository.audit(user.username, "account.register", user.id, ip)
        return {"user": user.public()}

    async def _check_binding(self, openid: str) -> None:
        if await self.repository.player(openid):
            raise GameError("conflict", "该玩家已绑定账号")

    async def login(self, username: str, password: str, ip: str) -> tuple[dict, str]:
        self.login_limiter.check(username, ip)
        user = await self.repository.user(username=username)
        valid = await asyncio.to_thread(verify_password, password, user.password_hash if user else self._dummy_hash)
        if not valid or user is None or user.disabled or user.role not in ROLES:
            raise GameError('unauthorized', '账号或密码不正确，或账号不可用')
        self.require_role(user, 'admin')
        now, token = datetime.now(timezone.utc), "session." + new_token()
        async with self.uow.transaction():
            fresh = await self.repository.user(user_id=user.id)
            if fresh is None or fresh.disabled or credential_version(fresh) != credential_version(user):
                raise GameError('unauthorized', '账号状态已改变，请重新登录')
            await self.repository.create_session(fresh.id, hash_token(token), credential_version(fresh), now,
                                                  now + timedelta(seconds=SESSION_SECONDS), login=True)
            await self.repository.audit(fresh.username, 'website.login', fresh.id, ip)
        self.login_limiter.success(username)
        data = fresh.public()
        data['last_login_at'] = now.isoformat()
        return {'user': data}, token

    async def logout(self, user: User, token: str, ip: str) -> None:
        async with self.uow.transaction():
            if token.startswith("session."):
                await self.repository.revoke_session(hash_token(token))
            await self.repository.audit(user.username, 'account.logout', user.id, ip)

    async def change_password(self, user: User, current_password: str, password: str, ip: str) -> None:
        if not await asyncio.to_thread(verify_password, current_password, user.password_hash):
            raise GameError('invalid', '当前密码不正确')
        encoded = await asyncio.to_thread(hash_password, password)
        async with self.uow.transaction():
            if not await self.repository.password(user, encoded):
                raise GameError('unauthorized', '账号状态已改变，请重新登录')
            await self.repository.revoke_user_sessions(user.id)
            await self.repository.audit(user.username, 'account.password.change', user.id, ip)

    async def users(self, actor: User, q: str, page: int, size: int, role: str | None, disabled: bool | None) -> dict:
        self.require_role(actor, 'admin')
        return await self.repository.users(q, page, size, role, disabled)

    async def _account_for_update(self, user_id: int, actor: User) -> User:
        fresh = await self.repository.user(user_id=actor.id)
        if (fresh is None or fresh.disabled or fresh.role != 'admin'
                or credential_version(fresh) != credential_version(actor)):
            raise GameError('unauthorized', '账号权限已改变，请重新登录')
        target = await self.repository.user(user_id=user_id)
        if target is None:
            raise GameError('website_user_not_found', '账号不存在')
        return target

    async def update_user(self, actor: User, user_id: int, role: str, disabled: bool, ip: str) -> dict:
        if role not in ROLES:
            raise GameError('invalid', '角色只能是 admin 或 user')
        async with self.uow.transaction():
            target = await self._account_for_update(user_id, actor)
            if target.id == actor.id and (disabled or role != 'admin'):
                raise GameError('conflict', '不能禁用自己或降低自己的权限')
            if target.role == 'admin' and not target.disabled and (disabled or role != 'admin'):
                if await self.repository.admins_count() <= 1:
                    raise GameError('conflict', '必须保留至少一个可用的管理员')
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

    async def create_admin(self, username: str, password: str, openid: str | None = None) -> dict:
        return await self._create_account(username, password, 'admin', openid)

    async def create_user(self, username: str, openid: str) -> dict:
        return await self._create_account(username, new_token(), 'user', openid)

    async def _create_account(self, username: str, password: str, role: str, openid: str | None) -> dict:
        username = username.strip()
        if not username or len(username) > 64:
            raise GameError('invalid', '用户名须为 1～64 个字符')
        if openid is not None:
            validate_openid(openid)
        encoded = await asyncio.to_thread(hash_password, password)
        async with self.uow.transaction():
            if await self.repository.user(username=username):
                raise GameError('conflict', '该账号已存在')
            if openid is not None:
                await self._check_binding(openid)
            user = await self.repository.create_user(username, encoded, role, openid)
            await self.repository.audit('maintenance', 'account.bootstrap', user.id, role=role)
        return user.public()

    async def bind_player(self, username: str, openid: str) -> None:
        validate_openid(openid)
        async with self.uow.transaction():
            user = await self.repository.user(username=username)
            if not user or user.disabled:
                raise GameError("website_user_not_found", "找不到可用账号")
            await self._check_binding(openid)
            if not await self.repository.bind(user.id, openid):
                raise GameError("conflict", "该账号已绑定其他玩家")
            await self.repository.revoke_user_sessions(user.id)
            await self.repository.audit("maintenance", "account.bind", user.id)

    async def set_player_role(self, player_id: str, role: str, actor: User | None = None, ip: str = "") -> dict:
        if role not in ROLES:
            raise GameError("invalid", "角色只能是 admin 或 user")
        async with self.uow.transaction():
            target = await self.repository.player(player_id)
            if not target:
                raise GameError("not_found", "找不到对应的注册玩家")
            if actor is not None:
                return await self.update_user(actor, target.id, role, target.disabled, ip)
            if (target.role == "admin" and not target.disabled and role != "admin"
                    and await self.repository.admins_count() <= 1):
                raise GameError("conflict", "必须保留至少一个可用的管理员")
            await self.repository.permissions(target.id, role, target.disabled)
            await self.repository.revoke_user_sessions(target.id)
            await self.repository.audit("maintenance", "account.role", target.id, role=role)
            return (await self.repository.user(user_id=target.id)).public()

    async def maintenance_password(self, username: str, password: str) -> None:
        encoded = await asyncio.to_thread(hash_password, password)
        async with self.uow.transaction():
            user = await self.repository.user(username=username)
            if user is None:
                raise GameError('website_user_not_found', '账号不存在')
            await self.repository.password(user, encoded, conditional=False)
            await self.repository.revoke_user_sessions(user.id)
            await self.repository.audit('maintenance', 'website.password.reset', user.id)
