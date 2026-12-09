"""Timeout scanning: 24h reminder, 48h escalation.

The scan is idempotent by construction: the two marker columns
(reminded_at / escalated_at) are set in the same transaction as the
notification, and the query only picks rows whose marker is still NULL. Running
the job twice therefore notifies once -- that is asserted by the tests.

The waiting clock is the CURRENT step's pending_since, not the approval's
submitted_at: a second-level approver should not be blamed for the first
approver's latency.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.constants import (
    APPROVAL_STATUS_PENDING,
    ROLE_SITE_MANAGER,
)
from app.core.clock import Clock
from app.core.notify import (
    NOTIFY_KIND_ESCALATION,
    NOTIFY_KIND_REMINDER,
    Notification,
    Notifier,
)
from app.models.approval import SalesQuoteApproval
from app.models.quote import SalesQuote
from app.services.approvals import current_step

REMINDER_MESSAGE = "报价审批已待处理满 24 小时，请尽快处理"
ESCALATION_MESSAGE = "报价审批已待处理满 48 小时，已升级通知会所负责人"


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
    remind_cutoff = now - timedelta(hours=remind_after_hours)
    escalate_cutoff = now - timedelta(hours=escalate_after_hours)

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

        if step.escalated_at is None and step.pending_since <= escalate_cutoff:
            notifier.send(
                Notification(
                    kind=NOTIFY_KIND_ESCALATION,
                    target_role=ROLE_SITE_MANAGER,
                    target_user_id=_resolve_target(
                        iam, approval.org_id, approval.site_id, ROLE_SITE_MANAGER
                    ),
                    approval_id=approval.id,
                    quote_id=approval.quote_id,
                    step_no=step.step_no,
                    org_id=approval.org_id,
                    site_id=approval.site_id,
                    message=ESCALATION_MESSAGE,
                    sent_at=now,
                    extra={
                        "quote_code": quote_code,
                        "pending_since": step.pending_since.isoformat(),
                        "pending_hours": round(
                            (now - step.pending_since).total_seconds() / 3600.0, 2
                        ),
                    },
                )
            )
            step.escalated_at = now
            step.updated_at = now
            escalated += 1

        if step.reminded_at is None and step.pending_since <= remind_cutoff:
            notifier.send(
                Notification(
                    kind=NOTIFY_KIND_REMINDER,
                    target_role=step.approver_role,
                    target_user_id=step.approver_id,
                    approval_id=approval.id,
                    quote_id=approval.quote_id,
                    step_no=step.step_no,
                    org_id=approval.org_id,
                    site_id=approval.site_id,
                    message=REMINDER_MESSAGE,
                    sent_at=now,
                    extra={
                        "quote_code": quote_code,
                        "pending_since": step.pending_since.isoformat(),
                        "pending_hours": round(
                            (now - step.pending_since).total_seconds() / 3600.0, 2
                        ),
                    },
                )
            )
            step.reminded_at = now
            step.updated_at = now
            reminded += 1

    db.flush()
    return {
        "approvals_scanned": len(approvals),
        "reminded": reminded,
        "escalated": escalated,
        "now": now,
    }
