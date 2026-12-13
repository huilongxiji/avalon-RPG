"""从后端同步 SDK 用的接口定义副本到 src/sdk/_contracts；--check 只比对不写入。

后端改了接口（servers/src/avalon_contracts）后在本目录执行：
    uv run python tools/sync_sdk.py
"""

from __future__ import annotations

import sys
from pathlib import Path

BOT = Path(__file__).resolve().parents[1]
SOURCE = BOT.parents[1] / "servers" / "src" / "avalon_contracts"
TARGET = BOT / "src" / "sdk" / "_contracts"
FILES = {"game.py": "api/game.py", "errors.py": "errors.py", "common.py": "common.py"}
HEADER = "# 由 tools/sync_sdk.py 从 servers/src/avalon_contracts/{} 复制，不要直接修改。\n"


def expected() -> dict[str, str]:
    return {name: HEADER.format(src) + (SOURCE / src).read_text(encoding="utf-8") for name, src in FILES.items()}


def main(check: bool = False) -> int:
    stale = [name for name, text in expected().items()
             if not (TARGET / name).is_file() or (TARGET / name).read_text(encoding="utf-8") != text]
    if check:
        print("SDK 接口定义与后端一致" if not stale else "需要同步：" + "、".join(stale))
        return 1 if stale else 0
    TARGET.mkdir(parents=True, exist_ok=True)
    (TARGET / "__init__.py").write_text('"""后端接口定义的副本（tools/sync_sdk.py 生成）。"""\n', encoding="utf-8")
    for name, text in expected().items():
        (TARGET / name).write_text(text, encoding="utf-8")
    print(f"已同步 {len(FILES)} 个接口定义文件")
    return 0


if __name__ == "__main__":
    sys.exit(main(check="--check" in sys.argv[1:]))
