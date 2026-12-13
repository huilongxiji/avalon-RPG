"""SDK 的错误：后端返回的业务错误和网络错误都转成 ApiError。"""

from __future__ import annotations

from ._contracts.errors import ERROR_MESSAGES, GameError, message_of


class ApiError(GameError):
    """后端拒绝了请求：code 供程序判断（confirm、cooldown、full…），message 是中文提示，detail 是附加数据。"""


class Unavailable(ApiError):
    """后端连不上、超时或返回了无法识别的内容。"""

    def __init__(self, message: str | None = None, **detail) -> None:
        super().__init__("unavailable", message or "游戏服务暂时无法访问，请稍后再试", **detail)


__all__ = ["ERROR_MESSAGES", "ApiError", "Unavailable", "message_of"]
