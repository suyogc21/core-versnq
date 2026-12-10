"""User limit per company (Suyog, Dec 10): staff set how many people a company may have.

tenants.user_limit: active users + pending invites (the Owner included, API-key users not).
NULL = no limit, so every company that exists today keeps working unchanged.

Revision ID: 0060
Revises: 0059
Create Date: 2026-12-10
"""

import sqlalchemy as sa
from alembic import op

revision = "0060"
down_revision = "0059"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("tenants", sa.Column("user_limit", sa.Integer))
    op.create_check_constraint(
        "user_limit_valid", "tenants", "user_limit IS NULL OR user_limit >= 1"
    )


def downgrade() -> None:
    op.drop_constraint("user_limit_valid", "tenants", type_="check")
    op.drop_column("tenants", "user_limit")
