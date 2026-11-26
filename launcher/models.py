"""Declarative component definitions; constructing a service never starts it."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Service:
    name: str
    command: list[str]
    cwd: Path
    health: str = ""
    health_service: str = ""
    binary_source: Path | None = None
    config_path: Path | None = None
    health_kind: str = "json"
    key: str = ""
    dependencies: tuple[str, ...] = ()
    checks: tuple[tuple[str, str, str], ...] = ()
    watch_paths: tuple[Path, ...] = ()
    extra_env: tuple[tuple[str, str], ...] = ()
    unavailable_reason: str = ""
    reload_mode: str = "none"

    @property
    def setup_required(self) -> bool:
        return self.config_path is not None and not self.config_path.is_file()
