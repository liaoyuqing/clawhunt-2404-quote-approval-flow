"""AC1 -- only the approver of the current step may act."""

from __future__ import annotations

from app.constants import APPROVAL_STATUS_APPROVED
from tests.helpers import (
    ORG,
    OUTSIDER,
    SALES_MANAGER,
    SITE_MANAGER,
    approve,
    headers,
    make_quote,
    submit,
)


def test_non_current_approver_gets_403(client, db):
    """AC1: the second-step approver cannot sign step 1."""
    quote = make_quote(db, tier="site_manager", discount_bps=1500)
    approval = submit(client, quote.id).json()

    response = approve(client, approval["id"], SITE_MANAGER, "site_manager")

    assert response.status_code == 403
    detail = response.json()["detail"]
    assert detail["code"] == "NOT_CURRENT_APPROVER"
    assert detail["current_step_no"] == 1
    assert detail["expected_approver_id"] == str(SALES_MANAGER)


def test_unrelated_user_gets_403(client, db):
    quote = make_quote(db, tier="site_manager", discount_bps=1500)
    approval = submit(client, quote.id).json()

    response = approve(client, approval["id"], OUTSIDER, "employee")

    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "NOT_CURRENT_APPROVER"


def test_current_approver_cannot_skip_ahead(client, db):
    quote = make_quote(db, tier="regional_director", discount_bps=2900)
    approval = submit(client, quote.id).json()
    assert approval["total_steps"] == 3

    approve(client, approval["id"], SALES_MANAGER, "sales_manager")
    response = approve(client, approval["id"], OUTSIDER, "regional_director")

    assert response.status_code == 403
    assert response.json()["detail"]["current_step_no"] == 2


def test_closed_approval_returns_409(client, db):
    quote = make_quote(db, tier="site_manager", discount_bps=1500)
    approval = submit(client, quote.id).json()
    approve(client, approval["id"], SALES_MANAGER, "sales_manager")
    approve(client, approval["id"], SITE_MANAGER, "site_manager")

    response = approve(client, approval["id"], SITE_MANAGER, "site_manager")

    assert response.status_code == 409
    detail = response.json()["detail"]
    assert detail["code"] == "APPROVAL_CLOSED"
    assert detail["status"] == APPROVAL_STATUS_APPROVED


def test_approval_from_another_org_returns_404(client, db):
    from tests.helpers import OTHER_ORG

    quote = make_quote(db, tier="site_manager", discount_bps=1500)
    approval = submit(client, quote.id).json()

    response = client.post(
        "/api/sales/approvals/" + approval["id"] + "/approve",
        json={},
        headers=headers(SALES_MANAGER, "sales_manager", org_id=OTHER_ORG),
    )

    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "NOT_FOUND"


def test_approve_records_comment_client_ip_and_actor(client, db):
    quote = make_quote(db, tier="site_manager", discount_bps=1500)
    approval = submit(client, quote.id).json()

    response = approve(
        client, approval["id"], SALES_MANAGER, "sales_manager", comment="  同意，价格合理  "
    )

    assert response.status_code == 200
    step = response.json()["steps"][0]
    assert step["action"] == "approved"
    assert step["comment"] == "同意，价格合理"
    assert step["client_ip"] == "203.0.113.7"
    assert step["acted_at"] is not None
