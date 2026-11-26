"""Direct event subscriptions and continuously authorized simulation progress."""
import asyncio

from avalon_contracts.common import ApiResponse
from avalon_contracts.errors import GameError
from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from avalon_server.domains.identity.service import COOKIE_NAME

from .auth import check_origin, container

router = APIRouter()


@router.websocket('/ws/live')
async def live(ws: WebSocket) -> None:
    identity, events = container(ws).identity, container(ws).events
    token = ws.cookies.get(COOKIE_NAME, '')
    try:
        check_origin(ws)
        await identity.session(token)
    except GameError:
        await ws.close(code=1008)
        return
    await ws.accept()
    queue = events.subscribe()
    try:
        while True:
            await identity.session(token)
            try:
                event = await asyncio.wait_for(queue.get(), timeout=5)
            except TimeoutError:
                continue
            await identity.session(token)
            # Per-owner job progress is available only through /ws/sim/{job_id}.
            if event.type.startswith('sim.'):
                continue
            await ws.send_text(event.model_dump_json())
    except (WebSocketDisconnect, OSError):
        pass
    except GameError:
        await ws.close(code=1008)
    finally:
        events.unsubscribe(queue)


@router.websocket('/ws/sim/{job_id}')
async def simulation(ws: WebSocket, job_id: int) -> None:
    identity, simulation = container(ws).identity, container(ws).simulation
    authorization = ws.headers.get('authorization', '')
    accepted, previous = False, None
    try:
        while True:
            caller = await identity.service(authorization, 'sim')
            job = simulation.get(job_id, str(caller.id))
            result = ApiResponse.success(job).model_dump(mode='json')
            if not accepted:
                await ws.accept()
                accepted = True
            if result != previous:
                await ws.send_json(result)
                previous = result
            if result['data']['status'] in {'finished', 'failed', 'cancelled'}:
                await ws.close(code=1000)
                return
            await asyncio.sleep(.5)
    except (WebSocketDisconnect, OSError):
        pass
    except GameError:
        await ws.close(code=1008)
