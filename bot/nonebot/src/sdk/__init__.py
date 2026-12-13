"""阿瓦隆后端 API 的内置 SDK。机器人插件只通过它访问后端；本包不依赖 NoneBot。

    client = AvalonClient("http://127.0.0.1:7900", token)
    me = client.player(openid, request_id=rid)
    data = await me.role.checkin()

接口定义在 _contracts（tools/sync_sdk.py 从后端同步）。
"""

from ._contracts.common import Health
from ._contracts.game import BY_KEY, OPERATIONS, Operation
from .client import AvalonClient, Player
from .errors import ApiError, Unavailable

__all__ = ["BY_KEY", "OPERATIONS", "ApiError", "AvalonClient", "Health", "Operation", "Player", "Unavailable"]
