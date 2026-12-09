"""Approval route resolution.

A route answers two questions for a quote: who has to sign it (the ordered
step chain) and how much discount this tier may authorise at all. Both live in
sales_approval_routes so the chain can change without a deploy.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.constants import (
    ERR_OUT_OF_AUTHORITY,
    ERR_UNKNOWN_TIER,
    ROLE_REGIONAL_DIRECTOR,
    ROLE_REP,
    ROLE_SALES_MANAGER,
    ROLE_SITE_MANAGER,
    TIER_REGIONAL_DIRECTOR,
    TIER_REP,
    TIER_SITE_MANAGER,
)
from app.core.errors import ApiError
from app.models.quote import SalesQuote
from app.models.route import SalesApprovalRoute

# tier, step_no, approver_role, discount ceiling (bps), auto_approve
DEFAULT_ROUTES: tuple[tuple[str, int, str, int, bool], ...] = (
    (TIER_REP, 1, ROLE_REP, 1000, True),
    (TIER_SITE_MANAGER, 1, ROLE_SALES_MANAGER, 2000, False),
    (TIER_SITE_MANAGER, 2, ROLE_SITE_MANAGER, 2000, False),
    (TIER_REGIONAL_DIRECTOR, 1, ROLE_SALES_MANAGER, 3000, False),
    (TIER_REGIONAL_DIRECTOR, 2, ROLE_SITE_MANAGER, 3000, False),
    (TIER_REGIONAL_DIRECTOR, 3, ROLE_REGIONAL_DIRECTOR, 3000, False),
)


@dataclass(frozen=True)
class RouteStep:
    step_no: int
    approver_role: str


@dataclass(frozen=True)
class RoutePlan:
    tier: str
    max_discount_bps: int
    auto_approve: bool
    steps: tuple[RouteStep, ...]


def effective_discount_bps(quote: SalesQuote) -> int:
    """manual_discount_bps overrides the catalogue discount when present."""
    if quote.manual_discount_bps is not None:
        return int(quote.manual_discount_bps)
    return int(quote.discount_bps or 0)


def seed_approval_routes(db: Session) -> int:
    """Insert the default platform routes when missing. Idempotent."""
    existing = {
        (row.tier, row.step_no)
        for row in db.execute(
            select(SalesApprovalRoute).where(SalesApprovalRoute.org_id.is_(None))
        ).scalars()
    }
    added = 0
    for tier, step_no, role, ceiling, auto in DEFAULT_ROUTES:
        if (tier, step_no) in existing:
            continue
        db.add(
            SalesApprovalRoute(
                org_id=None,
                tier=tier,
                step_no=step_no,
                approver_role=role,
                max_discount_bps=ceiling,
                auto_approve=auto,
            )
        )
        added += 1
    db.flush()
    return added


def _rows_for_tier(
    db: Session, tier: str, org_id: uuid.UUID | None
) -> list[SalesApprovalRoute]:
    rows = list(
        db.execute(
            select(SalesApprovalRoute)
            .where(SalesApprovalRoute.tier == tier)
            .order_by(SalesApprovalRoute.step_no)
        ).scalars()
    )
    if not rows:
        return []
    # org specific step overrides the platform default for the same step_no
    merged: dict[int, SalesApprovalRoute] = {}
    for row in rows:
        if row.org_id is None:
            merged.setdefault(row.step_no, row)
    if org_id is not None:
        for row in rows:
            if row.org_id == org_id:
                merged[row.step_no] = row
    return [merged[step_no] for step_no in sorted(merged)]


def resolve_route(
    db: Session, tier: str, discount_bps: int, org_id: uuid.UUID | None = None
) -> RoutePlan:
    """Return the ordered step chain or a 422 explaining why not."""
    tier = (tier or "").strip()
    rows = _rows_for_tier(db, tier, org_id)
    if not rows:
        raise ApiError(
            422,
            ERR_UNKNOWN_TIER,
            "no approval route is configured for tier " + repr(tier),
            tier=tier,
        )
    ceiling = max(int(row.max_discount_bps) for row in rows)
    if int(discount_bps) > ceiling:
        raise ApiError(
            422,
            ERR_OUT_OF_AUTHORITY,
            "discount exceeds the authority of tier " + repr(tier),
            tier=tier,
            max_discount_bps=ceiling,
            actual_discount_bps=int(discount_bps),
        )
    return RoutePlan(
        tier=tier,
        max_discount_bps=ceiling,
        auto_approve=any(row.auto_approve for row in rows),
        steps=tuple(
            RouteStep(step_no=row.step_no, approver_role=row.approver_role) for row in rows
        ),
    )
