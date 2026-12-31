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
                SchemaMigrator(settings.data_dir, settings.migrations_dir).apply()
            server_dir = settings.resolved_server_dir
            uvicorn.run(
                "avalon_server.application.backend:create_app",
                factory=True,
                host=settings.host,
                port=settings.port,
                workers=1,
                proxy_headers=False,  # 授信来源按直连地址判断，不信任转发头。
                reload=reload,
                reload_dirs=[str(server_dir / "src")]
                if reload
                else None,
            )
        return 0
