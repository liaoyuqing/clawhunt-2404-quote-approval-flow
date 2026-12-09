"""AC2 -- a quote edited after submission must not be silently approved."""

from __future__ import annotations

from sqlalchemy import text

from app.services.snapshot import calc_snapshot
from tests.helpers import SALES_MANAGER, SITE_MANAGER, approve, make_quote, submit


def test_tampered_amount_returns_409_quote_changed(client, db):
    """AC2: amount changed behind the approver's back -> 409 with both hashes."""
    quote = make_quote(db, tier="site_manager", discount_bps=1500)
    approval = submit(client, quote.id).json()

    db.execute(
        text(
            "UPDATE sales_quotes SET total_cents = total_cents - 100 "
            "WHERE id = :qid"
        ),
        {"qid": str(quote.id)},
    )
    db.commit()

    response = approve(client, approval["id"], SALES_MANAGER, "sales_manager")

    assert response.status_code == 409
    detail = response.json()["detail"]
    assert detail["code"] == "QUOTE_CHANGED_SINCE_SUBMIT"
    assert detail["expected"] == approval["snapshot_hash"]
    assert detail["actual"] != detail["expected"]
    assert len(detail["actual"]) == 64


def test_tampered_manual_discount_returns_409(client, db):
    quote = make_quote(db, tier="site_manager", discount_bps=1500)
    approval = submit(client, quote.id).json()

    db.execute(
        text("UPDATE sales_quotes SET manual_discount_bps = 2400 WHERE id = :qid"),
        {"qid": str(quote.id)},
    )
    db.commit()

    response = approve(client, approval["id"], SALES_MANAGER, "sales_manager")
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "QUOTE_CHANGED_SINCE_SUBMIT"


def test_unrelated_update_does_not_break_the_approval(client, db):
    """updated_at / status churn must NOT poison the snapshot."""
    quote = make_quote(db, tier="site_manager", discount_bps=1500)
    approval = submit(client, quote.id).json()

    db.execute(
        text("UPDATE sales_quotes SET updated_at = now() + interval '1 hour' WHERE id = :qid"),
        {"qid": str(quote.id)},
    )
    db.commit()

    response = approve(client, approval["id"], SALES_MANAGER, "sales_manager")

    assert response.status_code == 200
    assert response.json()["steps"][0]["action"] == "approved"


def test_snapshot_excludes_volatile_columns(db):
    from app.models.quote import SalesQuote

    quote = make_quote(db, tier="rep")
    before = calc_snapshot(quote)

    quote.updated_at = quote.updated_at.replace(year=2030) if quote.updated_at else None
    quote.status = "approved"
    quote.valid_until = None
    db.commit()

    assert calc_snapshot(quote) == before


def test_reject_also_guards_the_snapshot(client, db):
    quote = make_quote(db, tier="site_manager", discount_bps=1500)
    approval = submit(client, quote.id).json()
    db.execute(
        text("UPDATE sales_quotes SET seat_count = seat_count + 1 WHERE id = :qid"),
        {"qid": str(quote.id)},
    )
    db.commit()

    response = client.post(
        "/api/sales/approvals/" + approval["id"] + "/reject",
        json={"comment": "价格与配置都不符合要求，请重新报价"},
        headers={"X-User-Id": str(SALES_MANAGER), "X-Org-Id": str(quote.org_id)},
    )

    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "QUOTE_CHANGED_SINCE_SUBMIT"


def test_second_step_still_checks_the_snapshot(client, db):
    quote = make_quote(db, tier="site_manager", discount_bps=1500)
    approval = submit(client, quote.id).json()
    approve(client, approval["id"], SALES_MANAGER, "sales_manager")

    db.execute(
        text("UPDATE sales_quotes SET free_rent_days = 30 WHERE id = :qid"),
        {"qid": str(quote.id)},
    )
    db.commit()

    response = approve(client, approval["id"], SITE_MANAGER, "site_manager")
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "QUOTE_CHANGED_SINCE_SUBMIT"
