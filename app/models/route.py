"""Approval route configuration.

Routes live in a table (not in Python) so a change of approval chain is a data
change, not a deploy. A row with org_id IS NULL is the platform default; an
org-specific row with the same tier/step_no overrides it.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Integer, String, UniqueConstraint, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, PkMixin


class SalesApprovalRoute(Base, PkMixin):
    __tablename__ = "sales_approval_routes"
    __table_args__ = (
        UniqueConstraint("org_id", "tier", "step_no", name="uq_sales_approval_routes_tier_step"),
    )

    org_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), nullable=True, index=True
    )
    site_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    tier: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    step_no: Mapped[int] = mapped_column(Integer, nullable=False)
    approver_role: Mapped[str] = mapped_column(String(30), nullable=False)
    # Discount ceiling this tier is allowed to sign off, in basis points.
    max_discount_bps: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # True for the rep tier: no human chain, the quote is approved on submit.
    auto_approve: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )
