"""Verified identity passed to game use cases. Never trust client-provided roles."""
from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True, slots=True)
class RequestContext:
    subject: str
    role: Literal["user", "admin"]
    request_id: str = ""
    ip: str = ""

    @property
    def superuser(self) -> bool:
        return self.role == "admin"
