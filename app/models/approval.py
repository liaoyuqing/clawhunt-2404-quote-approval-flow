"""Approval header and append-only step rows."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.constants import (
    APPROVAL_STATUS_PENDING,
    STEP_ACTION_PENDING,
    TIER_REP,
)
from app.models.base import AuditMixin, Base, PkMixin, TenantMixin


class SalesQuoteApproval(Base, PkMixin, TenantMixin, AuditMixin):
    __tablename__ = "sales_quote_approvals"
    __table_args__ = (
        UniqueConstraint("quote_id", "revision", name="uq_sales_quote_approvals_quote_rev"),
        # At most one in-flight approval per quote; the service also checks this
        # to return a friendly 409, the index is the last line of defence.
        Index(
            "uq_sales_quote_approvals_pending",
            "quote_id",
            unique=True,
            postgresql_where=text("status = 'pending'"),
        ),
        Index("ix_sales_quote_approvals_status", "status"),
        Index("ix_sales_quote_approvals_submitted_by", "submitted_by"),
    )

    quote_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("sales_quotes.id", ondelete="RESTRICT"),
        nullable=False,
    )
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    tier: Mapped[str] = mapped_column(String(30), nullable=False, default=TIER_REP)
    status: Mapped[str] = mapped_column(
        String(30), nullable=False, default=APPROVAL_STATUS_PENDING
    )
    submitted_by: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    submitted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    snapshot_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    valid_until: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class SalesQuoteApprovalStep(Base, PkMixin, TenantMixin, AuditMixin):
    """One row per approval step. Append-only at the database level.

    A trigger installed by the migration refuses UPDATEs of approval_id,
    step_no, approver_id and approver_role, refuses any change to a step whose
    action already left 'pending', and refuses DELETE outright. Only
    pending -> approved / rejected / skipped transitions are allowed, plus
    reminder bookkeeping on still-pending rows.
    """

    __tablename__ = "sales_quote_approval_steps"
    __table_args__ = (
        UniqueConstraint("approval_id", "step_no", name="uq_sales_quote_approval_steps_no"),
        Index("ix_sales_quote_approval_steps_approver", "approver_id", "action"),
        Index("ix_sales_quote_approval_steps_pending", "approval_id", "action"),
    )

    approval_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("sales_quote_approvals.id", ondelete="RESTRICT"),
        nullable=False,
    )
    step_no: Mapped[int] = mapped_column(Integer, nullable=False)
    approver_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    approver_role: Mapped[str] = mapped_column(String(30), nullable=False)
    action: Mapped[str] = mapped_column(
        String(20), nullable=False, default=STEP_ACTION_PENDING
    )
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    acted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    client_ip: Mapped[str | None] = mapped_column(String(45), nullable=True)
    # When this step became the current step; the 24h/48h clock starts here so a
    # second-level approver is not punished for the first approver's latency.
    pending_since: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    reminded_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    escalated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
