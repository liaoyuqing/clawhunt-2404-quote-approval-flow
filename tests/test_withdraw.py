"""Withdraw -- submitter only, pending only, no snapshot check."""

from __future__ import annotations

from sqlalchemy import select, text

from app.models.outbox import SalesOutbox
from app.models.quote import SalesQuote
from tests.helpers import (
    SALES_MANAGER,
    SITE_MANAGER,
    approve,
    make_quote,
    submit,
    withdraw,
)


def test_submitter_withdraws_and_steps_are_skipped(client, db):
    quote = make_quote(db, tier="site_manager", discount_bps=1500)
    approval = submit(client, quote.id).json()

    response = withdraw(client, approval["id"], )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "withdrawn"
    assert body["current_step_no"] is None
    assert [step["action"] for step in body["steps"]] == ["skipped", "skipped"]
    assert body["steps"][0]["comment"] == "提交人撤回"

    db.expire_all()
    refreshed = db.get(SalesQuote, quote.id)
    assert refreshed.status == "draft"
    assert refreshed.valid_until is None
    assert db.execute(select(SalesOutbox)).scalars().all() == []


def test_withdraw_then_resubmit_is_a_new_revision(client, db):
    quote = make_quote(db, tier="site_manager", discount_bps=1500)
    first = submit(client, quote.id).json()
    withdraw(client, first["id"])

    second = submit(client, quote.id).json()

    assert second["revision"] == 2
    assert second["status"] == "pending"
    assert second["total_steps"] == 2
    db.expire_all()
    assert db.get(SalesQuote, quote.id).status == "pending_approval"


def test_non_submitter_cannot_withdraw(client, db):
    quote = make_quote(db, tier="site_manager", discount_bps=1500)
    approval = submit(client, quote.id).json()

    response = withdraw(client, approval["id"], SALES_MANAGER, "sales_manager")

    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "NOT_SUBMITTER"


def test_withdraw_twice_returns_409(client, db):
    quote = make_quote(db, tier="site_manager", discount_bps=1500)
    approval = submit(client, quote.id).json()
    withdraw(client, approval["id"])

    response = withdraw(client, approval["id"])

    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "APPROVAL_CLOSED"


def test_approved_quote_cannot_be_withdrawn(client, db):
    quote = make_quote(db, tier="rep", discount_bps=300)
    approval = submit(client, quote.id).json()
    assert approval["status"] == "approved"

    response = withdraw(client, approval["id"])

    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "APPROVAL_CLOSED"


def test_approving_a_withdrawn_approval_returns_409(client, db):
    quote = make_quote(db, tier="site_manager", discount_bps=1500)
    approval = submit(client, quote.id).json()
    withdraw(client, approval["id"])

    response = approve(client, approval["id"], SALES_MANAGER, "sales_manager")

    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "APPROVAL_CLOSED"


def test_withdraw_ignores_a_changed_quote_on_purpose(client, db):
    """The submitter may take back a stale quote -- no 409 here."""
    quote = make_quote(db, tier="site_manager", discount_bps=1500)
    approval = submit(client, quote.id).json()
    db.execute(
        text("UPDATE sales_quotes SET total_cents = total_cents - 500 WHERE id = :qid"),
        {"qid": str(quote.id)},
    )
    db.commit()

    response = withdraw(client, approval["id"])

    assert response.status_code == 200
    assert response.json()["status"] == "withdrawn"


def test_foreign_approval_is_invisible(client, db):
    from tests.helpers import OTHER_ORG

    quote = make_quote(db, tier="site_manager", discount_bps=1500)
    approval = submit(client, quote.id).json()

    response = withdraw(client, approval["id"], SALES_MANAGER, "sales_manager")
    assert response.status_code == 403

    from tests.helpers import headers

    foreign = client.post(
        "/api/sales/approvals/" + approval["id"] + "/withdraw",
        headers=headers(approval["submitted_by"], org_id=OTHER_ORG),
    )
    assert foreign.status_code == 404
