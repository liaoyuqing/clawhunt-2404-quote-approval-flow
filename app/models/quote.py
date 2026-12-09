"""Minimal sales_quotes projection.

The quote entity itself belongs to the quote workbench ticket. This service
only needs the mutable fields that feed calc_snapshot plus the status /
valid_until columns the approval flow writes. README documents the seam: when
the real quotes table lands, keep these column names or map them in one place.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import BigInteger, DateTime, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.constants import QUOTE_STATUS_DRAFT, TIER_REP
from app.models.base import AuditMixin, Base, PkMixin, TenantMixin


class SalesQuote(Base, PkMixin, TenantMixin, AuditMixin):
    __tablename__ = "sales_quotes"
    __table_args__ = (UniqueConstraint("org_id", "code"),)

    code: Mapped[str] = mapped_column(String(40), nullable=False)
    unit_id: Mapped[str] = mapped_column(String(40), nullable=False)
    seat_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    lease_months: Mapped[int] = mapped_column(Integer, nullable=False, default=12)
    list_amount_cents: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    discount_bps: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    manual_discount_bps: Mapped[int | None] = mapped_column(Integer, nullable=True)
    free_rent_days: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_cents: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)

    tier: Mapped[str] = mapped_column(String(30), nullable=False, default=TIER_REP)
    status: Mapped[str] = mapped_column(
        String(30), nullable=False, default=QUOTE_STATUS_DRAFT
    )
    valid_until: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    note: Mapped[str | None] = mapped_column(String(500), nullable=True)
