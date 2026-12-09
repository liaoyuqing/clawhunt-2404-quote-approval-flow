"""POST /api/sales/quotes/{qid}/submit -- routing, authority, snapshot."""

from __future__ import annotations

import uuid
from datetime import timedelta

from sqlalchemy import func, select

from app.constants import QUOTE_STATUS_PENDING
from app.models.outbox import SalesOutbox
from app.models.quote import SalesQuote
from app.services.snapshot import calc_snapshot
from tests.helpers import (
    BASE_TIME,
    ORG,
    OTHER_ORG,
    REP_USER,
    SALES_MANAGER,
    SITE_MANAGER,
    headers,
    make_quote,
    submit,
)


def test_rep_tier_auto_approves_and_records_step(client, db, clock):
    quote = make_quote(db, tier="rep", discount_bps=800)

    response = submit(client, quote.id, REP_USER, "rep")

    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "approved"
    assert body["tier"] == "rep"
    assert body["total_steps"] == 1
    assert body["current_step_no"] is None

    step = body["steps"][0]
    assert step["action"] == "approved"
    assert step["comment"] == "顾问权限内"
    assert step["approver_id"] == str(REP_USER)
    assert step["approver_role"] == "rep"
    assert step["client_ip"] == "203.0.113.7"

    db.refresh(quote)
    assert quote.status == "approved"
    assert quote.valid_until == BASE_TIME + timedelta(days=15)


def test_rep_tier_writes_quote_approved_event(client, db, clock):
    quote = make_quote(db, tier="rep", discount_bps=300)
    submit(client, quote.id, REP_USER, "rep")

    events = db.execute(select(SalesOutbox)).scalars().all()
    assert len(events) == 1
    event = events[0]
    assert event.event_type == "quote.approved"
    assert event.aggregate_id == quote.id
    assert event.payload["quote_id"] == str(quote.id)
    assert event.payload["tier"] == "rep"
    assert event.payload["subscriptions"] == ["room_reservation", "contract_draft"]
    assert event.published_at is None


def test_rep_above_authority_returns_422(client, db):
    quote = make_quote(db, tier="rep", discount_bps=1500)

    response = submit(client, quote.id, REP_USER, "rep")

    assert response.status_code == 422
    detail = response.json()["detail"]
    assert detail["code"] == "OUT_OF_AUTHORITY"
    assert detail["max_discount_bps"] == 1000
    assert detail["actual_discount_bps"] == 1500


def test_manual_discount_overrides_catalogue_discount(client, db):
    # catalogue says 100 bps but the rep hand-wrote 1200 bps: authority must
    # be judged on the manual figure.
    quote = make_quote(db, tier="rep", discount_bps=100, manual_discount_bps=1200)

    response = submit(client, quote.id, REP_USER, "rep")

    assert response.status_code == 422
    assert response.json()["detail"]["actual_discount_bps"] == 1200


def test_site_manager_tier_creates_two_ordered_steps(client, db):
    quote = make_quote(db, tier="site_manager", discount_bps=1500)

    response = submit(client, quote.id, REP_USER, "rep")

    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "pending"
    assert body["total_steps"] == 2
    assert [step["approver_role"] for step in body["steps"]] == [
        "sales_manager",
        "site_manager",
    ]
    assert [step["approver_id"] for step in body["steps"]] == [
        str(SALES_MANAGER),
        str(SITE_MANAGER),
    ]
    assert [step["step_no"] for step in body["steps"]] == [1, 2]
    assert all(step["action"] == "pending" for step in body["steps"])
    assert body["current_step_no"] == 1
    assert body["current_approver_id"] == str(SALES_MANAGER)

    db.refresh(quote)
    assert quote.status == QUOTE_STATUS_PENDING


def test_snapshot_hash_is_sha256_of_calc_snapshot(client, db):
    quote = make_quote(db, tier="site_manager", discount_bps=1500)
    body = submit(client, quote.id, REP_USER, "rep").json()

    db.refresh(quote)
    expected = calc_snapshot(quote)
    assert body["snapshot_hash"] == expected
    assert len(expected) == 64
    int(expected, 16)  # hex digest


def test_duplicate_submit_returns_409(client, db):
    quote = make_quote(db, tier="site_manager", discount_bps=1500)
    first = submit(client, quote.id, REP_USER, "rep")
    assert first.status_code == 201

    second = submit(client, quote.id, REP_USER, "rep")

    assert second.status_code == 409
    detail = second.json()["detail"]
    assert detail["code"] == "APPROVAL_IN_PROGRESS"
    assert detail["approval_id"] == first.json()["id"]
    assert detail["current_step_no"] == 1


def test_submit_missing_quote_returns_404(client):
    response = submit(client, uuid.uuid4(), REP_USER, "rep")
    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "QUOTE_NOT_FOUND"


def test_submit_unknown_tier_returns_422(client, db):
    quote = make_quote(db, tier="vip_platinum", discount_bps=100)
    response = submit(client, quote.id, REP_USER, "rep")
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "UNKNOWN_TIER"


def test_submit_requires_authentication(client, db):
    quote = make_quote(db, tier="rep")
    response = client.post("/api/sales/quotes/" + str(quote.id) + "/submit", json={})
    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "UNAUTHENTICATED"


def test_submit_is_scoped_to_the_caller_org(client, db):
    foreign = make_quote(db, tier="rep", org_id=OTHER_ORG, site_id=None)
    response = submit(client, foreign.id, REP_USER, "rep")
    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "QUOTE_NOT_FOUND"


def test_second_revision_gets_a_new_approval_after_withdraw(client, db):
    quote = make_quote(db, tier="site_manager", discount_bps=1500)
    first = submit(client, quote.id, REP_USER, "rep").json()
    client.post(
        "/api/sales/approvals/" + first["id"] + "/withdraw",
        headers=headers(REP_USER, "rep"),
    )

    second = submit(client, quote.id, REP_USER, "rep").json()

    assert second["revision"] == first["revision"] + 1
    assert second["id"] != first["id"]
