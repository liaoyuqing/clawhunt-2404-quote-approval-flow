"""Offline, deterministic tests for the timeout policy (AC5).

No PostgreSQL, no fixtures, no clock injection needed: app.services.timeout_policy
is a pure function of (now, step snapshot, thresholds), so the 24h / 48h rules are
replayed here entirely in memory. Run with::

    pytest tests/test_timeout_policy_offline.py -q

The database half of AC5 (job wiring, marker persistence, real rows) keeps its own
integration tests in tests/test_timeout_escalation.py.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest

from app.constants import ROLE_SALES_MANAGER, ROLE_SITE_MANAGER
from app.core.notify import NOTIFY_KIND_ESCALATION, NOTIFY_KIND_REMINDER
from app.services.timeout_policy import StepSnapshot, due_decisions, pending_hours

pytestmark = pytest.mark.offline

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


def kinds(snapshot: StepSnapshot):
    return [decision.kind for decision in due_decisions(snapshot, now=NOW)]


def test_23_hours_sends_nothing():
    assert kinds(step(23)) == []


def test_23_hours_59_minutes_still_sends_nothing():
    assert kinds(step(23.98)) == []


def test_exactly_24_hours_reminds_the_current_approver():
    decisions = due_decisions(step(24, role=ROLE_SALES_MANAGER), now=NOW)
    assert [d.kind for d in decisions] == [NOTIFY_KIND_REMINDER]
    assert decisions[0].target_role == ROLE_SALES_MANAGER
    assert decisions[0].target_user_id == MANAGER
    assert decisions[0].step_no == 1


def test_47_hours_59_minutes_is_reminder_only():
    assert kinds(step(47 + 59 / 60.0)) == [NOTIFY_KIND_REMINDER]


def test_exactly_48_hours_escalates_to_the_site_manager():
    decisions = due_decisions(step(48), now=NOW)
    assert [d.kind for d in decisions] == [NOTIFY_KIND_ESCALATION, NOTIFY_KIND_REMINDER]
    escalation = decisions[0]
    assert escalation.target_role == ROLE_SITE_MANAGER
    assert escalation.target_user_id is None  # resolved by the caller through IAM
    assert escalation.pending_hours == 48.0


def test_reminded_step_is_not_reminded_twice():
    assert kinds(step(30, reminded=True)) == []


def test_escalated_step_is_not_escalated_twice():
    assert kinds(step(72, reminded=True, escalated=True)) == []


def test_escalated_but_not_reminded_still_gets_the_reminder():
    assert kinds(step(72, escalated=True)) == [NOTIFY_KIND_REMINDER]


def test_cross_day_boundary_still_escalates():
    # 2026-12-31 23:30Z -> 2027-01-02 00:00Z is 24.5h: reminder only, the date rolls over
    snapshot = StepSnapshot(
        step_no=1,
        approver_id=MANAGER,
        approver_role=ROLE_SALES_MANAGER,
        pending_since=datetime(2026, 12, 31, 23, 30, tzinfo=timezone.utc),
    )
    midnight = datetime(2027, 1, 2, 0, 0, tzinfo=timezone.utc)
    assert [d.kind for d in due_decisions(snapshot, now=midnight)] == [NOTIFY_KIND_REMINDER]
    # one day later (2027-01-03 00:00Z, 48.5h) the 48h line is crossed across two
    # calendar boundaries, and the reminder is still due because neither marker is set
    later = midnight + timedelta(hours=24)
    assert [d.kind for d in due_decisions(snapshot, now=later)] == [
        NOTIFY_KIND_ESCALATION,
        NOTIFY_KIND_REMINDER,
    ]


def test_steps_time_independently():
    first = step(50, step_no=1)
    second = step(10, step_no=2)
    assert [d.kind for d in due_decisions(first, now=NOW)] == [
        NOTIFY_KIND_ESCALATION,
        NOTIFY_KIND_REMINDER,
    ]
    assert due_decisions(second, now=NOW) == ()


def test_pending_hours_is_rounded_to_two_decimals():
    assert pending_hours(step(47.5), now=NOW) == 47.5
    assert pending_hours(step(1 / 3.0), now=NOW) == 0.33


def test_decisions_are_immutable_and_repeatable():
    snapshot = step(48)
    first = due_decisions(snapshot, now=NOW)
    second = due_decisions(snapshot, now=NOW)
    assert first == second
    with pytest.raises(Exception):
        first[0].kind = "other"  # frozen dataclass: the caller cannot mutate a decision