"""Standalone runner; its instance lock remains held across development worker reloads."""

from __future__ import annotations

import os
import sys

import uvicorn

from ..infrastructure.config import Settings
from ..infrastructure.database import SchemaMigrator
from ..infrastructure.locks import FileLock


class BackendRunner:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def run(self, *, reload: bool = False) -> int:
        settings = self.settings
        cache = settings.data_dir / "cache/python"
        sys.pycache_prefix = str(cache)
        os.environ["PYTHONPYCACHEPREFIX"] = str(cache)
        with FileLock(settings.data_dir / "locks/backend.lock"):
            with FileLock(settings.data_dir / "locks/database.lock"):
                SchemaMigrator(settings.data_dir, settings.root / "sql/migrations").apply()
            server_dir = settings.root / "servers"
            uvicorn.run(
                "avalon_server.application.backend:create_app",
                factory=True,
                host=settings.host,
                port=settings.port,
                workers=1,
                reload=reload,
                reload_dirs=[
                    str(server_dir / path) for path in ("src", "engine/src", "contracts/src")
                ]
                if reload
                else None,
            )
        return 0
