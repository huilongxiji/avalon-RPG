"""帮助菜单：条目、分组和顺序照搬旧版（见 help_entries.py），图片画不出来时发同样内容的文字。"""

from __future__ import annotations

from .help_entries import HELP

GROUP_ORDER = ("角色", "背包", "交易", "副本", "其他", "超管")


def _usage(entry: dict, prefix: str) -> str:
    return " / ".join(f"{prefix}{name} {entry['args']}".rstrip() for name in entry["names"])


def _grouped(superuser: bool) -> list[tuple[str, list[dict]]]:
    buckets: dict[str, list[dict]] = {name: [] for name in GROUP_ORDER}
    for entry in HELP:
        if entry["superuser"] and not superuser:
            continue
        buckets.setdefault(entry["group"], []).append(entry)
    return [(name, items) for name, items in buckets.items() if items]


def format_help(*, superuser: bool = False, prefix: str = "") -> str:
    """旧版 format_help：帮助图片画不出来时发这段文字。"""
    parts = ["指令菜单", f"前缀：{prefix or '（无）'}", "<尖括号>必填  [方括号]可选"]
    for title, entries in _grouped(superuser):
        parts.extend(["", f"【{title}】"])
        for entry in entries:
            parts.append(_usage(entry, prefix))
            if entry["desc"]:
                parts.append("  " + entry["desc"].replace("{prefix}", prefix))
    return "\n".join(parts)


def render_help(*, superuser: bool = False, prefix: str = ""):
    # 延迟加载 Pillow，纯 HTTP 指令客户端无需图片依赖。
    from .help_layout import HelpItem, HelpPage, HelpSection, render

    sections = tuple(
        HelpSection(title, "", tuple(HelpItem(_usage(e, prefix), e["desc"].replace("{prefix}", prefix)) for e in entries))
        for title, entries in _grouped(superuser)
    )
    return render(HelpPage("指令菜单", f"前缀：{prefix or '（无）'}", "<尖括号>必填  [方括号]可选", sections))
