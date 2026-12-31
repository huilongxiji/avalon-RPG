"""Direct event subscriptions and continuously authorized simulation progress."""
import asyncio

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from avalon_contracts.common import ApiResponse
from avalon_contracts.errors import GameError

from .auth import authorization, check_origin, container, trusted_event_source

router = APIRouter()


@router.websocket('/ws/live')
async def live(ws: WebSocket) -> None:
    identity, events = container(ws).identity, container(ws).events
    try:
        check_origin(ws)
        auth = authorization(ws)

        async def verify_admin():
            caller = await identity.authenticate(auth, trusted=trusted_event_source(ws))
            if caller.role != "admin":
                raise GameError("forbidden")

        await verify_admin()
    except GameError:
        await ws.close(code=1008)
        return
    await ws.accept()
    queue = events.subscribe()
    try:
        while True:
            await verify_admin()
            try:
                event = await asyncio.wait_for(queue.get(), timeout=5)
            except TimeoutError:
                continue
            await verify_admin()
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
    accepted, previous = False, None
    try:
        check_origin(ws)
        auth = authorization(ws)
        while True:
            caller = await identity.authenticate(auth, trusted=trusted_event_source(ws))
            job = simulation.get(job_id, caller.owner)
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
