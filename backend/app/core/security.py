"""API key authentication with role-based authorisation.

Keys are configured as `key:principal:role` triples. Keys are compared in
constant time. The resolved principal is used as the actor in the ticket audit
log, so every state change is attributable.
"""

from __future__ import annotations

import hmac
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from functools import lru_cache
from typing import Annotated

from fastapi import Depends, Header

from app.core.config import Settings, get_settings
from app.core.errors import ForbiddenError, UnauthorizedError


class Role(StrEnum):
    VIEWER = "viewer"
    OPERATOR = "operator"
    SUPERVISOR = "supervisor"


_RANK = {Role.VIEWER: 0, Role.OPERATOR: 1, Role.SUPERVISOR: 2}


@dataclass(frozen=True, slots=True)
class Principal:
    name: str
    role: Role

    def has(self, required: Role) -> bool:
        return _RANK[self.role] >= _RANK[required]


ANONYMOUS_DEV = Principal(name="local-dev", role=Role.SUPERVISOR)


@lru_cache(maxsize=4)
def _parse_keys(raw: str) -> tuple[tuple[str, Principal], ...]:
    entries: list[tuple[str, Principal]] = []
    for item in filter(None, (part.strip() for part in raw.split(","))):
        key, name, role = item.split(":", 2)
        entries.append((key, Principal(name=name, role=Role(role))))
    return tuple(entries)


def authenticate(api_key: str | None, settings: Settings) -> Principal:
    if not settings.auth_enabled:
        return ANONYMOUS_DEV
    if not api_key:
        raise UnauthorizedError("Missing X-API-Key header")
    for key, principal in _parse_keys(settings.api_keys.get_secret_value()):
        if hmac.compare_digest(key.encode(), api_key.encode()):
            return principal
    raise UnauthorizedError("Invalid API key")


def current_principal(
    settings: Annotated[Settings, Depends(get_settings)],
    x_api_key: Annotated[str | None, Header()] = None,
) -> Principal:
    return authenticate(x_api_key, settings)


def require_role(required: Role) -> Callable[[Principal], Principal]:
    def _dependency(
        principal: Annotated[Principal, Depends(current_principal)],
    ) -> Principal:
        if not principal.has(required):
            raise ForbiddenError(f"Requires role '{required}' or higher")
        return principal

    return _dependency


Viewer = Annotated[Principal, Depends(require_role(Role.VIEWER))]
Operator = Annotated[Principal, Depends(require_role(Role.OPERATOR))]
Supervisor = Annotated[Principal, Depends(require_role(Role.SUPERVISOR))]
