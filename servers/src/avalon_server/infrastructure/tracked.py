"""Transaction-scoped economy recording for ORM aggregates.

The active recorder belongs to the application instance and current asyncio task.
Model code never imports a domain service or inherits a parent's recorder in a child task.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any, Protocol


class EconomyRecorder(Protocol):
    async def emit(self, kind: str, openid: str, **data: Any) -> None: ...


@dataclass(frozen=True)
class RecordingScope:
    recorder: EconomyRecorder
    experience_for_level: Callable[[int], int]
    task: asyncio.Task | None


_recording: ContextVar[RecordingScope | None] = ContextVar("economy_recording", default=None)


@contextmanager
def record_economy(
    recorder: EconomyRecorder, experience_for_level: Callable[[int], int]
) -> Iterator[None]:
    token = _recording.set(RecordingScope(recorder, experience_for_level, asyncio.current_task()))
    try:
        yield
    finally:
        _recording.reset(token)


class EconomyTracked:
    """Persist a resource delta in the same core transaction as the changed aggregate."""

    async def save(self, *args, **kwargs):
        scope = _recording.get()
        if scope is None or scope.task is not asyncio.current_task():
            return await super().save(*args, **kwargs)
        fields = {
            "Wallet": ("coins", "world_coins", "bank"),
            "Player": ("stamina", "special_stamina", "exp", "level"),
            "Pity": ("value",),
        }[type(self).__name__]
        before = (
            await type(self)
            .filter(**{self._meta.pk_attr: self.pk})
            .using_db(kwargs.get("using_db"))
            .values(*fields)
            if self.pk
            else []
        )
        await super().save(*args, **kwargs)
        old = before[0] if before else {key: 1 if key == "level" else 0 for key in fields}
        owner = self.openid if type(self).__name__ == "Player" else self.player_id
        for key in fields:
            if key == "level":
                continue
            updated = kwargs.get("update_fields")
            if (
                updated is not None
                and key not in updated
                and not (key == "exp" and "level" in updated)
            ):
                continue
            previous, balance = int(old[key]), int(getattr(self, key))
            detail = {}
            if key == "exp":
                previous += sum(
                    scope.experience_for_level(level) for level in range(1, int(old["level"]))
                )
                balance += sum(scope.experience_for_level(level) for level in range(1, self.level))
                detail = {"level": self.level, "level_exp": self.exp}
            delta = balance - previous
            if delta:
                await scope.recorder.emit(
                    "economy",
                    owner,
                    currency="pity" if key == "value" else key,
                    delta=delta,
                    balance=balance,
                    detail=detail,
                )
