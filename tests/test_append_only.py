"""The steps table is append-only, enforced by a PostgreSQL trigger."""

from __future__ import annotations

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from tests.helpers import BASE_TIME, SALES_MANAGER, approve, make_quote, submit


def _step_id(db, approval_id):
    return db.execute(
        text(
            "SELECT id FROM sales_quote_approval_steps "
            "WHERE approval_id = :aid ORDER BY step_no LIMIT 1"
        ),
        {"aid": str(approval_id)},
    ).scalar_one()


def test_settled_step_cannot_be_edited(client, db):
    quote = make_quote(db, tier="site_manager", discount_bps=1500)
    approval = submit(client, quote.id).json()
    approve(client, approval["id"], SALES_MANAGER, "sales_manager", "ok")
    step_id = _step_id(db, approval["id"])

    with pytest.raises(DBAPIError) as error:
        db.execute(
            text("UPDATE sales_quote_approval_steps SET comment = 'rewritten' WHERE id = :sid"),
            {"sid": str(step_id)},
        )
        db.flush()

    assert "immutable" in str(error.value).lower()
    db.rollback()


def test_step_cannot_be_deleted(client, db):
    quote = make_quote(db, tier="site_manager", discount_bps=1500)
    approval = submit(client, quote.id).json()
    step_id = _step_id(db, approval["id"])

    with pytest.raises(DBAPIError):
        db.execute(
            text("DELETE FROM sales_quote_approval_steps WHERE id = :sid"),
            {"sid": str(step_id)},
        )
        db.flush()

    db.rollback()


def test_approver_identity_cannot_be_swapped(client, db):
    quote = make_quote(db, tier="site_manager", discount_bps=1500)
    approval = submit(client, quote.id).json()
    step_id = _step_id(db, approval["id"])

    with pytest.raises(DBAPIError):
        db.execute(
            text(
                "UPDATE sales_quote_approval_steps "
                "SET approver_id = '77777777-7777-4777-8777-111111111111' WHERE id = :sid"
            ),
            {"sid": str(step_id)},
        )
        db.flush()

    db.rollback()


def test_pending_step_can_still_be_maintained(client, db):
    quote = make_quote(db, tier="site_manager", discount_bps=1500)
    approval = submit(client, quote.id).json()
    step_id = _step_id(db, approval["id"])

    db.execute(
        text("UPDATE sales_quote_approval_steps SET reminded_at = :ts WHERE id = :sid"),
        {"ts": BASE_TIME, "sid": str(step_id)},
    )
    db.commit()

    reminded = db.execute(
        text("SELECT reminded_at FROM sales_quote_approval_steps WHERE id = :sid"),
        {"sid": str(step_id)},
    ).scalar_one()
    assert reminded is not None


def test_trigger_touch_updates_updated_at(db, client):
    quote = make_quote(db, tier="site_manager", discount_bps=1500)
    approval = submit(client, quote.id).json()
    step_id = _step_id(db, approval["id"])

    db.execute(
        text("UPDATE sales_quote_approval_steps SET pending_since = pending_since WHERE id = :sid"),
        {"sid": str(step_id)},
    )
    db.commit()

    changed = db.execute(
        text(
            "SELECT updated_at > created_at FROM sales_quote_approval_steps WHERE id = :sid"
        ),
        {"sid": str(step_id)},
    ).scalar_one()
    assert changed is True
