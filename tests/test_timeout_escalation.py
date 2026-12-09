"""AC5 -- 24h reminder, 48h escalation, idempotent across scans."""

from __future__ import annotations

import uuid

from sqlalchemy import select

from app.core.notify import (
    NOTIFY_KIND_ESCALATION,
    NOTIFY_KIND_REMINDER,
)
from app.models.approval import SalesQuoteApprovalStep
from app.services.reminders import (
    ESCALATION_MESSAGE,
    REMINDER_MESSAGE,
    scan_reminders,
)
from tests.helpers import (
    BASE_TIME,
    SALES_MANAGER,
    SITE_MANAGER,
    approve,
    make_quote,
    submit,
    withdraw,
)


def _scan(db, clock, notifier, iam):
    return scan_reminders(db, clock=clock, notifier=notifier, iam=iam)


def _step(db, approval_id, step_no=1):
    return db.execute(
        select(SalesQuoteApprovalStep).where(
            SalesQuoteApprovalStep.approval_id == approval_id,
            SalesQuoteApprovalStep.step_no == step_no,
        )
    ).scalar_one()


def test_nothing_happens_before_24_hours(client, db, clock, notifier, iam):
    quote = make_quote(db, tier="site_manager", discount_bps=1500)
    approval = submit(client, quote.id).json()
    clock.advance(hours=23, minutes=59)

    result = _scan(db, clock, notifier, iam)

    assert result["approvals_scanned"] == 1
    assert result["reminded"] == 0
    assert result["escalated"] == 0
    assert notifier.calls == []
    db.expire_all()
    step = _step(db, approval["id"])
    assert step.reminded_at is None
    assert step.escalated_at is None


def test_24_hours_reminds_the_current_approver(client, db, clock, notifier, iam):
    quote = make_quote(db, tier="site_manager", discount_bps=1500)
    approval = submit(client, quote.id).json()
    clock.advance(hours=24)

    result = _scan(db, clock, notifier, iam)

    assert result["reminded"] == 1
    assert result["escalated"] == 0
    assert len(notifier.calls) == 1
    call = notifier.calls[0]
    assert call.kind == NOTIFY_KIND_REMINDER
    assert call.target_role == "sales_manager"
    assert call.target_user_id == SALES_MANAGER
    assert call.step_no == 1
    assert call.message == REMINDER_MESSAGE
    assert call.approval_id == uuid.UUID(approval["id"])

    db.expire_all()
    step = _step(db, approval["id"])
    assert step.reminded_at == clock.now()
    assert step.escalated_at is None


def test_48_hours_escalates_to_the_site_manager(client, db, clock, notifier, iam):
    """AC5: the pending step is 48h old -> the site manager is notified."""
    quote = make_quote(db, tier="site_manager", discount_bps=1500)
    approval = submit(client, quote.id).json()
    clock.advance(hours=24)
    _scan(db, clock, notifier, iam)
    notifier.clear()

    clock.advance(hours=24)
    result = _scan(db, clock, notifier, iam)

    assert result["escalated"] == 1
    assert result["reminded"] == 0
    assert len(notifier.calls) == 1
    call = notifier.calls[0]
    assert call.kind == NOTIFY_KIND_ESCALATION
    assert call.target_role == "site_manager"
    assert call.target_user_id == SITE_MANAGER
    assert call.message == ESCALATION_MESSAGE
    assert call.extra["pending_hours"] >= 48
    assert call.extra["quote_code"] == quote.code

    db.expire_all()
    assert _step(db, approval["id"]).escalated_at is not None


def test_first_scan_at_48_hours_sends_both(client, db, clock, notifier, iam):
    quote = make_quote(db, tier="site_manager", discount_bps=1500)
    submit(client, quote.id).json()
    clock.advance(hours=48)

    result = _scan(db, clock, notifier, iam)

    assert result["reminded"] == 1
    assert result["escalated"] == 1
    kinds = [call.kind for call in notifier.calls]
    assert kinds == [NOTIFY_KIND_ESCALATION, NOTIFY_KIND_REMINDER]


def test_rescan_is_idempotent(client, db, clock, notifier, iam):
    quote = make_quote(db, tier="site_manager", discount_bps=2000)
    submit(client, quote.id).json()
    clock.advance(hours=48)

    _scan(db, clock, notifier, iam)
    first = len(notifier.calls)
    second = _scan(db, clock, notifier, iam)
    third = _scan(db, clock, notifier, iam)

    assert first == 2
    assert len(notifier.calls) == 2
    assert second["reminded"] == 0 and second["escalated"] == 0
    assert third["reminded"] == 0 and third["escalated"] == 0


def test_boundary_is_inclusive(client, db, clock, notifier, iam):
    quote = make_quote(db, tier="site_manager", discount_bps=1500)
    submit(client, quote.id).json()
    clock.advance(hours=47, minutes=59)

    assert _scan(db, clock, notifier, iam)["escalated"] == 0
    assert [call.kind for call in notifier.calls] == [NOTIFY_KIND_REMINDER]

    clock.advance(minutes=1)
    result = _scan(db, clock, notifier, iam)
    assert result["escalated"] == 1
    assert result["reminded"] == 0
    assert notifier.calls[-1].kind == NOTIFY_KIND_ESCALATION


def test_handoff_restarts_the_timer_for_step_two(client, db, clock, notifier, iam):
    quote = make_quote(db, tier="site_manager", discount_bps=1500)
    approval = submit(client, quote.id).json()
    clock.advance(hours=30)
    approve(client, approval["id"], SALES_MANAGER, "sales_manager")

    clock.advance(hours=23, minutes=59)
    assert _scan(db, clock, notifier, iam)["reminded"] == 0

    clock.advance(minutes=1)
    result = _scan(db, clock, notifier, iam)

    assert result["reminded"] == 1
    assert notifier.calls[-1].target_user_id == SITE_MANAGER
    assert notifier.calls[-1].step_no == 2
    assert notifier.calls[-1].target_role == "site_manager"


def test_closed_approvals_are_skipped(client, db, clock, notifier, iam):
    quote = make_quote(db, tier="site_manager", discount_bps=1500)
    approval = submit(client, quote.id).json()
    withdraw(client, approval["id"])
    clock.advance(hours=72)

    result = _scan(db, clock, notifier, iam)

    assert result["approvals_scanned"] == 0
    assert notifier.calls == []


def test_scan_reports_its_clock(client, db, clock, notifier, iam):
    quote = make_quote(db, tier="site_manager", discount_bps=1500)
    submit(client, quote.id).json()
    clock.advance(hours=24)

    result = _scan(db, clock, notifier, iam)

    assert result["now"] == clock.now()
