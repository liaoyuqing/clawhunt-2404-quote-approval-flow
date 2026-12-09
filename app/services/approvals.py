"""Approval workflow: submit, approve, reject, withdraw, inbox tabs.

Check order is part of the contract and is asserted by the tests:

submit
  1. quote exists in my org and is not soft deleted      -> 404 QUOTE_NOT_FOUND
  2. no approval in progress for this quote              -> 409 APPROVAL_IN_PROGRESS
  3. route resolves for the tier                          -> 422 UNKNOWN_TIER
  4. discount inside the tier authority                   -> 422 OUT_OF_AUTHORITY

approve / reject
  1. approval exists in my org                            -> 404 NOT_FOUND
  2. approval still pending                               -> 409 APPROVAL_CLOSED
  3. caller is the current step approver                  -> 403 NOT_CURRENT_APPROVER
  4. live calc_snapshot equals snapshot_hash              -> 409 QUOTE_CHANGED_SINCE_SUBMIT
  5. reject reason at least 10 chars after strip          -> 422 REJECT_REASON_TOO_SHORT

withdraw
  1. approval exists in my org                            -> 404 NOT_FOUND
  2. caller is the submitter                              -> 403 NOT_SUBMITTER
  3. approval still pending                               -> 409 APPROVAL_CLOSED
  (no snapshot check on purpose: the submitter must be able to take back a
  quote they already know is stale)
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.constants import (
    APPROVAL_STATUS_APPROVED,
    APPROVAL_STATUS_PENDING,
    APPROVAL_STATUS_REJECTED,
    APPROVAL_STATUS_WITHDRAWN,
    ERR_APPROVAL_CLOSED,
    ERR_APPROVAL_IN_PROGRESS,
    ERR_INVALID_TAB,
    ERR_NOT_CURRENT_APPROVER,
    ERR_NOT_SUBMITTER,
    ERR_NO_PENDING_STEP,
    ERR_QUOTE_CHANGED,
    ERR_QUOTE_NOT_FOUND,
    ERR_REJECT_REASON_TOO_SHORT,
    MIN_REJECT_COMMENT_LENGTH,
    QUOTE_STATUS_APPROVED,
    QUOTE_STATUS_DRAFT,
    QUOTE_STATUS_PENDING,
    QUOTE_STATUS_REJECTED,
    REP_WITHIN_AUTHORITY_COMMENT,
    SETTLED_STEP_ACTIONS,
    STEP_ACTION_APPROVED,
    STEP_ACTION_PENDING,
    STEP_ACTION_REJECTED,
    STEP_ACTION_SKIPPED,
    TAB_DONE,
    TAB_MINE,
    TAB_TODO,
    TABS,
)
from app.core.clock import Clock
from app.core.errors import ApiError
from app.core.iam import Principal
from app.models.approval import SalesQuoteApproval, SalesQuoteApprovalStep
from app.models.quote import SalesQuote
from app.services.outbox import emit_quote_approved_event
from app.services.routing import resolve_route
from app.services.snapshot import calc_snapshot

STEP_FIELDS = (
    "step_no",
    "approver_id",
    "approver_role",
    "action",
    "comment",
    "acted_at",
    "client_ip",
    "pending_since",
    "reminded_at",
    "escalated_at",
)


# --------------------------------------------------------------------------- #
# lookups
# --------------------------------------------------------------------------- #
def get_quote(db: Session, quote_id: uuid.UUID, org_id: uuid.UUID) -> SalesQuote:
    quote = db.get(SalesQuote, quote_id)
    if quote is None or quote.deleted_at is not None or quote.org_id != org_id:
        raise ApiError(404, ERR_QUOTE_NOT_FOUND, "quote not found", quote_id=str(quote_id))
    return quote


def get_approval(
    db: Session, approval_id: uuid.UUID, org_id: uuid.UUID
) -> SalesQuoteApproval:
    approval = db.get(SalesQuoteApproval, approval_id)
    if (
        approval is None
        or approval.deleted_at is not None
        or approval.org_id != org_id
    ):
        raise ApiError(404, "NOT_FOUND", "approval not found", approval_id=str(approval_id))
    return approval


def current_step(db: Session, approval_id: uuid.UUID) -> SalesQuoteApprovalStep | None:
    return (
        db.execute(
            select(SalesQuoteApprovalStep)
            .where(
                SalesQuoteApprovalStep.approval_id == approval_id,
                SalesQuoteApprovalStep.action == STEP_ACTION_PENDING,
                SalesQuoteApprovalStep.deleted_at.is_(None),
            )
            .order_by(SalesQuoteApprovalStep.step_no)
            .limit(1)
        )
        .scalars()
        .first()
    )


def _next_pending_step_after(
    db: Session, approval_id: uuid.UUID, step_no: int
) -> SalesQuoteApprovalStep | None:
    return (
        db.execute(
            select(SalesQuoteApprovalStep)
            .where(
                SalesQuoteApprovalStep.approval_id == approval_id,
                SalesQuoteApprovalStep.action == STEP_ACTION_PENDING,
                SalesQuoteApprovalStep.step_no > step_no,
            )
            .order_by(SalesQuoteApprovalStep.step_no)
            .limit(1)
        )
        .scalars()
        .first()
    )


def _steps(db: Session, approval_id: uuid.UUID) -> list[SalesQuoteApprovalStep]:
    return list(
        db.execute(
            select(SalesQuoteApprovalStep)
            .where(
                SalesQuoteApprovalStep.approval_id == approval_id,
                SalesQuoteApprovalStep.deleted_at.is_(None),
            )
            .order_by(SalesQuoteApprovalStep.step_no)
        ).scalars()
    )


# --------------------------------------------------------------------------- #
# serialisation
# --------------------------------------------------------------------------- #
def _step_dict(step: SalesQuoteApprovalStep) -> dict:
    return {field: getattr(step, field) for field in STEP_FIELDS}


def _summary(
    approval: SalesQuoteApproval,
    quote_code: str | None,
    steps: list[SalesQuoteApprovalStep],
) -> dict:
    current = next((s for s in steps if s.action == STEP_ACTION_PENDING), None)
    return {
        "id": approval.id,
        "quote_id": approval.quote_id,
        "quote_code": quote_code,
        "revision": approval.revision,
        "tier": approval.tier,
        "status": approval.status,
        "submitted_by": approval.submitted_by,
        "submitted_at": approval.submitted_at,
        "valid_until": approval.valid_until,
        "current_step_no": current.step_no if current else None,
        "current_approver_id": current.approver_id if current else None,
        "total_steps": len(steps),
        "snapshot_hash": approval.snapshot_hash,
    }


def approval_detail(db: Session, approval: SalesQuoteApproval) -> dict:
    quote = db.get(SalesQuote, approval.quote_id)
    steps = _steps(db, approval.id)
    payload = _summary(approval, quote.code if quote else None, steps)
    payload["steps"] = [_step_dict(step) for step in steps]
    payload["quote"] = (
        {
            "id": quote.id,
            "code": quote.code,
            "tier": quote.tier,
            "status": quote.status,
            "total_cents": int(quote.total_cents),
            "valid_until": quote.valid_until,
        }
        if quote
        else None
    )
    return payload


# --------------------------------------------------------------------------- #
# submit
# --------------------------------------------------------------------------- #
def submit_approval(
    db: Session,
    *,
    principal: Principal,
    quote_id: uuid.UUID,
    tier: str | None,
    client_ip: str | None,
    clock: Clock,
    iam,
    valid_days: int,
) -> dict:
    quote = get_quote(db, quote_id, principal.org_id)

    in_flight = (
        db.execute(
            select(SalesQuoteApproval).where(
                SalesQuoteApproval.quote_id == quote.id,
                SalesQuoteApproval.status == APPROVAL_STATUS_PENDING,
                SalesQuoteApproval.deleted_at.is_(None),
            )
        )
        .scalars()
        .first()
    )
    if in_flight is not None:
        in_flight_step = current_step(db, in_flight.id)
        raise ApiError(
            409,
            ERR_APPROVAL_IN_PROGRESS,
            "this quote already has an approval in progress",
            approval_id=str(in_flight.id),
            current_step_no=in_flight_step.step_no if in_flight_step else None,
        )

    resolved_tier = (tier or quote.tier or "").strip()
    plan = resolve_route(
        db,
        resolved_tier,
        int(quote.manual_discount_bps if quote.manual_discount_bps is not None else quote.discount_bps or 0),
        org_id=quote.org_id,
    )

    now = clock.now()
    snapshot_hash = calc_snapshot(quote)
    revision = (
        db.execute(
            select(func.max(SalesQuoteApproval.revision)).where(
                SalesQuoteApproval.quote_id == quote.id
            )
        ).scalar()
        or 0
    ) + 1

    approval = SalesQuoteApproval(
        org_id=quote.org_id,
        site_id=quote.site_id,
        quote_id=quote.id,
        revision=revision,
        tier=plan.tier,
        status=APPROVAL_STATUS_PENDING,
        submitted_by=principal.user_id,
        submitted_at=now,
        snapshot_hash=snapshot_hash,
        created_by=principal.user_id,
    )
    db.add(approval)
    db.flush()

    if plan.auto_approve:
        valid_until = now + timedelta(days=valid_days)
        step = SalesQuoteApprovalStep(
            org_id=quote.org_id,
            site_id=quote.site_id,
            approval_id=approval.id,
            step_no=plan.steps[0].step_no if plan.steps else 1,
            approver_id=principal.user_id,
            approver_role=plan.steps[0].approver_role if plan.steps else plan.tier,
            action=STEP_ACTION_APPROVED,
            comment=REP_WITHIN_AUTHORITY_COMMENT,
            acted_at=now,
            client_ip=client_ip,
            pending_since=now,
            created_by=principal.user_id,
        )
        db.add(step)
        approval.status = APPROVAL_STATUS_APPROVED
        approval.valid_until = valid_until
        approval.updated_at = now
        quote.status = QUOTE_STATUS_APPROVED
        quote.valid_until = valid_until
        quote.updated_at = now
        emit_quote_approved_event(
            db, approval=approval, quote=quote, moment=now, actor_id=principal.user_id
        )
    else:
        for route_step in plan.steps:
            approver_id = iam.resolve(quote.org_id, quote.site_id, route_step.approver_role)
            db.add(
                SalesQuoteApprovalStep(
                    org_id=quote.org_id,
                    site_id=quote.site_id,
                    approval_id=approval.id,
                    step_no=route_step.step_no,
                    approver_id=approver_id,
                    approver_role=route_step.approver_role,
                    action=STEP_ACTION_PENDING,
                    pending_since=now,
                    created_by=principal.user_id,
                )
            )
        quote.status = QUOTE_STATUS_PENDING
        quote.updated_at = now

    db.flush()
    return approval_detail(db, approval)


# --------------------------------------------------------------------------- #
# approve / reject
# --------------------------------------------------------------------------- #
def act_on_approval(
    db: Session,
    *,
    principal: Principal,
    approval_id: uuid.UUID,
    action: str,
    comment: str | None,
    client_ip: str | None,
    clock: Clock,
    valid_days: int,
) -> dict:
    approval = get_approval(db, approval_id, principal.org_id)

    if approval.status != APPROVAL_STATUS_PENDING:
        raise ApiError(
            409,
            ERR_APPROVAL_CLOSED,
            "approval is no longer pending",
            status=approval.status,
        )

    step = current_step(db, approval.id)
    if step is None:
        raise ApiError(409, ERR_NO_PENDING_STEP, "approval has no pending step")

    if step.approver_id != principal.user_id:
        raise ApiError(
            403,
            ERR_NOT_CURRENT_APPROVER,
            "only the approver of the current step may act on this approval",
            current_step_no=step.step_no,
            approver_role=step.approver_role,
            expected_approver_id=str(step.approver_id),
        )

    quote = get_quote(db, approval.quote_id, approval.org_id)
    actual_hash = calc_snapshot(quote)
    if actual_hash != approval.snapshot_hash:
        raise ApiError(
            409,
            ERR_QUOTE_CHANGED,
            "quote changed after the approval was submitted; submit again",
            expected=approval.snapshot_hash,
            actual=actual_hash,
            quote_id=str(quote.id),
        )

    text = (comment or "").strip()
    if action == STEP_ACTION_REJECTED and len(text) < MIN_REJECT_COMMENT_LENGTH:
        raise ApiError(
            422,
            ERR_REJECT_REASON_TOO_SHORT,
            "rejection reason must be at least 10 characters",
            min_length=MIN_REJECT_COMMENT_LENGTH,
            actual_length=len(text),
        )

    now = clock.now()
    step.action = action
    step.comment = text or None
    step.acted_at = now
    step.client_ip = client_ip
    step.updated_at = now

    if action == STEP_ACTION_APPROVED:
        following = _next_pending_step_after(db, approval.id, step.step_no)
        if following is None:
            valid_until = now + timedelta(days=valid_days)
            approval.status = APPROVAL_STATUS_APPROVED
            approval.valid_until = valid_until
            quote.status = QUOTE_STATUS_APPROVED
            quote.valid_until = valid_until
            emit_quote_approved_event(
                db, approval=approval, quote=quote, moment=now, actor_id=principal.user_id
            )
        else:
            following.pending_since = now
            following.updated_at = now
    else:
        approval.status = APPROVAL_STATUS_REJECTED
        quote.status = QUOTE_STATUS_REJECTED
        for later in _steps(db, approval.id):
            if later.step_no > step.step_no and later.action == STEP_ACTION_PENDING:
                later.action = STEP_ACTION_SKIPPED
                later.acted_at = now
                later.comment = "前序步骤驳回"
                later.updated_at = now

    approval.updated_at = now
    quote.updated_at = now

    if action == STEP_ACTION_REJECTED:
        db.flush()
        return approval_detail(db, approval)

    db.flush()
    return approval_detail(db, approval)


# --------------------------------------------------------------------------- #
# withdraw
# --------------------------------------------------------------------------- #
def withdraw_approval(
    db: Session, *, principal: Principal, approval_id: uuid.UUID, clock: Clock
) -> dict:
    approval = get_approval(db, approval_id, principal.org_id)

    if approval.submitted_by != principal.user_id:
        raise ApiError(
            403,
            ERR_NOT_SUBMITTER,
            "only the submitter may withdraw an approval",
            submitted_by=str(approval.submitted_by),
        )
    if approval.status != APPROVAL_STATUS_PENDING:
        raise ApiError(
            409,
            ERR_APPROVAL_CLOSED,
            "approval is no longer pending",
            status=approval.status,
        )

    now = clock.now()
    for step in _steps(db, approval.id):
        if step.action == STEP_ACTION_PENDING:
            step.action = STEP_ACTION_SKIPPED
            step.acted_at = now
            step.comment = "提交人撤回"
            step.updated_at = now

    approval.status = APPROVAL_STATUS_WITHDRAWN
    approval.updated_at = now

    quote = db.get(SalesQuote, approval.quote_id)
    if quote is not None:
        quote.status = QUOTE_STATUS_DRAFT
        quote.valid_until = None
        quote.updated_at = now

    db.flush()
    return approval_detail(db, approval)


# --------------------------------------------------------------------------- #
# inbox tabs
# --------------------------------------------------------------------------- #
def list_approvals(
    db: Session,
    *,
    principal: Principal,
    tab: str,
    page: int,
    page_size: int,
) -> dict:
    if tab not in TABS:
        raise ApiError(
            422, ERR_INVALID_TAB, "tab must be one of todo, mine, done", tab=tab
        )

    conditions = [
        SalesQuoteApproval.org_id == principal.org_id,
        SalesQuoteApproval.deleted_at.is_(None),
    ]

    if tab == TAB_MINE:
        conditions.append(SalesQuoteApproval.submitted_by == principal.user_id)
    elif tab == TAB_TODO:
        first_pending = (
            select(func.min(SalesQuoteApprovalStep.step_no))
            .where(
                SalesQuoteApprovalStep.approval_id == SalesQuoteApproval.id,
                SalesQuoteApprovalStep.action == STEP_ACTION_PENDING,
            )
            .correlate(SalesQuoteApproval)
            .scalar_subquery()
        )
        is_my_current_step = (
            select(SalesQuoteApprovalStep.id)
            .where(
                SalesQuoteApprovalStep.approval_id == SalesQuoteApproval.id,
                SalesQuoteApprovalStep.action == STEP_ACTION_PENDING,
                SalesQuoteApprovalStep.approver_id == principal.user_id,
                SalesQuoteApprovalStep.step_no == first_pending,
            )
            .exists()
        )
        conditions.append(SalesQuoteApproval.status == APPROVAL_STATUS_PENDING)
        conditions.append(is_my_current_step)
    else:  # TAB_DONE
        acted_by_me = (
            select(SalesQuoteApprovalStep.id)
            .where(
                SalesQuoteApprovalStep.approval_id == SalesQuoteApproval.id,
                SalesQuoteApprovalStep.approver_id == principal.user_id,
                SalesQuoteApprovalStep.action.in_(
                    (STEP_ACTION_APPROVED, STEP_ACTION_REJECTED)
                ),
            )
            .exists()
        )
        conditions.append(acted_by_me)

    total = int(
        db.execute(
            select(func.count()).select_from(SalesQuoteApproval).where(*conditions)
        ).scalar()
        or 0
    )
    rows = list(
        db.execute(
            select(SalesQuoteApproval)
            .where(*conditions)
            .order_by(
                SalesQuoteApproval.submitted_at.desc(), SalesQuoteApproval.id.desc()
            )
            .limit(page_size)
            .offset((page - 1) * page_size)
        ).scalars()
    )

    approval_ids = [row.id for row in rows]
    quote_ids = {row.quote_id for row in rows}
    codes: dict[uuid.UUID, str] = {}
    if quote_ids:
        codes = {
            quote_id: code
            for quote_id, code in db.execute(
                select(SalesQuote.id, SalesQuote.code).where(SalesQuote.id.in_(quote_ids))
            ).all()
        }
    steps_by_approval: dict[uuid.UUID, list[SalesQuoteApprovalStep]] = {
        approval_id: [] for approval_id in approval_ids
    }
    if approval_ids:
        for step in (
            db.execute(
                select(SalesQuoteApprovalStep)
                .where(SalesQuoteApprovalStep.approval_id.in_(approval_ids))
                .order_by(SalesQuoteApprovalStep.step_no)
            )
            .scalars()
        ):
            steps_by_approval[step.approval_id].append(step)

    return {
        "items": [
            _summary(row, codes.get(row.quote_id), steps_by_approval[row.id])
            for row in rows
        ],
        "total": total,
        "page": page,
        "page_size": page_size,
    }
