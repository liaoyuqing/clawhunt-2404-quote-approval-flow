"""Standalone replay of the 24h/48h timeout policy (AC5).

Self-contained on purpose: no app package, no pytest, no database, no network.
The policy code below mirrors app/services/timeout_policy.py; the assertions
mirror tests/test_timeout_policy_offline.py. Run it with

    python evidence/offline_standalone.py

Expected last line: 12 assertions passed
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

ROLE_SALES_MANAGER = "sales_manager"
ROLE_SITE_MANAGER = "site_manager"
NOTIFY_KIND_REMINDER = "approval_reminder"
NOTIFY_KIND_ESCALATION = "approval_escalation"
REMINDER_MESSAGE = "报价审批已待处理满 24 小时，请尽快处理"
ESCALATION_MESSAGE = "报价审批已待处理满 48 小时，已升级通知会所负责人"


@dataclass(frozen=True)
class StepSnapshot:
    step_no: int
    approver_id: uuid.UUID | None
    approver_role: str
    pending_since: datetime
    reminded_at: datetime | None = None
    escalated_at: datetime | None = None


@dataclass(frozen=True)
class TimeoutDecision:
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
    remind_cutoff = now - timedelta(hours=remind_after_hours)
    escalate_cutoff = now - timedelta(hours=escalate_after_hours)
    hours = pending_hours(step, now=now)
    decisions: list[TimeoutDecision] = []
    if step.escalated_at is None and step.pending_since <= escalate_cutoff:
        decisions.append(
            TimeoutDecision(
                NOTIFY_KIND_ESCALATION,
                ROLE_SITE_MANAGER,
                None,
                step.step_no,
                ESCALATION_MESSAGE,
                hours,
            )
        )
    if step.reminded_at is None and step.pending_since <= remind_cutoff:
        decisions.append(
            TimeoutDecision(
                NOTIFY_KIND_REMINDER,
                step.approver_role,
                step.approver_id,
                step.step_no,
                REMINDER_MESSAGE,
                hours,
            )
        )
    return tuple(decisions)


NOW = datetime(2026, 3, 10, 9, 0, tzinfo=timezone.utc)
MANAGER = uuid.UUID("44444444-4444-4444-8444-111111111111")


def step(
    hours: float = 0.0,
    *,
    step_no: int = 1,
    role: str = ROLE_SALES_MANAGER,
    reminded: bool = False,
    escalated: bool = False,
) -> StepSnapshot:
    return StepSnapshot(
        step_no=step_no,
        approver_id=MANAGER,
        approver_role=role,
        pending_since=NOW - timedelta(hours=hours),
        reminded_at=(NOW - timedelta(hours=1)) if reminded else None,
        escalated_at=(NOW - timedelta(hours=1)) if escalated else None,
    )


def kinds(snapshot: StepSnapshot) -> list[str]:
    return [decision.kind for decision in due_decisions(snapshot, now=NOW)]


checks = 0


def check(condition: bool, label: str) -> None:
    global checks
    if not condition:
        raise SystemExit("FAILED: " + label)
    checks += 1


R = NOTIFY_KIND_REMINDER
E = NOTIFY_KIND_ESCALATION

check(kinds(step(23)) == [], "23h sends nothing")
check(kinds(step(23.98)) == [], "23h59 still sends nothing")
check(kinds(step(24)) == [R], "exactly 24h reminds the approver")
check(kinds(step(47 + 59 / 60.0)) == [R], "47h59 is reminder only")
esc = due_decisions(step(48), now=NOW)
check(
    [d.kind for d in esc] == [E, R]
    and esc[0].target_role == ROLE_SITE_MANAGER
    and esc[0].target_user_id is None
    and esc[0].pending_hours == 48.0,
    "exactly 48h escalates to the site manager first",
)
check(kinds(step(30, reminded=True)) == [], "reminded step is not reminded twice")
check(
    kinds(step(72, reminded=True, escalated=True)) == [],
    "escalated step is not escalated twice",
)
check(
    kinds(step(72, escalated=True)) == [R],
    "escalated but not reminded still gets the reminder",
)
cross = StepSnapshot(
    1,
    MANAGER,
    ROLE_SALES_MANAGER,
    datetime(2026, 12, 31, 23, 30, tzinfo=timezone.utc),
)
midnight = datetime(2027, 1, 2, 0, 0, tzinfo=timezone.utc)
check(
    [d.kind for d in due_decisions(cross, now=midnight)] == [R]
    and [d.kind for d in due_decisions(cross, now=midnight + timedelta(hours=24))]
    == [E, R],
    "24.5h and 48.5h across a year boundary",
)
check(
    [d.kind for d in due_decisions(step(50, step_no=1), now=NOW)] == [E, R]
    and due_decisions(step(10, step_no=2), now=NOW) == (),
    "steps keep independent clocks",
)
check(
    pending_hours(step(47.5), now=NOW) == 47.5
    and pending_hours(step(1 / 3.0), now=NOW) == 0.33,
    "pending_hours is rounded to two decimals",
)
first = due_decisions(step(48), now=NOW)
check(
    first == due_decisions(step(48), now=NOW) and first[0].kind == E,
    "decisions are repeatable",
)

print(str(checks) + " assertions passed")
