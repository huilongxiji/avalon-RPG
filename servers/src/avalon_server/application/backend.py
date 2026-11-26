"""HTTP application lifecycle. No ORM, worker or scheduler starts at module import."""

from contextlib import asynccontextmanager

from ..infrastructure.config import Settings
from ..infrastructure.database import SchemaMigrator
from ..infrastructure.locks import FileLock
from .container import ApplicationContainer


class BackendApplication:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.container = ApplicationContainer(settings)

    @asynccontextmanager
    async def lifespan(self, app):
        with FileLock(self.settings.data_dir / "locks/database.lock"):
            SchemaMigrator(self.settings.data_dir, self.settings.root / "sql/migrations").apply()
            await self.container.start()
            try:
                yield
            finally:
                await self.container.stop()

    def http_app(self):
        from ..interfaces.http.app import create_http_app

        return create_http_app(self.container, self.lifespan)


def create_app():
    return BackendApplication(Settings.load()).http_app()
