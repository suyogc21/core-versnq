"""CR-06 Nomod payment links (docs/plans/zoc-cr-06-nomod-plan.md; approved by Suyog Nov 28).

gateway_accounts.gateway may now be 'nomod' beside 'razorpay' and 'stripe'. No new tables.

Revision ID: 0054
Revises: 0053
Create Date: 2026-11-28
"""

from alembic import op

revision = "0054"
down_revision = "0053"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint("gateway_valid", "gateway_accounts", type_="check")
    op.create_check_constraint(
        "gateway_valid", "gateway_accounts", "gateway IN ('razorpay', 'stripe', 'nomod')"
    )


def downgrade() -> None:
    # Existing Nomod accounts are kept (their payments and links point at them); the old rule
    # only stops new ones.
    op.drop_constraint("gateway_valid", "gateway_accounts", type_="check")
    op.create_check_constraint(
        "gateway_valid",
        "gateway_accounts",
        "gateway IN ('razorpay', 'stripe')",
        postgresql_not_valid=True,
    )
