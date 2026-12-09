"""GET /api/sales/approvals?tab=todo|mine|done."""

from __future__ import annotations

from app.models.quote import SalesQuote
from tests.helpers import (
    ORG,
    OTHER_ORG,
    OUTSIDER,
    SALES_MANAGER,
    SITE_MANAGER,
    approve,
    headers,
    make_quote,
    submit,
    withdraw,
)


def _tabs(client, user, role, tab, **params):
    return client.get(
        "/api/sales/approvals",
        params={"tab": tab, **params},
        headers=headers(user, role),
    )


def test_todo_shows_only_my_current_step(client, db):
    quote = make_quote(db, tier="site_manager", discount_bps=1500)
    approval = submit(client, quote.id).json()

    manager_todo = _tabs(client, SALES_MANAGER, "sales_manager", "todo")
    site_todo = _tabs(client, SITE_MANAGER, "site_manager", "todo")

    assert manager_todo.status_code == 200
    assert [item["id"] for item in manager_todo.json()["items"]] == [approval["id"]]
    assert site_todo.json()["items"] == []


def test_todo_moves_to_the_second_approver(client, db):
    quote = make_quote(db, tier="site_manager", discount_bps=1500)
    approval = submit(client, quote.id).json()
    approve(client, approval["id"], SALES_MANAGER, "sales_manager")

    assert _tabs(client, SALES_MANAGER, "sales_manager", "todo").json()["items"] == []
    assert [
        item["id"] for item in _tabs(client, SITE_MANAGER, "site_manager", "todo").json()["items"]
    ] == [approval["id"]]


def test_mine_lists_what_i_submitted(client, db):
    quote = make_quote(db, tier="site_manager", discount_bps=1500)
    approval = submit(client, quote.id).json()

    mine = _tabs(client, approval["submitted_by"], "rep", "mine")

    assert mine.status_code == 200
    body = mine.json()
    assert body["total"] == 1
    assert body["items"][0]["id"] == approval["id"]
    assert body["items"][0]["quote_code"] == quote.code
    assert body["items"][0]["current_step_no"] == 1


def test_done_lists_what_i_acted_on(client, db):
    quote = make_quote(db, tier="site_manager", discount_bps=1500)
    approval = submit(client, quote.id).json()

    assert _tabs(client, SALES_MANAGER, "sales_manager", "done").json()["items"] == []

    approve(client, approval["id"], SALES_MANAGER, "sales_manager", "ok")

    done = _tabs(client, SALES_MANAGER, "sales_manager", "done").json()
    assert [item["id"] for item in done["items"]] == [approval["id"]]


def test_withdrawn_leaves_every_todo(client, db):
    quote = make_quote(db, tier="site_manager", discount_bps=1500)
    approval = submit(client, quote.id).json()
    withdraw(client, approval["id"])

    assert _tabs(client, SALES_MANAGER, "sales_manager", "todo").json()["items"] == []
    assert _tabs(client, approval["submitted_by"], "rep", "mine").json()["total"] == 1


def test_tabs_are_org_scoped(client, db):
    quote = make_quote(db, tier="site_manager", discount_bps=1500)
    approval = submit(client, quote.id).json()

    foreign = client.get(
        "/api/sales/approvals",
        params={"tab": "mine"},
        headers=headers(approval["submitted_by"], "rep", org_id=OTHER_ORG),
    )

    assert foreign.status_code == 200
    assert foreign.json()["total"] == 0


def test_pagination(client, db):
    for index in range(3):
        quote = make_quote(db, tier="site_manager", discount_bps=1500)
        submit(client, quote.id, )

    page1 = _tabs(client, SALES_MANAGER, "sales_manager", "todo", page=1, page_size=2).json()
    page2 = _tabs(client, SALES_MANAGER, "sales_manager", "todo", page=2, page_size=2).json()

    assert page1["total"] == 3
    assert len(page1["items"]) == 2
    assert len(page2["items"]) == 1
    assert {item["id"] for item in page1["items"]}.isdisjoint(
        {item["id"] for item in page2["items"]}
    )


def test_invalid_tab_returns_422(client, db):
    response = _tabs(client, SALES_MANAGER, "sales_manager", "archive")
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "INVALID_TAB"
