"""QQ 原生 Markdown 消息工具（沿用旧版官机 tool）：按钮、键盘、弹窗、权限、艾特、蓝字、文字排版。

MessageSegmentPlus 依赖 OneBot 适配器，按需导入；其余为纯排版，不需要 NoneBot。
"""

from .at_user import AtUser
from .blue import BlueLink
from .button import Button, build_buttons_json
from .constants import ActionType, PermissionType, Style
from .keyboard import Keyboard
from .modal import Modal
from .permission import Permission
from .text import code_card, paginate, plain_text

__all__ = [
    "ActionType", "AtUser", "BlueLink", "Button", "Keyboard", "MessageSegmentPlus", "Modal", "Permission",
    "PermissionType", "Style", "build_buttons_json", "build_markdown", "code_card", "paginate", "plain_text",
]


def build_markdown(body: str, buttons: list[dict] | None = None) -> dict:
    """完整的 markdown 消息体（正文 + 一行按钮）。"""
    data: dict = {"markdown": {"content": body}, "keyboard": {"content": {"rows": []}}}
    if buttons:
        data["keyboard"]["content"]["rows"].append({"buttons": buttons})
    return data


def __getattr__(name: str):
    if name == "MessageSegmentPlus":
        from .segment import MessageSegmentPlus
        return MessageSegmentPlus
    raise AttributeError(name)
