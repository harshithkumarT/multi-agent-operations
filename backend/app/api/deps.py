from __future__ import annotations

import re
from typing import Annotated

from fastapi import Depends, Header, Request
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors import BadRequestError
from app.db.session import get_session

DbSession = Annotated[Session, Depends(get_session)]
AppSettings = Annotated[Settings, Depends(get_settings)]

_ETAG = re.compile(r'^(?:W/)?"(\d+)"$')


def etag(version: int) -> str:
    return f'W/"{version}"'


def expected_version(
    if_match: Annotated[
        str | None,
        Header(description='Ticket version from the ETag, e.g. W/"3". Enables optimistic locking.'),
    ] = None,
) -> int | None:
    if if_match is None or if_match.strip() == "*":
        return None
    match = _ETAG.match(if_match.strip())
    if match is None:
        raise BadRequestError('Malformed If-Match header; expected an ETag such as W/"3"')
    return int(match.group(1))


ExpectedVersion = Annotated[int | None, Depends(expected_version)]


def wake_worker(request: Request) -> None:
    worker = getattr(request.app.state, "worker", None)
    if worker is not None:
        worker.wake()
