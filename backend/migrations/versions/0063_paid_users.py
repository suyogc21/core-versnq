"""Paid users (Suyog, Dec 11; docs/plans/seats-plan.md).

tenants.paid_users: what the company is billed for (paid users x price per user). Empty =
the model is off for that company and the user limit works as before.
tenants.peak_paid_users: the most paid users since the last payment; the next bill counts it,
so adding people just after paying and removing them just before the bill doesn't avoid it.
The user limit stays the ceiling: paid users may never be above it.

Revision ID: 0063
Revises: 0062
Create Date: 2026-12-11
"""

import sqlalchemy as sa
from alembic import op

revision = "0063"
down_revision = "0062"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("tenants", sa.Column("paid_users", sa.Integer))
    op.add_column("tenants", sa.Column("peak_paid_users", sa.Integer))
    op.create_check_constraint(
        "paid_users_valid",
        "tenants",
        "(paid_users IS NULL OR paid_users >= 1)"
        " AND (peak_paid_users IS NULL OR peak_paid_users >= 1)"
        " AND (paid_users IS NULL OR user_limit IS NULL OR paid_users <= user_limit)",
    )


def downgrade() -> None:
    op.drop_constraint("paid_users_valid", "tenants", type_="check")
    op.drop_column("tenants", "peak_paid_users")
    op.drop_column("tenants", "paid_users")
