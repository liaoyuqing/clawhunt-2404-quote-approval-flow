"""Shared fixtures data: fixed ids, header builder, quote factory."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.constants import QUOTE_STATUS_DRAFT, TIER_REP
from app.models.quote import SalesQuote

ORG = uuid.UUID("11111111-1111-4111-8111-111111111111")
OTHER_ORG = uuid.UUID("11111111-1111-4111-8111-222222222222")
SITE = uuid.UUID("22222222-2222-4222-8222-111111111111")

REP_USER = uuid.UUID("33333333-3333-4333-8333-111111111111")
SALES_MANAGER = uuid.UUID("44444444-4444-4444-8444-111111111111")
SITE_MANAGER = uuid.UUID("55555555-5555-4555-8555-111111111111")
DIRECTOR = uuid.UUID("66666666-6666-4666-8666-111111111111")
OUTSIDER = uuid.UUID("77777777-7777-4777-8777-111111111111")

BASE_TIME = datetime(2026, 3, 1, 9, 0, 0, tzinfo=timezone.utc)

_counter = {"n": 0}


def headers(
    user_id: uuid.UUID,
    role: str = "",
    org_id: uuid.UUID = ORG,
    site_id: uuid.UUID | None = SITE,
    client_ip: str = "203.0.113.7",
) -> dict[str, str]:
    raw = {
        "X-User-Id": str(user_id),
        "X-Org-Id": str(org_id),
        "X-User-Role": role,
        "X-Forwarded-For": client_ip,
    }
    if site_id is not None:
        raw["X-Site-Id"] = str(site_id)
    return raw


def parse_dt(value: str):
    """Parse a wire timestamp: pydantic emits UTC as ...Z, python as +00:00."""
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def submit(client, quote_id, user=REP_USER, role="rep"):
    return client.post(
        "/api/sales/quotes/" + str(quote_id) + "/submit",
        json={},
        headers=headers(user, role),
    )


def approve(client, approval_id, user, role="", comment=None):
    payload = {} if comment is None else {"comment": comment}
    return client.post(
        "/api/sales/approvals/" + str(approval_id) + "/approve",
        json=payload,
        headers=headers(user, role),
    )


def reject(client, approval_id, user, role="", comment=None):
    payload = {} if comment is None else {"comment": comment}
    return client.post(
        "/api/sales/approvals/" + str(approval_id) + "/reject",
        json=payload,
        headers=headers(user, role),
    )


def withdraw(client, approval_id, user=REP_USER, role="rep"):
    return client.post(
        "/api/sales/approvals/" + str(approval_id) + "/withdraw",
        headers=headers(user, role),
    )


def approval_detail(client, approval_id, user=REP_USER, role="rep"):
    return client.get(
        "/api/sales/approvals/" + str(approval_id), headers=headers(user, role)
    )


def make_quote(
    db: Session,
    *,
    tier: str = TIER_REP,
    discount_bps: int = 500,
    manual_discount_bps: int | None = None,
    total_cents: int = 1_200_000,
    list_amount_cents: int = 1_260_000,
    org_id: uuid.UUID = ORG,
    site_id: uuid.UUID | None = SITE,
    code: str | None = None,
    status: str = QUOTE_STATUS_DRAFT,
) -> SalesQuote:
    _counter["n"] += 1
    quote = SalesQuote(
        org_id=org_id,
        site_id=site_id,
        created_by=REP_USER,
        code=code or ("Q-2026-" + str(_counter["n"]).zfill(4)),
        unit_id="UNIT-A" + str(_counter["n"]),
        seat_count=4,
        lease_months=12,
        list_amount_cents=list_amount_cents,
        discount_bps=discount_bps,
        manual_discount_bps=manual_discount_bps,
        free_rent_days=7,
        total_cents=total_cents,
        tier=tier,
        status=status,
    )
    db.add(quote)
    db.commit()
    db.refresh(quote)
    return quote
