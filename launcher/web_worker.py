"""Stable web process: dependency preparation and Vite share the component process group/log.

Executed by ProcessRuntime using an absolute file path. No backend or bot starts here.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path


class WebWorker:
    def __init__(self, root: Path, npm: str, host: str, port: str) -> None:
        self.root, self.npm, self.host, self.port = root.resolve(), npm, host, port
        self.web = self.root / "web"
        self.stamp = self.root / "data/cache/npm/web-install.json"

    def signature(self) -> dict:
        return {
            "version": 1,
            "platform": sys.platform,
            **{
                name: hashlib.sha256((self.web / name).read_bytes()).hexdigest()
                for name in ("package.json", "package-lock.json")
            },
        }

    def prepare(self) -> None:
        if not self.web.resolve().is_relative_to(self.root):
            raise RuntimeError("web 目录指向项目外部，拒绝改写依赖")
        modules = self.web / "node_modules"
        if modules.is_symlink():
            raise RuntimeError("web/node_modules 是符号链接，拒绝执行 npm ci")
        signature = self.signature()
        try:
            previous = json.loads(self.stamp.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            previous = None
        if modules.is_dir() and previous == signature:
            return
        self.stamp.parent.mkdir(parents=True, exist_ok=True)
        self.stamp.unlink(missing_ok=True)
        print("正在安装网站锁定依赖（npm ci），日志保存在 web.log", flush=True)
        result = subprocess.call(
            [self.npm, "ci", "--no-audit", "--no-fund"], cwd=self.web, stdin=subprocess.DEVNULL
        )
        if result:
            raise RuntimeError(f"npm ci 失败，退出码 {result}")
        if not modules.is_dir() or self.signature() != signature:
            raise RuntimeError("网站依赖未完整安装或锁文件在安装期间改变")
        temporary = self.stamp.with_suffix(".tmp")
        temporary.write_text(
            json.dumps(signature, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        temporary.replace(self.stamp)

    def run(self) -> int:
        self.prepare()
        return subprocess.call(
            [
                self.npm,
                "run",
                "dev",
                "--",
                "--host",
                self.host,
                "--port",
                self.port,
                "--strictPort",
            ],
            cwd=self.web,
            stdin=subprocess.DEVNULL,
        )


def main(argv: list[str] | None = None) -> int:
    values = sys.argv[1:] if argv is None else argv
    if len(values) != 4:
        print("网站工作进程启动参数不完整", file=sys.stderr)
        return 2
    try:
        return WebWorker(Path(values[0]), *values[1:]).run()
    except (OSError, RuntimeError) as exc:
        print(str(exc), file=sys.stderr, flush=True)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
