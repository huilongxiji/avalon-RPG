"""Backend configuration. Loading configuration never starts components or opens databases."""

from __future__ import annotations

import os
import secrets
from dataclasses import dataclass, field
from pathlib import Path

from avalon_contracts.envfile import load_env

DEFAULT_SERVER_DIR = Path(__file__).resolve().parents[3]


def _parse_origins(raw: str) -> tuple[str, ...]:
    items = []
    for part in raw.split(","):
        origin = part.strip().rstrip("/")
        if origin:
            items.append(origin)
    return tuple(dict.fromkeys(items))


@dataclass(frozen=True)
class Settings:
    root: Path
    data_dir: Path
    host: str = "127.0.0.1"
    port: int = 7900
    service_tokens: dict[str, str] = field(default_factory=dict)
    web_cookie_secure: bool = False
    sim_workers: int = 2
    server_dir: Path | None = None
    cors_origins: tuple[str, ...] = ()

    @property
    def resolved_server_dir(self) -> Path:
        if self.server_dir is not None:
            return self.server_dir
        candidate = self.root / "servers"
        return candidate if candidate.is_dir() else DEFAULT_SERVER_DIR

    @property
    def migrations_dir(self) -> Path:
        inside = self.resolved_server_dir / "sql/migrations"
        return inside if inside.is_dir() else self.root / "sql/migrations"

    @property
    def rules_dir(self) -> Path:
        return self.resolved_server_dir / "resources/rules"

    @classmethod
    def load(cls, root: Path | None = None, *, server_dir: Path | None = None) -> Settings:
        srv = (
            server_dir.resolve()
            if server_dir is not None
            else (root / "servers").resolve()
            if root is not None and (root / "servers").is_dir()
            else DEFAULT_SERVER_DIR
        )
        resolved_root = (root or srv.parent).resolve()
        load_env(srv / ".env")
        tokens = {}
        for name in ("bot", "sim"):
            value = os.environ.get(f"AVALON_{name.upper()}_TOKEN", "").strip()
            if value and not value.startswith("请改成"):
                tokens[name] = value
        data_dir = Path(os.environ.get("AVALON_DATA_DIR") or resolved_root / "data").resolve()
        port = int(os.environ.get("AVALON_API_PORT") or 7900)
        if not 1 <= port <= 65535:
            raise ValueError("AVALON_API_PORT 必须在 1 到 65535 之间")
        cors_origins = _parse_origins(os.environ.get("AVALON_CORS_ORIGINS", ""))
        return cls(
            resolved_root,
            data_dir,
            os.environ.get("AVALON_API_HOST") or "127.0.0.1",
            port,
            tokens,
            os.environ.get("AVALON_WEB_COOKIE_SECURE", "").lower() in {"1", "true", "yes"},
            server_dir=srv,
            cors_origins=cors_origins,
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
            temporary = self.path.with_suffix(".env.tmp")
            temporary.write_text(text, encoding="utf-8")
            temporary.chmod(0o600)
            temporary.replace(self.path)
