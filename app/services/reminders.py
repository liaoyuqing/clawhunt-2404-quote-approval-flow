"""Timeout scanning: 24h reminder, 48h escalation.

The decision rules themselves are pure and live in app.services.timeout_policy,
so they can be replayed offline with no database at all. This module is the thin
database half: load the pending approvals, hand each current step (plus the
current time) to the policy, send whatever it returns through the Notifier seam
and write the reminded_at / escalated_at markers in the same transaction.

Idempotency is a property of those markers: a step whose marker is set never
produces that notification again, so running the job twice notifies once.

The waiting clock is the CURRENT step's pending_since, not the approval's
submitted_at: a second-level approver should not be blamed for the first
approver's latency.
"""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.constants import APPROVAL_STATUS_PENDING, ROLE_SITE_MANAGER
from app.core.clock import Clock
from app.core.notify import NOTIFY_KIND_ESCALATION, Notification, Notifier
from app.models.approval import SalesQuoteApproval
from app.models.quote import SalesQuote
from app.services.approvals import current_step
from app.services.timeout_policy import (  # noqa: F401 - messages re-exported for callers
    ESCALATION_MESSAGE,
    REMINDER_MESSAGE,
    StepSnapshot,
    due_decisions,
)


def _resolve_target(iam, org_id: uuid.UUID, site_id: uuid.UUID | None, role: str):
    if iam is None:
        return None
    try:
        return iam.resolve(org_id, site_id, role)
    except Exception:  # noqa: BLE001 - a missing directory entry must not stop the scan
        return None


def scan_reminders(
    db: Session,
    *,
    clock: Clock,
    notifier: Notifier,
    iam=None,
    remind_after_hours: int = 24,
    escalate_after_hours: int = 48,
) -> dict:
    now = clock.now()

    approvals = list(
        db.execute(
            select(SalesQuoteApproval).where(
                SalesQuoteApproval.status == APPROVAL_STATUS_PENDING,
                SalesQuoteApproval.deleted_at.is_(None),
            )
        ).scalars()
    )

    reminded = 0
    escalated = 0
    for approval in approvals:
        step = current_step(db, approval.id)
        if step is None:
            continue
        quote = db.get(SalesQuote, approval.quote_id)
        quote_code = quote.code if quote else None

        # pure decision layer: no SQL, no clock, no notifier inside it
        snapshot = StepSnapshot(
            step_no=step.step_no,
            approver_id=step.approver_id,
            approver_role=step.approver_role,
            pending_since=step.pending_since,
            reminded_at=step.reminded_at,
            escalated_at=step.escalated_at,
        )
        decisions = due_decisions(
            snapshot,
            now=now,
            remind_after_hours=remind_after_hours,
            escalate_after_hours=escalate_after_hours,
        )

        for decision in decisions:
            target_id = decision.target_user_id
            if decision.kind == NOTIFY_KIND_ESCALATION:
                target_id = _resolve_target(
                    iam, approval.org_id, approval.site_id, ROLE_SITE_MANAGER
                )
            notifier.send(
                Notification(
                    kind=decision.kind,
                    target_role=decision.target_role,
                    target_user_id=target_id,
                    approval_id=approval.id,
                    quote_id=approval.quote_id,
                    step_no=decision.step_no,
                    org_id=approval.org_id,
                    site_id=approval.site_id,
                    message=decision.message,
                    sent_at=now,
                    extra={
                        "quote_code": quote_code,
                        "pending_since": step.pending_since.isoformat(),
                        "pending_hours": decision.pending_hours,
                    },
                )
            )
            if decision.kind == NOTIFY_KIND_ESCALATION:
                step.escalated_at = now
                escalated += 1
            else:
                step.reminded_at = now
                reminded += 1
            step.updated_at = now

    db.flush()
    return {
        "approvals_scanned": len(approvals),
        "reminded": reminded,
        "escalated": escalated,
        "now": now,
    }