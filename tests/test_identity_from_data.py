"""AC1/AC3 -- the current approver comes from data, not from a header role.

The 403 path and the two-level site_manager chain must be driven by the rows
written at submit time: sales_approval_steps.approver_id (resolved through the
IAM directory) plus sales_approval_steps.approver_role (copied from the
sales_approval_routes rows). These tests read those rows back and prove the
API compares against them, not against X-User-Role or a hardcoded id.
"""

from __future__ import annotations

import uuid

from sqlalchemy import select

from app.models.approval import SalesQuoteApprovalStep
from tests.helpers import (
    ORG,
    SALES_MANAGER,
    SITE,
    SITE_MANAGER,
    approval_detail,
    approve,
    make_quote,
    submit,
)


def _steps(db, approval_id: str) -> list[SalesQuoteApprovalStep]:
    db.rollback()  # drop any snapshot; the API session committed already
    return list(
        db.scalars(
            select(SalesQuoteApprovalStep)
            .where(
                SalesQuoteApprovalStep.approval_id == uuid.UUID(approval_id),
                SalesQuoteApprovalStep.org_id == ORG,
            )
            .order_by(SalesQuoteApprovalStep.step_no)
        )
    )


def test_403_expected_approver_is_the_step_row(client, db, iam):
    quote = make_quote(db, tier="site_manager", discount_bps=1500)
    approval = submit(client, quote.id).json()

    steps = _steps(db, approval["id"])
    assert len(steps) == 2  # site_manager tier: sales_manager then site_manager
    step = steps[0]
    assert step.approver_role == "sales_manager"
    assert step.approver_id == iam.resolve(ORG, SITE, "sales_manager")
    assert step.approver_id == SALES_MANAGER
    assert iam.get_roles(step.approver_id) == ("sales_manager",)

    # A caller whose header role says site_manager is still not the stored
    # approver: the 403 echoes the database row, not the header.
    response = approve(client, approval["id"], SITE_MANAGER, "site_manager")
    assert response.status_code == 403
    detail = response.json()["detail"]
    assert detail["code"] == "NOT_CURRENT_APPROVER"
    assert detail["expected_approver_id"] == str(step.approver_id)
    assert detail["approver_role"] == step.approver_role

    # The stored approver may act even when the header role is empty or wrong.
    ok = approve(client, approval["id"], step.approver_id, "")
    assert ok.status_code == 200
    assert approval_detail(client, approval["id"]).status_code == 200


def test_site_manager_level_identity_comes_from_route_and_directory(client, db, iam):
    quote = make_quote(db, tier="site_manager", discount_bps=1500)
    approval = submit(client, quote.id).json()

    first = approve(client, approval["id"], SALES_MANAGER, "sales_manager")
    assert first.status_code == 200

    steps = _steps(db, approval["id"])
    assert [s.approver_role for s in steps] == ["sales_manager", "site_manager"]
    assert steps[1].approver_id == iam.get_site_manager(SITE)
    assert steps[1].approver_id == SITE_MANAGER
    assert steps[1].action == "pending"

    # The first approver can no longer sign step 2; the expected id is read
    # from the second step row.
    blocked = approve(client, approval["id"], SALES_MANAGER, "sales_manager")
    assert blocked.status_code == 403
    assert blocked.json()["detail"]["expected_approver_id"] == str(
        steps[1].approver_id
    )

    done = approve(client, approval["id"], SITE_MANAGER, "")
    assert done.status_code == 200
    assert done.json()["status"] == "approved"
