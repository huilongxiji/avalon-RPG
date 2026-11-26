from __future__ import annotations

from typing import Any, Generic, Iterable, TypeVar

from tortoise import Model
from tortoise.queryset import QuerySet

Record = TypeVar("Record", bound=Model)


class ModelRepository(Generic[Record]):
    def __init__(self, model: type[Record]) -> None:
        self._model = model

    @property
    def field_names(self) -> frozenset[str]:
        return frozenset(self._model._meta.fields)

    def new(self, **values: Any) -> Record:
        return self._model(**values)

    def all(self) -> QuerySet[Record]:
        return self._model.all()

    def filter(self, **conditions: Any) -> QuerySet[Record]:
        return self._model.filter(**conditions)

    def get(self, **conditions: Any):
        return self._model.get(**conditions)

    def get_or_none(self, **conditions: Any):
        return self._model.get_or_none(**conditions)

    async def exists(self, **conditions: Any) -> bool:
        return await self._model.filter(**conditions).exists()

    async def create(self, **values: Any) -> Record:
        return await self._model.create(**values)

    async def get_or_create(self, **values: Any):
        return await self._model.get_or_create(**values)

    async def update_or_create(self, **values: Any):
        return await self._model.update_or_create(**values)

    async def bulk_create(self, records: Iterable[Record]) -> None:
        await self._model.bulk_create(list(records))


class RecordWriter:
    """Persist aggregate state through the repository participating in the current unit of work."""

    async def save(self, record: Model, **options: Any) -> None:
        await record.save(**options)

    async def delete(self, record: Model) -> None:
        await record.delete()
