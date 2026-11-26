"""Isolated spawn worker execution; receives only serialized rules and scenarios."""

from __future__ import annotations

import asyncio
import json
import logging
import multiprocessing
import os
import time
from contextlib import suppress

from . import compute
from .repository import TERMINAL

log = logging.getLogger(__name__)


def _worker(pipe, snapshot: dict, version: int, digest: str, body: dict):
    try:
        if hasattr(os, "nice"):
            with suppress(OSError):
                os.nice(5)
        report = compute.run(
            snapshot,
            version,
            digest,
            body,
            lambda done, total: pipe.send(("progress", done, total)),
        )
        pipe.send(("finished", report))
    except Exception as exc:
        log.exception("模拟计算失败")
        pipe.send(("failed", f"模拟计算失败：{type(exc).__name__}；请检查规则或缩小场景"))
    finally:
        pipe.close()


class SimulationExecutor:
    def __init__(self, repository, *, timeout=600):
        self.repository, self.timeout = repository, timeout
        self.processes = {}

    async def execute(self, job_id: int):
        context = multiprocessing.get_context("spawn")
        receive, send = context.Pipe(duplex=False)
        row, info = (self.repository.row(job_id), self.repository.get(job_id))
        process = context.Process(
            target=_worker,
            args=(
                send,
                json.loads(row["snapshot"]),
                info.rules_version,
                info.rules_digest,
                json.loads(row["request"]),
            ),
            daemon=True,
        )
        try:
            process.start()
            self.processes[job_id] = process
            send.close()
            started = time.monotonic()
            while True:
                if self.repository.get(job_id).status in TERMINAL:
                    return
                if time.monotonic() - started > self.timeout:
                    raise TimeoutError("任务超过运行时限")
                if receive.poll():
                    message = receive.recv()
                    if message[0] == "progress":
                        info.completed, info.total = message[1:]
                        info.progress = info.completed / info.total
                        self.repository.save(info)
                    elif message[0] == "finished":
                        info.status, info.progress, info.completed = ("finished", 1, info.total)
                        self.repository.save(info, message[1])
                        return
                    else:
                        info.status, info.message = ("failed", message[1])
                        self.repository.save(info)
                        return
                elif not process.is_alive():
                    raise RuntimeError("模拟进程意外退出")
                await asyncio.sleep(0.02)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            log.exception("模拟任务 %s 失败", job_id)
            if self.repository.get(job_id).status not in TERMINAL:
                info.status = "failed"
                info.message = (
                    "任务超过 10 分钟运行时限，请缩小场景"
                    if isinstance(exc, TimeoutError)
                    else "模拟进程异常退出，请重新提交"
                )
                self.repository.save(info)
        finally:

            async def cleanup():
                if process.pid is not None:
                    if process.is_alive():
                        process.terminate()
                    await asyncio.to_thread(process.join, 2)
                    if process.is_alive():
                        process.kill()
                        await asyncio.to_thread(process.join)
                    process.close()
                receive.close()
                send.close()
                self.processes.pop(job_id, None)

            cleanup_task = asyncio.create_task(cleanup())
            try:
                await asyncio.shield(cleanup_task)
            except asyncio.CancelledError:
                await cleanup_task
                raise
