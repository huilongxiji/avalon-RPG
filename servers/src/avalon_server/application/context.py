"""Verified identity carried between interfaces and use cases, never raw request headers."""
from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True, slots=True)
class RequestContext:
    kind: Literal['website', 'bot', 'sim', 'maintenance']
    subject: str
    request_id: str = ''
    superuser: bool = False
    role: str | None = None
    ip: str = ''
