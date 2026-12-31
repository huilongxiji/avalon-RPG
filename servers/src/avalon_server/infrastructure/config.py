"""Backend configuration. Loading configuration never starts components or opens databases."""

from __future__ import annotations

import os
from dataclasses import dataclass
from ipaddress import ip_address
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
    identity_sources: tuple[str, ...] = ("127.0.0.1", "::1")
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
        sources = os.environ.get("AVALON_IDENTITY_SOURCES", "127.0.0.1,::1")
        identity_sources = tuple(str(ip_address(ip.strip())) for ip in sources.split(",") if ip.strip())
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
            identity_sources=identity_sources,
            server_dir=srv,
            cors_origins=cors_origins,
        )


class EnvironmentFile:
    """Initializes only the backend configuration; credentials never appear in logs."""

    def __init__(self, server_dir: Path) -> None:
        self.path = server_dir / ".env"
        self.example = server_dir / ".env.example"

    def prepare(self) -> None:
        # Never modify an existing operator configuration.
        if self.path.exists():
            return
        temporary = self.path.with_suffix(".env.tmp")
        temporary.write_text(self.example.read_text(encoding="utf-8"), encoding="utf-8")
        temporary.chmod(0o600)
        temporary.replace(self.path)
