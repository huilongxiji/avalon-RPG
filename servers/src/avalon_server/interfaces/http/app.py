"""HTTP framework composition. Backend lifecycle is injected by the application."""
from __future__ import annotations

import json
import logging
from typing import Annotated

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.responses import HTMLResponse, JSONResponse
from starlette.exceptions import HTTPException

from avalon_contracts.common import ApiResponse
from avalon_contracts.errors import GameError
from avalon_server.domains.identity.repository import User

from . import (
    accounts,
    game,
    rule_excel,
    rules,
    shop,
    simulation,
    sponsor_gems,
    statistics,
    system,
    tags,
    websockets,
)
from .auth import admin_user
from .static import mount_web

log = logging.getLogger('avalon_server.http')

_FIELD_NAMES = {"name": "名称", "slot": "部位", "price": "价格", "stats": "属性", "damage_type": "伤害类型",
                "sets": "套装", "expr": "原式", "params": "变量", "title": "中文名称", "id": "编号"}


def _message(error: dict) -> str:
    """把数据校验的英文提示换成中文。"""
    ctx = error.get("ctx") or {}
    kind = error.get("type", "")
    table = {
        "missing": "必须填写",
        "greater_than_equal": f"不能小于 {ctx.get('ge')}",
        "greater_than": f"要大于 {ctx.get('gt')}",
        "less_than_equal": f"不能大于 {ctx.get('le')}",
        "string_pattern_mismatch": "格式不对：只能用中文、字母、数字和下划线，不能以数字或下划线开头",
        "string_too_short": "不能为空",
        "string_too_long": f"最多 {ctx.get('max_length')} 个字",
        "too_short": f"至少要 {ctx.get('min_length')} 个",
        "too_long": f"最多 {ctx.get('max_length')} 个",
        "literal_error": f"只能是：{ctx.get('expected')}",
        "int_parsing": "要填整数", "int_from_float": "要填整数",
        "float_parsing": "要填数字", "bool_parsing": "要选是或否",
        "string_type": "要填文字", "dict_type": "格式不对", "list_type": "格式不对",
    }
    return table.get(kind, "格式不对")



def create_http_app(container, lifespan=None) -> FastAPI:
    app = FastAPI(title='阿瓦隆 API', version='1.0.0', lifespan=lifespan,
                  docs_url=None, redoc_url=None, openapi_url=None, openapi_tags=tags.OPENAPI_TAGS)
    app.state.container = container
    cors_origins = getattr(container.settings, 'cors_origins', ())
    if cors_origins:
        wildcard = '*' in cors_origins
        app.add_middleware(
            CORSMiddleware,
            allow_origins=[] if wildcard else list(cors_origins),
            allow_origin_regex=r'https?://.*' if wildcard else None,
            allow_credentials=False,
            expose_headers=["Authorization"],
            allow_methods=['GET', 'POST', 'PUT', 'PATCH', 'DELETE', 'OPTIONS'],
            allow_headers=[
                'Content-Type',
                'Authorization',
                'Idempotency-Key',
            ],
        )

    @app.middleware('http')
    async def website_headers(request: Request, call_next):
        response = await call_next(request)
        if request.url.path.startswith(('/api/', '/docs', '/redoc', '/openapi.json')):
            response.headers['Cache-Control'] = 'no-store'
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['Referrer-Policy'] = 'same-origin'
        response.headers['X-Frame-Options'] = 'DENY'
        return response

    @app.exception_handler(GameError)
    async def game_error(_: Request, exc: GameError):
        status = {'unauthorized': 401, 'forbidden': 403, 'unavailable': 503,
                  'rate_limited': 429, 'conflict': 409, 'rules_conflict': 409,
                  'not_found': 404, 'website_user_not_found': 404}.get(exc.code, 400)
        return JSONResponse(
            status_code=status,
            content=ApiResponse.failure(exc.code, exc.message, **exc.detail).model_dump(mode="json"),
            headers={"WWW-Authenticate": "Bearer"} if status == 401 else None,
        )

    @app.exception_handler(RequestValidationError)
    async def invalid(_: Request, exc: RequestValidationError):
        problems = []
        for error in exc.errors():
            where = '、'.join(_FIELD_NAMES.get(str(p), str(p)) for p in error.get('loc', ())[1:]) or '提交的内容'
            problems.append(f'{where}：{_message(error)}')
        body = ApiResponse.failure('invalid', '填写的内容不正确：' + '；'.join(problems), problems=problems)
        return JSONResponse(status_code=422, content=body.model_dump(mode='json'))

    @app.exception_handler(HTTPException)
    async def http_error(_: Request, exc: HTTPException):
        code = {404: 'not_found', 405: 'method_not_allowed', 401: 'unauthorized', 403: 'forbidden'}.get(exc.status_code, 'invalid')
        body = ApiResponse.failure(code, str(exc.detail))
        return JSONResponse(status_code=exc.status_code, content=body.model_dump(mode='json'), headers=exc.headers)

    @app.exception_handler(Exception)
    async def unexpected(_: Request, exc: Exception):
        log.exception('未处理的请求错误', exc_info=exc)
        return JSONResponse(status_code=500, content=ApiResponse.failure('internal').model_dump(mode='json'))

    @app.get('/health/live', tags=[tags.HEALTH], include_in_schema=False)
    async def live():
        return {'ok': True}

    @app.get('/health/ready', tags=[tags.HEALTH], include_in_schema=False)
    async def ready():
        ok = bool(container.ready and (await container.health())['ok'])
        return JSONResponse(status_code=200 if ok else 503, content={'ok': ok})

    @app.get('/openapi.json', tags=[tags.ADMIN], include_in_schema=False)
    async def openapi(user: Annotated[User, Depends(admin_user)]):
        return JSONResponse(app.openapi())

    @app.get('/docs', tags=[tags.ADMIN], include_in_schema=False)
    async def docs(user: Annotated[User, Depends(admin_user)]):
        # A browser would not forward the initial Bearer header to a second schema request.
        return get_swagger_ui_html(openapi_url='', title='阿瓦隆 API 文档',
                                   swagger_ui_parameters={'spec': app.openapi(), 'validatorUrl': None})

    @app.get('/redoc', tags=[tags.ADMIN], include_in_schema=False)
    async def redoc(user: Annotated[User, Depends(admin_user)]):
        spec = json.dumps(app.openapi(), ensure_ascii=True).replace('<', r'\u003c')
        return HTMLResponse(f"""<!doctype html><html lang="zh-CN">
            <head><meta charset="utf-8"><title>阿瓦隆 API 文档</title></head>
            <body style="margin:0"><div id="redoc"></div>
            <script src="https://cdn.jsdelivr.net/npm/redoc@2/bundles/redoc.standalone.js"></script>
            <script>Redoc.init({spec}, {{}}, document.getElementById('redoc'))</script></body></html>""")

    for router in (accounts.router, rules.router, rule_excel.router, game.router, simulation.router,
                   statistics.router, system.router, websockets.router, sponsor_gems.router, shop.router):
        app.include_router(router)
    mount_web(app, container.settings.data_dir)
    return app
