"""Transactional outbox writer."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy.orm import Session

from app.constants import EVENT_QUOTE_APPROVED
from app.models.approval import SalesQuoteApproval
from app.models.outbox import SalesOutbox
from app.models.quote import SalesQuote


def emit_quote_approved_event(
    db: Session,
    *,
    approval: SalesQuoteApproval,
    quote: SalesQuote,
    moment: datetime,
    actor_id: uuid.UUID | None,
) -> SalesOutbox:
    """Same transaction as the status flip: subscribers see one or neither."""
    event = SalesOutbox(
        org_id=quote.org_id,
        site_id=quote.site_id,
        event_type=EVENT_QUOTE_APPROVED,
        aggregate_type="quote",
        aggregate_id=quote.id,
        payload={
            "quote_id": str(quote.id),
            "quote_code": quote.code,
            "approval_id": str(approval.id),
            "revision": approval.revision,
            "tier": approval.tier,
            "total_cents": int(quote.total_cents),
            "valid_until": approval.valid_until.isoformat() if approval.valid_until else None,
            "approved_at": moment.isoformat(),
            "approved_by": str(actor_id) if actor_id else None,
            "subscriptions": ["room_reservation", "contract_draft"],
        },
    )
    db.add(event)
    return event
