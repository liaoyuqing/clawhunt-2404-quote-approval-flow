"""Request-scoped dependencies.

Authentication is a THIN stub: the trusted gateway validates the S2-IAM token
and forwards X-User-Id / X-Org-Id / X-Site-Id / X-User-Role. Never expose this
service directly to the internet without that gateway -- the headers are only
as trustworthy as the hop in front of them (documented in README).
"""

from __future__ import annotations

import uuid

from fastapi import Request

from app.constants import ERR_UNAUTHENTICATED
from app.core.clock import Clock
from app.core.config import Settings
from app.core.db import get_db  # noqa: F401 - re-exported for routers
from app.core.errors import ApiError
from app.core.iam import IamDirectory, Principal
from app.core.notify import Notifier


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_clock(request: Request) -> Clock:
    return request.app.state.clock


def get_notifier(request: Request) -> Notifier:
    return request.app.state.notifier


def get_iam(request: Request) -> IamDirectory:
    return request.app.state.iam


def _uuid_header(request: Request, name: str, required: bool) -> uuid.UUID | None:
    raw = request.headers.get(name)
    if raw is None or raw.strip() == "":
        if required:
            raise ApiError(401, ERR_UNAUTHENTICATED, "missing header " + name)
        return None
    try:
        return uuid.UUID(raw.strip())
    except ValueError as exc:
        raise ApiError(
            401, ERR_UNAUTHENTICATED, name + " must be a UUID"
        ) from exc


def get_principal(request: Request) -> Principal:
    user_id = _uuid_header(request, "X-User-Id", required=True)
    org_id = _uuid_header(request, "X-Org-Id", required=True)
    site_id = _uuid_header(request, "X-Site-Id", required=False)
    role = (request.headers.get("X-User-Role") or "").strip()
    assert user_id is not None and org_id is not None
    return Principal(user_id=user_id, org_id=org_id, role=role, site_id=site_id)


def client_ip(request: Request) -> str | None:
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        first = forwarded.split(",")[0].strip()
        if first:
            return first
    if request.client is not None:
        return request.client.host
    return None
