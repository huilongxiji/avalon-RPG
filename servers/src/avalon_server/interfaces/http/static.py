"""Optional built website assets; API and documentation paths never receive the SPA fallback."""
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException
from starlette.types import Scope


class WebsiteFiles(StaticFiles):
    async def get_response(self, path: str, scope: Scope):
        try:
            return await super().get_response(path, scope)
        except HTTPException as exc:
            first = path.split('/', 1)[0]
            last = path.rsplit('/', 1)[-1]
            if exc.status_code != 404 or first in {'api', 'ws', 'docs', 'redoc', 'health', 'openapi.json'} or '.' in last:
                raise
            return await super().get_response('index.html', scope)


def mount_web(app: FastAPI, data_dir: Path) -> bool:
    dist = data_dir / 'web' / 'dist'
    if not (dist / 'index.html').is_file():
        return False
    app.mount('/', WebsiteFiles(directory=dist, html=True), name='web')
    return True
