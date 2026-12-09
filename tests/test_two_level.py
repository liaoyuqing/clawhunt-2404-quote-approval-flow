"""AC3 -- site_manager quotes need two signatures in order."""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select

from app.models.outbox import SalesOutbox
from app.models.quote import SalesQuote
from tests.helpers import (
    BASE_TIME,
    SALES_MANAGER,
    SITE_MANAGER,
    approve,
    make_quote,
    parse_dt,
    submit,
)


def test_site_manager_requires_both_levels(client, db, clock):
    quote = make_quote(db, tier="site_manager", discount_bps=1500)
    approval = submit(client, quote.id).json()

    first = approve(client, approval["id"], SALES_MANAGER, "sales_manager")

    assert first.status_code == 200
    body = first.json()
    assert body["status"] == "pending"          # not approved yet
    assert body["current_step_no"] == 2
    assert body["current_approver_id"] == str(SITE_MANAGER)
    assert body["valid_until"] is None
    assert body["steps"][1]["action"] == "pending"

    db.refresh(quote)
    assert quote.status == "pending_approval"
    assert quote.valid_until is None
    assert db.execute(select(SalesOutbox)).scalars().all() == []

    second = approve(client, approval["id"], SITE_MANAGER, "site_manager")

    assert second.status_code == 200
    body = second.json()
    assert body["status"] == "approved"
    assert parse_dt(body["valid_until"]) == BASE_TIME + timedelta(days=15)

    db.refresh(quote)
    assert quote.status == "approved"
    assert quote.valid_until == BASE_TIME + timedelta(days=15)


def test_final_approval_emits_exactly_one_event(client, db, clock):
    quote = make_quote(db, tier="site_manager", discount_bps=1500)
    approval = submit(client, quote.id).json()
    assert db.execute(select(SalesOutbox)).scalars().all() == []

    approve(client, approval["id"], SALES_MANAGER, "sales_manager")
    assert db.execute(select(SalesOutbox)).scalars().all() == []

    approve(client, approval["id"], SITE_MANAGER, "site_manager")

    events = db.execute(select(SalesOutbox)).scalars().all()
    assert len(events) == 1
    assert events[0].event_type == "quote.approved"
    assert events[0].payload["approved_at"] == BASE_TIME.isoformat()
    assert events[0].payload["valid_until"] == (BASE_TIME + timedelta(days=15)).isoformat()


def test_valid_until_uses_the_frozen_clock(client, db, clock):
    quote = make_quote(db, tier="site_manager", discount_bps=1500)
    approval = submit(client, quote.id).json()
    clock.advance(hours=6)

    approve(client, approval["id"], SALES_MANAGER, "sales_manager")
    response = approve(client, approval["id"], SITE_MANAGER, "site_manager")

    expected = BASE_TIME + timedelta(hours=6, days=15)
    assert parse_dt(response.json()["valid_until"]) == expected
    db.refresh(quote)
    assert quote.valid_until == expected


def test_three_level_chain_passes_in_order(client, db):
    quote = make_quote(db, tier="regional_director", discount_bps=2900)
    approval = submit(client, quote.id).json()
    assert approval["total_steps"] == 3

    approve(client, approval["id"], SALES_MANAGER, "sales_manager")
    middle = approve(client, approval["id"], SITE_MANAGER, "site_manager")
    assert middle.json()["status"] == "pending"
    assert middle.json()["current_step_no"] == 3

    from tests.helpers import DIRECTOR

    final = approve(client, approval["id"], DIRECTOR, "regional_director")
    assert final.json()["status"] == "approved"
