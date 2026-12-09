"""Timeout policy: the pure decision layer behind the reminder job.

Everything that decides *whether* a notification is due lives here, as a pure
function of (now, step snapshot, thresholds). It touches no database, no clock
and no network, so the 24h / 48h rules can be replayed deterministically
offline; the job (app.jobs.timeout_reminders -> scan_reminders) only loads the
rows, calls this function, sends what it returns and writes the markers back.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

from app.constants import ROLE_SITE_MANAGER
from app.core.notify import NOTIFY_KIND_ESCALATION, NOTIFY_KIND_REMINDER

REMINDER_MESSAGE = "报价审批已待处理满 24 小时，请尽快处理"
ESCALATION_MESSAGE = "报价审批已待处理满 48 小时，已升级通知会所负责人"


@dataclass(frozen=True)
class StepSnapshot:
    """The only step columns the policy needs, so it can be built in memory."""

    step_no: int
    approver_id: uuid.UUID | None
    approver_role: str
    pending_since: datetime
    reminded_at: datetime | None = None
    escalated_at: datetime | None = None


@dataclass(frozen=True)
class TimeoutDecision:
    """One notification the caller must send.

    Resolving the escalation recipient (the site manager) stays with the caller:
    that needs the IAM seam, while this module stays dependency free.
    """

    kind: str
    target_role: str
    target_user_id: uuid.UUID | None
    step_no: int
    message: str
    pending_hours: float


def pending_hours(step: StepSnapshot, *, now: datetime) -> float:
    return round((now - step.pending_since).total_seconds() / 3600.0, 2)


def due_decisions(
    step: StepSnapshot,
    *,
    now: datetime,
    remind_after_hours: int = 24,
    escalate_after_hours: int = 48,
) -> tuple[TimeoutDecision, ...]:
    """Return the notifications due for one pending step at now.

    The comparison is inclusive (pending_since <= now - 48h means exactly 48h is
    already late), escalation is evaluated before the reminder, and a step whose
    marker is already set never produces that notification again -- which is what
    makes repeated scans idempotent.
    """
    remind_cutoff = now - timedelta(hours=remind_after_hours)
    escalate_cutoff = now - timedelta(hours=escalate_after_hours)
    hours = pending_hours(step, now=now)
    decisions: list[TimeoutDecision] = []
    if step.escalated_at is None and step.pending_since <= escalate_cutoff:
        decisions.append(
            TimeoutDecision(
                kind=NOTIFY_KIND_ESCALATION,
                target_role=ROLE_SITE_MANAGER,
                target_user_id=None,
                step_no=step.step_no,
                message=ESCALATION_MESSAGE,
                pending_hours=hours,
            )
        )
    if step.reminded_at is None and step.pending_since <= remind_cutoff:
        decisions.append(
            TimeoutDecision(
                kind=NOTIFY_KIND_REMINDER,
                target_role=step.approver_role,
                target_user_id=step.approver_id,
                step_no=step.step_no,
                message=REMINDER_MESSAGE,
                pending_hours=hours,
            )
        )
    return tuple(decisions)