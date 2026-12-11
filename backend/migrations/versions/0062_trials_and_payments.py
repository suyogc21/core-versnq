"""Trials and payments in the staff console (Suyog, Dec 11).

tenants: plan (trial/paid), trial_ends_on, paid_until, price_per_user_minor, currency.
Existing companies become trials with no end date (staff set the dates); nothing is
charged or switched off automatically.
tenant_payments: what a company paid Versync, recorded by staff (row-level security like
every table with tenant_id; staff read it inside the company's context).

Revision ID: 0062
Revises: 0061
Create Date: 2026-12-11
"""

import sqlalchemy as sa
from alembic import op

from migrations.helpers import disable_tenant_rls, enable_tenant_rls

revision = "0062"
down_revision = "0061"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "tenants", sa.Column("plan", sa.String(10), nullable=False, server_default="trial")
    )
    op.add_column("tenants", sa.Column("trial_ends_on", sa.Date))
    op.add_column("tenants", sa.Column("paid_until", sa.Date))
    op.add_column("tenants", sa.Column("price_per_user_minor", sa.Integer))
    op.add_column(
        "tenants", sa.Column("currency", sa.String(3), nullable=False, server_default="INR")
    )
    op.create_check_constraint("plan_valid", "tenants", "plan IN ('trial', 'paid')")
    op.create_table(
        "tenant_payments",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("tenant_id", sa.Uuid, sa.ForeignKey("tenants.id"), nullable=False, index=True),
        sa.Column("paid_on", sa.Date, nullable=False),
        sa.Column("amount_minor", sa.BigInteger, nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("method", sa.String(10), nullable=False),
        sa.Column("covers_until", sa.Date, nullable=False),
        sa.Column("note", sa.Text),
        sa.Column("staff_id", sa.Uuid),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("amount_minor > 0", name="amount_positive"),
        sa.CheckConstraint(
            "method IN ('upi', 'bank', 'card', 'cash', 'other')", name="method_valid"
        ),
    )
    enable_tenant_rls("tenant_payments")


def downgrade() -> None:
    disable_tenant_rls("tenant_payments")
    op.drop_table("tenant_payments")
    op.drop_constraint("plan_valid", "tenants", type_="check")
    for col in ("currency", "price_per_user_minor", "paid_until", "trial_ends_on", "plan"):
        op.drop_column("tenants", col)
