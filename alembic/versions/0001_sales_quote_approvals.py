"""sales quote approval tables, routes seed and append-only trigger

Revision ID: 0001
Revises:
Create Date: 2026-12-09
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


APPEND_ONLY_FUNCTION = """
CREATE OR REPLACE FUNCTION fn_sales_approval_steps_append_only()
RETURNS trigger
LANGUAGE plpgsql
AS $fn$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'sales_quote_approval_steps is append-only: DELETE is not allowed'
            USING ERRCODE = 'integrity_constraint_violation';
    END IF;

    IF NEW.approval_id IS DISTINCT FROM OLD.approval_id
       OR NEW.step_no IS DISTINCT FROM OLD.step_no
       OR NEW.approver_id IS DISTINCT FROM OLD.approver_id
       OR NEW.approver_role IS DISTINCT FROM OLD.approver_role THEN
        RAISE EXCEPTION 'sales_quote_approval_steps identity columns are immutable'
            USING ERRCODE = 'integrity_constraint_violation';
    END IF;

    IF OLD.action <> 'pending'
       AND (NEW.action IS DISTINCT FROM OLD.action
            OR NEW.acted_at IS DISTINCT FROM OLD.acted_at
            OR NEW.comment IS DISTINCT FROM OLD.comment) THEN
        RAISE EXCEPTION 'sales_quote_approval_steps settled rows are immutable'
            USING ERRCODE = 'integrity_constraint_violation';
    END IF;

    NEW.updated_at := now();
    RETURN NEW;
END;
$fn$;
"""

APPEND_ONLY_TRIGGER = """
CREATE TRIGGER trg_sales_approval_steps_append_only
BEFORE UPDATE OR DELETE ON sales_quote_approval_steps
FOR EACH ROW EXECUTE FUNCTION fn_sales_approval_steps_append_only();
"""

DROP_TRIGGER = """
DROP TRIGGER IF EXISTS trg_sales_approval_steps_append_only
    ON sales_quote_approval_steps;
DROP FUNCTION IF EXISTS fn_sales_approval_steps_append_only();
"""

ROUTE_SEED = [
    # tier, step_no, approver_role, max_discount_bps, auto_approve
    ("rep", 1, "rep", 1000, True),
    ("site_manager", 1, "sales_manager", 2000, False),
    ("site_manager", 2, "site_manager", 2000, False),
    ("regional_director", 1, "sales_manager", 3000, False),
    ("regional_director", 2, "site_manager", 3000, False),
    ("regional_director", 3, "regional_director", 3000, False),
]


def upgrade() -> None:
    bind = op.get_bind()
    dialect = bind.dialect.name

    op.create_table(
        "sales_quotes",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("org_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("site_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("created_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("code", sa.String(length=40), nullable=False),
        sa.Column("unit_id", sa.String(length=40), nullable=False),
        sa.Column("seat_count", sa.Integer(), nullable=False, server_default=sa.text("1")),
        sa.Column("lease_months", sa.Integer(), nullable=False, server_default=sa.text("12")),
        sa.Column("list_amount_cents", sa.BigInteger(), nullable=False, server_default=sa.text("0")),
        sa.Column("discount_bps", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("manual_discount_bps", sa.Integer(), nullable=True),
        sa.Column("free_rent_days", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("total_cents", sa.BigInteger(), nullable=False, server_default=sa.text("0")),
        sa.Column("tier", sa.String(length=30), nullable=False, server_default=sa.text("'rep'")),
        sa.Column("status", sa.String(length=30), nullable=False, server_default=sa.text("'draft'")),
        sa.Column("valid_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("note", sa.String(length=500), nullable=True),
        sa.UniqueConstraint("org_id", "code", name="uq_sales_quotes_org_id_code"),
    )
    op.create_index("ix_sales_quotes_org_id", "sales_quotes", ["org_id"])
    op.create_index("ix_sales_quotes_site_id", "sales_quotes", ["site_id"])
    op.create_index("ix_sales_quotes_deleted_at", "sales_quotes", ["deleted_at"])

    op.create_table(
        "sales_approval_routes",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("org_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("site_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("tier", sa.String(length=30), nullable=False),
        sa.Column("step_no", sa.Integer(), nullable=False),
        sa.Column("approver_role", sa.String(length=30), nullable=False),
        sa.Column("max_discount_bps", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("auto_approve", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.UniqueConstraint("org_id", "tier", "step_no", name="uq_sales_approval_routes_tier_step"),
    )
    op.create_index("ix_sales_approval_routes_org_id", "sales_approval_routes", ["org_id"])
    op.create_index("ix_sales_approval_routes_tier", "sales_approval_routes", ["tier"])

    op.create_table(
        "sales_quote_approvals",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("org_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("site_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("created_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("quote_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("tier", sa.String(length=30), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False, server_default=sa.text("'pending'")),
        sa.Column("submitted_by", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("snapshot_hash", sa.String(length=64), nullable=False),
        sa.Column("valid_until", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["quote_id"], ["sales_quotes.id"], name="fk_sales_quote_approvals_quote_id_sales_quotes", ondelete="RESTRICT"),
        sa.UniqueConstraint("quote_id", "revision", name="uq_sales_quote_approvals_quote_rev"),
    )
    op.create_index("ix_sales_quote_approvals_org_id", "sales_quote_approvals", ["org_id"])
    op.create_index("ix_sales_quote_approvals_site_id", "sales_quote_approvals", ["site_id"])
    op.create_index("ix_sales_quote_approvals_deleted_at", "sales_quote_approvals", ["deleted_at"])
    op.create_index("ix_sales_quote_approvals_status", "sales_quote_approvals", ["status"])
    op.create_index("ix_sales_quote_approvals_submitted_by", "sales_quote_approvals", ["submitted_by"])
    op.create_index(
        "uq_sales_quote_approvals_pending",
        "sales_quote_approvals",
        ["quote_id"],
        unique=True,
        postgresql_where=sa.text("status = 'pending'"),
    )

    op.create_table(
        "sales_quote_approval_steps",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("org_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("site_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("created_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("approval_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("step_no", sa.Integer(), nullable=False),
        sa.Column("approver_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("approver_role", sa.String(length=30), nullable=False),
        sa.Column("action", sa.String(length=20), nullable=False, server_default=sa.text("'pending'")),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column("acted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("client_ip", sa.String(length=45), nullable=True),
        sa.Column("pending_since", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reminded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("escalated_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["approval_id"], ["sales_quote_approvals.id"], name="fk_sales_quote_approval_steps_approval_id_sales_quote_approvals", ondelete="RESTRICT"),
        sa.UniqueConstraint("approval_id", "step_no", name="uq_sales_quote_approval_steps_no"),
    )
    op.create_index("ix_sales_quote_approval_steps_org_id", "sales_quote_approval_steps", ["org_id"])
    op.create_index("ix_sales_quote_approval_steps_site_id", "sales_quote_approval_steps", ["site_id"])
    op.create_index("ix_sales_quote_approval_steps_deleted_at", "sales_quote_approval_steps", ["deleted_at"])
    op.create_index("ix_sales_quote_approval_steps_approver", "sales_quote_approval_steps", ["approver_id", "action"])
    op.create_index("ix_sales_quote_approval_steps_pending", "sales_quote_approval_steps", ["approval_id", "action"])

    op.create_table(
        "sales_outbox",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("org_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("site_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("event_type", sa.String(length=50), nullable=False),
        sa.Column("aggregate_type", sa.String(length=50), nullable=False, server_default=sa.text("'quote'")),
        sa.Column("aggregate_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_sales_outbox_org_id", "sales_outbox", ["org_id"])
    op.create_index("ix_sales_outbox_event_type", "sales_outbox", ["event_type"])

    if dialect == "postgresql":
        op.execute(APPEND_ONLY_FUNCTION)
        op.execute(APPEND_ONLY_TRIGGER)

    routes = sa.table(
        "sales_approval_routes",
        sa.column("id", sa.Uuid(as_uuid=True)),
        sa.column("org_id", sa.Uuid(as_uuid=True)),
        sa.column("site_id", sa.Uuid(as_uuid=True)),
        sa.column("tier", sa.String()),
        sa.column("step_no", sa.Integer()),
        sa.column("approver_role", sa.String()),
        sa.column("max_discount_bps", sa.Integer()),
        sa.column("auto_approve", sa.Boolean()),
    )
    for tier, step_no, role, ceiling, auto in ROUTE_SEED:
        bind.execute(
            routes.insert().values(
                id=sa.func.gen_random_uuid(),
                org_id=None,
                site_id=None,
                tier=tier,
                step_no=step_no,
                approver_role=role,
                max_discount_bps=ceiling,
                auto_approve=auto,
            )
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute(DROP_TRIGGER)
    op.drop_table("sales_outbox")
    op.drop_table("sales_quote_approval_steps")
    op.drop_table("sales_quote_approvals")
    op.drop_table("sales_approval_routes")
    op.drop_table("sales_quotes")
