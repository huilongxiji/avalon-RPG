"""令牌工具：只保存哈希值，比对时用固定时间比较。"""

from __future__ import annotations

import hashlib
import hmac
import secrets


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def same_hash(token: str, stored_hash: str) -> bool:
    return hmac.compare_digest(hash_token(token), stored_hash)


def new_token() -> str:
    return secrets.token_urlsafe(32)
