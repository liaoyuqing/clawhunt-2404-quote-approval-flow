"""AC4 -- a rejection must carry a real reason (>= 10 chars after strip)."""

from __future__ import annotations

from sqlalchemy import select

from app.models.approval import SalesQuoteApproval
from app.models.outbox import SalesOutbox
from app.models.quote import SalesQuote
from tests.helpers import (
    BASE_TIME,
    OUTSIDER,
    SALES_MANAGER,
    SITE_MANAGER,
    approve,
    make_quote,
    parse_dt,
    reject,
    submit,
)


def test_short_reason_returns_422(client, db):
    """AC4: nine characters is not a reason."""
    quote = make_quote(db, tier="site_manager", discount_bps=1500)
    approval = submit(client, quote.id).json()

    response = reject(client, approval["id"], SALES_MANAGER, "sales_manager", "too cheap")

    assert response.status_code == 422
    detail = response.json()["detail"]
    assert detail["code"] == "REJECT_REASON_TOO_SHORT"
    assert detail["min_length"] == 10
    assert detail["actual_length"] == 9

    db.expire_all()
    step = approval["steps"][0]
    assert db.get(SalesQuoteApproval, approval["id"]).status == "pending"
    assert db.get(SalesQuote, quote.id).status == "pending_approval"


def test_missing_reason_returns_422(client, db):
    quote = make_quote(db, tier="site_manager", discount_bps=1500)
    approval = submit(client, quote.id).json()

    response = reject(client, approval["id"], SALES_MANAGER, "sales_manager")

    assert response.status_code == 422
    assert response.json()["detail"]["actual_length"] == 0


def test_whitespace_padding_does_not_count(client, db):
    quote = make_quote(db, tier="site_manager", discount_bps=1500)
    approval = submit(client, quote.id).json()

    response = reject(
        client, approval["id"], SALES_MANAGER, "sales_manager", "        价格高        "
    )

    assert response.status_code == 422
    assert response.json()["detail"]["actual_length"] == 3


def test_ten_characters_is_accepted_and_trims(client, db):
    quote = make_quote(db, tier="site_manager", discount_bps=1500)
    approval = submit(client, quote.id).json()

    reason = "折扣超出权限范围需要重新报价"
    response = reject(
        client, approval["id"], SALES_MANAGER, "sales_manager", "   " + reason + "   "
    )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "rejected"
    assert body["steps"][0]["action"] == "rejected"
    assert body["steps"][0]["comment"] == reason
    assert parse_dt(body["steps"][0]["acted_at"]) == BASE_TIME
    assert body["valid_until"] is None


def test_reject_closes_steps_and_the_quote(client, db):
    quote = make_quote(db, tier="regional_director", discount_bps=2900)
    approval = submit(client, quote.id).json()

    response = reject(
        client, approval["id"], SALES_MANAGER, "sales_manager", "客户预算与方案不匹配，需重拟"
    )

    assert response.status_code == 200
    steps = response.json()["steps"]
    assert steps[0]["action"] == "rejected"
    assert [step["action"] for step in steps[1:]] == ["skipped", "skipped"]
    assert steps[1]["comment"] == "前序步骤驳回"

    db.expire_all()
    assert db.get(SalesQuote, quote.id).status == "rejected"
    assert db.execute(select(SalesOutbox)).scalars().all() == []


def test_second_step_reject_leaves_first_approval_in_place(client, db):
    quote = make_quote(db, tier="site_manager", discount_bps=1500)
    approval = submit(client, quote.id).json()
    approve(client, approval["id"], SALES_MANAGER, "sales_manager", "同意")

    response = reject(
        client, approval["id"], SITE_MANAGER, "site_manager", "会所毛利不足，暂不批"
    )

    assert response.status_code == 200
    steps = response.json()["steps"]
    assert steps[0]["action"] == "approved"
    assert steps[1]["action"] == "rejected"


def test_non_current_approver_cannot_reject(client, db):
    quote = make_quote(db, tier="site_manager", discount_bps=1500)
    approval = submit(client, quote.id).json()

    response = reject(
        client, approval["id"], SITE_MANAGER, "site_manager", "理由足够长但是越权"
    )

    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "NOT_CURRENT_APPROVER"


def test_reject_requires_authentication(client, db):
    quote = make_quote(db, tier="site_manager", discount_bps=1500)
    approval = submit(client, quote.id).json()

    response = client.post(
        "/api/sales/approvals/" + approval["id"] + "/reject",
        json={"comment": "理由足够长的驳回原因"},
    )

    assert response.status_code == 401
