"""HTTP surface for the quote approval workflow."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.orm import Session

from app.api.deps import (
    client_ip,
    get_clock,
    get_db,
    get_iam,
    get_principal,
    get_settings,
)
from app.core.clock import Clock
from app.core.config import Settings
from app.core.iam import IamDirectory, Principal
from app.schemas.approval import (
    ActionIn,
    ApprovalDetail,
    ApprovalPage,
    SubmitIn,
)
from app.services import approvals as service
from app.services.approvals import get_approval

router = APIRouter(prefix="/api/sales", tags=["sales-approvals"])


@router.post(
    "/quotes/{quote_id}/submit",
    response_model=ApprovalDetail,
    status_code=status.HTTP_201_CREATED,
    summary="Submit a quote for approval",
    responses={
        404: {"description": "quote not found"},
        409: {"description": "an approval is already in progress"},
        422: {"description": "unknown tier or discount above the tier authority"},
    },
)
def submit_quote(
    quote_id: uuid.UUID,
    payload: SubmitIn,
    request: Request,
    principal: Annotated[Principal, Depends(get_principal)],
    db: Annotated[Session, Depends(get_db)],
    clock: Annotated[Clock, Depends(get_clock)],
    iam: Annotated[IamDirectory, Depends(get_iam)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict:
    result = service.submit_approval(
        db,
        principal=principal,
        quote_id=quote_id,
        tier=payload.tier,
        client_ip=client_ip(request),
        clock=clock,
        iam=iam,
        valid_days=settings.approval_valid_days,
    )
    db.commit()
    return result


@router.get(
    "/approvals",
    response_model=ApprovalPage,
    summary="Inbox tabs: todo / mine / done",
)
def list_approvals(
    principal: Annotated[Principal, Depends(get_principal)],
    db: Annotated[Session, Depends(get_db)],
    tab: str = Query(default="todo", description="todo | mine | done"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> dict:
    return service.list_approvals(
        db, principal=principal, tab=tab, page=page, page_size=page_size
    )


@router.get(
    "/approvals/{approval_id}",
    response_model=ApprovalDetail,
    summary="Approval detail with every step",
)
def get_approval_detail(
    approval_id: uuid.UUID,
    principal: Annotated[Principal, Depends(get_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    approval = get_approval(db, approval_id, principal.org_id)
    return service.approval_detail(db, approval)


@router.post(
    "/approvals/{approval_id}/approve",
    response_model=ApprovalDetail,
    summary="Approve the current step",
    responses={
        403: {"description": "caller is not the current step approver"},
        409: {"description": "approval closed or quote changed since submit"},
    },
)
def approve(
    approval_id: uuid.UUID,
    payload: ActionIn,
    request: Request,
    principal: Annotated[Principal, Depends(get_principal)],
    db: Annotated[Session, Depends(get_db)],
    clock: Annotated[Clock, Depends(get_clock)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict:
    result = service.act_on_approval(
        db,
        principal=principal,
        approval_id=approval_id,
        action="approved",
        comment=payload.comment,
        client_ip=client_ip(request),
        clock=clock,
        valid_days=settings.approval_valid_days,
    )
    db.commit()
    return result


@router.post(
    "/approvals/{approval_id}/reject",
    response_model=ApprovalDetail,
    summary="Reject the current step (reason >= 10 chars)",
    responses={
        403: {"description": "caller is not the current step approver"},
        409: {"description": "approval closed or quote changed since submit"},
        422: {"description": "rejection reason too short"},
    },
)
def reject(
    approval_id: uuid.UUID,
    payload: ActionIn,
    request: Request,
    principal: Annotated[Principal, Depends(get_principal)],
    db: Annotated[Session, Depends(get_db)],
    clock: Annotated[Clock, Depends(get_clock)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict:
    result = service.act_on_approval(
        db,
        principal=principal,
        approval_id=approval_id,
        action="rejected",
        comment=payload.comment,
        client_ip=client_ip(request),
        clock=clock,
        valid_days=settings.approval_valid_days,
    )
    db.commit()
    return result


@router.post(
    "/approvals/{approval_id}/withdraw",
    response_model=ApprovalDetail,
    summary="Withdraw a pending approval (submitter only)",
    responses={
        403: {"description": "caller is not the submitter"},
        409: {"description": "approval already closed"},
    },
)
def withdraw(
    approval_id: uuid.UUID,
    principal: Annotated[Principal, Depends(get_principal)],
    db: Annotated[Session, Depends(get_db)],
    clock: Annotated[Clock, Depends(get_clock)],
) -> dict:
    result = service.withdraw_approval(
        db, principal=principal, approval_id=approval_id, clock=clock
    )
    db.commit()
    return result