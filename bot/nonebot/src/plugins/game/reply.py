"""机器人回复的统一描述：文字 / Markdown 卡片、按钮、是否引用原消息。不依赖 NoneBot。"""

from __future__ import annotations

from dataclasses import dataclass

from tool.markdown import code_card


@dataclass(frozen=True)
class Button:
    label: str
    data: str
    action: int = 2        # 1 回调，2 发送指令
    permission: int = 2    # 2 所有人可点，0 只有 users 可点
    users: tuple[str, ...] = ()


@dataclass(frozen=True)
class Reply:
    text: str = ''
    markdown: bool = False   # False 发普通文字
    header: bool = True      # 群聊 Markdown 前面加「头像 | 艾特」
    rows: tuple[tuple[Button, ...], ...] = ()
    quote: bool = False      # 文字前引用触发的消息（超管指令出错时）
    silent: bool = False     # 不回复
    image_help: bool = False
    superuser: bool = False
    prefix: str = ''


def text(message: str, *, quote: bool = False) -> Reply:
    return Reply(message, quote=quote)


def card(body: str, *rows: tuple[Button, ...], header: bool = True) -> Reply:
    return Reply(body, markdown=True, header=header, rows=rows)


def facts(title: str, lines: list[str], *rows: tuple[Button, ...]) -> Reply:
    """旧版 finish_facts：### 标题 + 每行一个「- 」。"""
    return card('\n'.join([f'### {title}', '', *[f'- {line}' for line in lines]]), *rows)


def code(title: str, rows: list[str], *, before: str = '') -> Reply:
    """旧版代码块卡片：### 标题 + ```json 代码块。"""
    return card(code_card(title, rows, before=before))


SILENT = Reply(silent=True)
