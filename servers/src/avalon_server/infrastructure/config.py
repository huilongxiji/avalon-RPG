"""Backend configuration. Loading configuration never starts components or opens databases."""

from __future__ import annotations

import os
import secrets
from dataclasses import dataclass, field
from pathlib import Path

from avalon_contracts.envfile import load_env


@dataclass(frozen=True)
class Settings:
    root: Path
    data_dir: Path
    host: str = "127.0.0.1"
    port: int = 7900
    service_tokens: dict[str, str] = field(default_factory=dict)
    web_cookie_secure: bool = False
    sim_workers: int = 2

    @classmethod
    def load(cls, root: Path | None = None) -> Settings:
        root = (root or Path(__file__).resolve().parents[4]).resolve()
        load_env(root / "servers" / ".env")
        tokens = {}
        for name in ("bot", "sim"):
            value = os.environ.get(f"AVALON_{name.upper()}_TOKEN", "").strip()
            if value and not value.startswith("请改成"):
                tokens[name] = value
        # A separate data directory is useful for isolated verification; production defaults to root/data.
        data_dir = Path(os.environ.get("AVALON_DATA_DIR") or root / "data").resolve()
        port = int(os.environ.get("AVALON_API_PORT") or 7900)
        if not 1 <= port <= 65535:
            raise ValueError("AVALON_API_PORT 必须在 1 到 65535 之间")
        return cls(
            root,
            data_dir,
            os.environ.get("AVALON_API_HOST") or "127.0.0.1",
            port,
            tokens,
            os.environ.get("AVALON_WEB_COOKIE_SECURE", "").lower() in {"1", "true", "yes"},
        )


class EnvironmentFile:
    """Initializes only the backend configuration; credentials never appear in logs."""

    def __init__(self, server_dir: Path) -> None:
        self.path = server_dir / ".env"
        self.example = server_dir / ".env.example"

    def prepare(self) -> None:
        lines = (
            (self.path if self.path.exists() else self.example)
            .read_text(encoding="utf-8")
            .splitlines()
        )
        names = {f"AVALON_{name}_TOKEN" for name in ("BOT", "SIM")}
        seen = set()
        result = []
        for line in lines:
            key, _, value = line.partition("=")
            key = key.strip()
            if key == "AVALON_INTERNAL_TOKEN":
                continue
            if key in names:
                seen.add(key)
                value = value.split(" #", 1)[0].strip().strip("\"'")
                if not value or value.startswith("请改成"):
                    line = f"{key}={secrets.token_urlsafe(32)}"
            result.append(line)
        result.extend(f"{key}={secrets.token_urlsafe(32)}" for key in sorted(names - seen))
        text = "\n".join(result) + "\n"
        if not self.path.exists() or self.path.read_text(encoding="utf-8") != text:
            # Temporary file and rename avoid a partial configuration on interruption.
            temporary = self.path.with_suffix(".env.tmp")
            temporary.write_text(text, encoding="utf-8")
            temporary.chmod(0o600)
            temporary.replace(self.path)
